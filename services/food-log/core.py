"""Food log rules over MariaDB (Sprint 025).

Both doors use this module: the connector writes and reads, the REST API only
reads. Times stored in creado, editado and similar are UTC; fecha and hora are
in America/Bogota.
"""

import csv
import datetime as dt
import hashlib
import io
import json
import re
from contextlib import contextmanager
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import pymysql

ZONE = dt.timezone(dt.timedelta(hours=-5))  # America/Bogota has no daylight saving time
DAY_STARTS = 4            # the day changes by itself at 04:00
MEALS = ("pre-entreno", "desayuno", "media mañana", "almuerzo", "merienda", "cena", "otro")
NUTRIENTS = ("kcal", "prot_g", "carb_g", "grasa_g", "fibra_g")
OWN_SOURCES = ("etiqueta", "propio", "estimado")
STATES = ("crudo", "cocido", "preparado")
MAX_ENTRIES, MAX_RANGE_DAYS, MAX_PAGE = 30, 92, 100
RECOVERABLE_DAYS = KEY_DAYS = 30
TEXT_LIMIT = 2000
CENT = Decimal("0.01")


class Refused(ValueError):
    """The request would break the data; field names what to correct."""

    def __init__(self, field, message, missing=False):
        super().__init__(f"{field}: {message}")
        self.field, self.message, self.missing = field, message, missing


# --- Values (FL-07: integrity only) ----------------------------------------------------


def number(field, value, above=None, optional=False):
    if value is None and optional:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, str)):
        raise Refused(field, "falta o no es un número")
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise Refused(field, "no es un número") from None
    if not result.is_finite() or abs(result) >= 100000:
        raise Refused(field, "no es un número válido")
    if above is not None and result <= above:
        raise Refused(field, f"debe ser mayor que {above}")
    if above is None and result < 0:
        raise Refused(field, "no puede ser negativo")
    return result


def text(field, value, limit, optional=False):
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.strip():
        raise Refused(field, "falta")
    value = value.strip()
    if len(value) > limit:
        raise Refused(field, f"supera {limit} caracteres")
    return value


def choice(field, value, options):
    if value not in options:
        raise Refused(field, "debe ser uno de: " + ", ".join(options))
    return value


def date(field, value):
    if isinstance(value, dt.date):
        return value
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise Refused(field, "debe tener la forma AAAA-MM-DD")
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise Refused(field, "esa fecha no existe") from None


def clock(field, value):
    if not isinstance(value, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        raise Refused(field, "debe tener la forma HH:MM, de 00:00 a 23:59")
    return dt.time.fromisoformat(value)


def cents(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def scaled(per_100, grams):
    return {n: cents(Decimal(str(per_100[n])) * grams / 100) for n in NUTRIENTS}


def plain(value):
    """JSON-ready copy: numbers without trailing zeros, dates and times as text."""
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dt.timedelta):  # MariaDB TIME
        minutes = int(value.total_seconds()) // 60
        return f"{minutes // 60:02d}:{minutes % 60:02d}"
    if isinstance(value, dt.datetime):
        return value.isoformat(timespec="seconds") + "Z"
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, dt.time):
        return value.strftime("%H:%M")
    return value


def like(value):
    return "%" + re.sub(r"([\\%_])", r"\\\1", value) + "%"


class FoodLog:
    def __init__(self, connect, goals=None, now=None):
        self._connect, self.goals_value = connect, goals or {}
        self._now = now or (lambda: dt.datetime.now(dt.timezone.utc))

    # --- Database ------------------------------------------------------------------------

    @contextmanager
    def transaction(self):
        connection = self._connect()
        try:
            with connection.cursor(pymysql.cursors.DictCursor) as cursor:
                yield cursor
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def utc(self):
        return self._now().astimezone(dt.timezone.utc).replace(tzinfo=None, microsecond=0)

    def local(self):
        return self._now().astimezone(ZONE)

    def audit(self, cursor, who, action, entity, entity_id, before, after):
        dump = lambda v: None if v is None else json.dumps(plain(v), ensure_ascii=False)
        cursor.execute("INSERT INTO auditoria (momento, identidad, accion, entidad, entidad_id, antes, despues) "
                       "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                       (self.utc(), who, action, entity, str(entity_id), dump(before), dump(after)))

    # --- Foods (FL-01, FL-02) ------------------------------------------------------------

    @staticmethod
    def food_view(row):
        return plain({k: v for k, v in row.items() if k not in ("creado", "editado", "semilla")}
                     | {"propio": not row["semilla"]})

    def search_foods(self, q, limit=20):
        words = text("q", q, 100).split()
        where = " AND ".join(["CONCAT(nombre, ' ', alias) LIKE %s"] * len(words))
        with self.transaction() as cursor:
            cursor.execute(f"SELECT * FROM alimento WHERE {where} ORDER BY nombre LIKE %s DESC, CHAR_LENGTH(nombre), "
                           "nombre LIMIT %s", [*map(like, words), like(q.strip())[1:], limit])
            return {"alimentos": [self.food_view(r) for r in cursor.fetchall()], "valores": "por 100 g"}

    def _food_values(self, data, partial=False):
        checks = {
            "nombre": lambda v: text("nombre", v, 120),
            "alias": lambda v: text("alias", v, 500, optional=True) or "",
            "estado": lambda v: None if v is None else choice("estado", v, STATES),
            **{n: (lambda v, n=n: number(n, v)) for n in NUTRIENTS},
            "porcion_nombre": lambda v: text("porcion_nombre", v, 80, optional=True),
            "porcion_g": lambda v: number("porcion_g", v, above=0, optional=True),
            "fuente": lambda v: choice("fuente", v, OWN_SOURCES),
        }
        values = {k: check(data.get(k)) for k, check in checks.items() if not partial or data.get(k) is not None}
        if not values:
            raise Refused("alimento", "no hay ningún cambio")
        return values

    def create_food(self, who, **data):
        values = self._food_values(data)
        with self.transaction() as cursor:
            columns = [*values, "creado"]
            try:
                cursor.execute(f"INSERT INTO alimento ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})",
                               [*values.values(), self.utc()])
            except pymysql.err.IntegrityError as error:
                if error.args[0] != 1062:
                    raise
                raise Refused("nombre", "ya existe un alimento con ese nombre; búscalo o usa otro nombre") from None
            food_id = cursor.lastrowid
            self.audit(cursor, who, "crear_alimento", "alimento", food_id, None, values)
            return self.food_view(self._food(cursor, food_id))

    @staticmethod
    def _food(cursor, food_id, lock=False):
        if isinstance(food_id, bool) or not isinstance(food_id, int):
            raise Refused("alimento_id", "no es un número de alimento")
        cursor.execute("SELECT * FROM alimento WHERE id = %s" + (" FOR UPDATE" if lock else ""), (food_id,))
        if not (row := cursor.fetchone()):
            raise Refused("alimento_id", f"no existe el alimento {food_id}", missing=True)
        return row

    def correct_food(self, who, alimento_id, **data):
        values = self._food_values(data, partial=True)
        with self.transaction() as cursor:
            before = self._food(cursor, alimento_id, lock=True)
            if before["semilla"]:
                raise Refused("alimento_id", "es de la base; crea un alimento propio con los valores correctos")
            sets = ", ".join(f"{k} = %s" for k in values)
            try:
                cursor.execute(f"UPDATE alimento SET {sets}, editado = %s WHERE id = %s",
                               [*values.values(), self.utc(), alimento_id])
            except pymysql.err.IntegrityError as error:
                if error.args[0] != 1062:
                    raise
                raise Refused("nombre", "ya existe un alimento con ese nombre") from None
            self.audit(cursor, who, "corregir_alimento", "alimento", alimento_id,
                       {k: before[k] for k in values}, values)
            return self.food_view(self._food(cursor, alimento_id))

    # --- Active day (FL-08) --------------------------------------------------------------

    def _active(self, cursor):
        default = (self.local() - dt.timedelta(hours=DAY_STARTS)).date()
        cursor.execute("SELECT MAX(fecha) AS fecha FROM dia WHERE abierto IS NOT NULL")
        opened = cursor.fetchone()["fecha"]
        return max(default, opened) if opened else default

    def active_day(self):
        with self.transaction() as cursor:
            return {"dia_activo": self._active(cursor).isoformat(), "ahora": self.local().strftime("%Y-%m-%d %H:%M")}

    def new_day(self, who):
        with self.transaction() as cursor:
            # One writer decides the day at a time.
            cursor.execute("SELECT fecha FROM dia ORDER BY fecha DESC LIMIT 1 FOR UPDATE")
            cursor.fetchall()
            active = self._active(cursor)
            cursor.execute("SELECT COUNT(*) AS n FROM entrada WHERE fecha = %s AND borrado IS NULL", (active,))
            if not cursor.fetchone()["n"]:
                return {"dia_activo": active.isoformat(), "cambio": False, "motivo": "el día activo aún no tiene comidas"}
            if active > self.local().date():
                return {"dia_activo": active.isoformat(), "cambio": False, "motivo": "el día siguiente ya estaba abierto"}
            opened, now = active + dt.timedelta(days=1), self.utc()
            for day, column in ((active, "cerrado"), (opened, "abierto")):
                cursor.execute(f"INSERT INTO dia (fecha, {column}, editado) VALUES (%s, %s, %s) "
                               f"ON DUPLICATE KEY UPDATE {column} = VALUES({column}), editado = VALUES(editado)",
                               (day, now, now))
            self.audit(cursor, who, "nuevo_dia", "dia", opened, {"dia_activo": active}, {"dia_activo": opened})
            return {"dia_activo": opened.isoformat(), "cambio": True, "cerrado": self._day(cursor, active)["totales"]}

    def set_day(self, who, fecha=None, peso_kg=None, nota=None):
        weight = number("peso_kg", peso_kg, above=0, optional=True)
        note = text("nota", nota, TEXT_LIMIT, optional=True)
        if weight is None and note is None:
            raise Refused("peso_kg", "indica el peso, la nota o los dos")
        with self.transaction() as cursor:
            day = date("fecha", fecha) if fecha else self._active(cursor)
            cursor.execute("SELECT peso_kg, nota FROM dia WHERE fecha = %s FOR UPDATE", (day,))
            before = cursor.fetchone()
            cursor.execute("INSERT INTO dia (fecha, peso_kg, nota, editado) VALUES (%s, %s, %s, %s) "
                           "ON DUPLICATE KEY UPDATE peso_kg = COALESCE(VALUES(peso_kg), peso_kg), "
                           "nota = COALESCE(VALUES(nota), nota), editado = VALUES(editado)",
                           (day, weight, note, self.utc()))
            cursor.execute("SELECT peso_kg, nota FROM dia WHERE fecha = %s", (day,))
            after = cursor.fetchone()
            self.audit(cursor, who, "registrar_dia", "dia", day, before, after)
            return plain({"fecha": day, **after})

    # --- Entries (FL-03 to FL-06) --------------------------------------------------------

    def register(self, who, clave_idempotencia, comida, entradas, texto_original, fecha=None, hora=None):
        key = text("clave_idempotencia", clave_idempotencia, 100)
        if not re.fullmatch(r"[A-Za-z0-9._:-]+", key):
            raise Refused("clave_idempotencia", "usa solo letras, números y . _ : -")
        meal, words = choice("comida", comida, MEALS), text("texto_original", texto_original, TEXT_LIMIT)
        time = clock("hora", hora) if hora else None
        day = date("fecha", fecha) if fecha else None
        if not isinstance(entradas, list) or not 1 <= len(entradas) <= MAX_ENTRIES:
            raise Refused("entradas", f"debe tener de 1 a {MAX_ENTRIES} alimentos")
        content = json.dumps([meal, entradas, words, fecha, hora], sort_keys=True, ensure_ascii=False, default=str)
        digest = hashlib.sha256(content.encode()).hexdigest()
        with self.transaction() as cursor:
            try:
                cursor.execute("INSERT INTO idempotencia (identidad, clave, huella, creado) VALUES (%s, %s, %s, %s)",
                               (who, key, digest, self.utc()))
            except pymysql.err.IntegrityError as error:
                if error.args[0] != 1062:
                    raise
                cursor.execute("SELECT huella, respuesta FROM idempotencia WHERE identidad = %s AND clave = %s", (who, key))
                known = cursor.fetchone()
                if known["huella"] != digest:
                    raise Refused("clave_idempotencia", "ya se usó con otra lista; usa una clave nueva") from None
                return json.loads(known["respuesta"]) | {"repetida": True}
            active = self._active(cursor)
            if time:
                origin = "indicada"
            elif day is None or day == active:
                time, origin = self.local().time().replace(second=0, microsecond=0, tzinfo=None), "hora_registro"
            else:
                origin = "sin_hora"
            day = day or active
            ids = [self._insert(cursor, who, index, item, day, time, origin, meal, words)
                   for index, item in enumerate(entradas, start=1)]
            answer = {"fecha": day.isoformat(), "ids": ids, "dia": self._day(cursor, day)["totales"]}
            cursor.execute("UPDATE idempotencia SET respuesta = %s WHERE identidad = %s AND clave = %s",
                           (json.dumps(answer, ensure_ascii=False), who, key))
            return answer

    def _insert(self, cursor, who, index, item, day, time, origin, meal, words):
        where = f"entradas[{index}]"
        if not isinstance(item, dict):
            raise Refused(where, "no es un alimento")
        grams = number(f"{where}.gramos", item.get("gramos"), above=0)
        confirmed = item.get("cantidad_confirmada")
        if not isinstance(confirmed, bool):
            raise Refused(f"{where}.cantidad_confirmada", "debe ser verdadero o falso")
        if item.get("alimento_id") is not None:
            try:
                food = self._food(cursor, item["alimento_id"])
            except Refused as error:
                raise Refused(f"{where}.alimento_id", error.message, missing=True) from None
            name, source, food_id = food["nombre"], food["fuente"], food["id"]
            per_100 = {n: food[n] for n in NUTRIENTS}
            values = scaled(per_100, grams)
        else:
            name, source, food_id = text(f"{where}.nombre", item.get("nombre"), 120), "estimado", None
            values = {n: cents(number(f"{where}.{n}", item.get(n))) for n in NUTRIENTS}
            per_100 = {n: (values[n] * 100 / grams).quantize(Decimal("0.0001")) for n in NUTRIENTS}
        row = {"fecha": day, "hora": time, "hora_origen": origin, "comida": meal, "alimento_id": food_id, "nombre": name,
               "gramos": cents(grams), **values, "por_100g": json.dumps({n: str(v) for n, v in per_100.items()}),
               "fuente": source, "cantidad_confirmada": confirmed, "texto_original": words, "creado_por": who,
               "creado": self.utc()}
        cursor.execute(f"INSERT INTO entrada ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", list(row.values()))
        entry_id = cursor.lastrowid
        self.audit(cursor, who, "registrar", "entrada", entry_id, None,
                   {k: v for k, v in row.items() if k != "por_100g"})
        return entry_id

    @staticmethod
    def _entry(cursor, entry_id, deleted=False):
        if isinstance(entry_id, bool) or not isinstance(entry_id, int):
            raise Refused("entrada_id", "no es un número de entrada")
        cursor.execute("SELECT * FROM entrada WHERE id = %s AND borrado IS " + ("NOT NULL" if deleted else "NULL")
                       + " FOR UPDATE", (entry_id,))
        if not (row := cursor.fetchone()):
            raise Refused("entrada_id", f"no existe la entrada {entry_id}" + (" entre las borradas" if deleted else ""),
                          missing=True)
        return row

    def correct_entry(self, who, entrada_id, gramos=None, comida=None, fecha=None, hora=None, cantidad_confirmada=None):
        changes = {}
        if gramos is not None:
            changes["gramos"] = cents(number("gramos", gramos, above=0))
        if comida is not None:
            changes["comida"] = choice("comida", comida, MEALS)
        if fecha is not None:
            changes["fecha"] = date("fecha", fecha)
        if hora is not None:
            changes |= {"hora": clock("hora", hora), "hora_origen": "indicada"}
        if cantidad_confirmada is not None:
            changes["cantidad_confirmada"] = bool(cantidad_confirmada)
        if not changes:
            raise Refused("entrada_id", "no hay ningún cambio")
        with self.transaction() as cursor:
            before = self._entry(cursor, entrada_id)
            if "gramos" in changes:
                changes |= scaled(json.loads(before["por_100g"]), changes["gramos"])
            sets = ", ".join(f"{k} = %s" for k in changes)
            cursor.execute(f"UPDATE entrada SET {sets}, editado = %s WHERE id = %s",
                           [*changes.values(), self.utc(), entrada_id])
            self.audit(cursor, who, "corregir", "entrada", entrada_id, {k: before[k] for k in changes}, changes)
            after = self._entry(cursor, entrada_id)
            return {"entrada": self.entry_view(after), "fecha": after["fecha"].isoformat(),
                    "dia": self._day(cursor, after["fecha"])["totales"]}

    def delete_entry(self, who, entrada_id):
        with self.transaction() as cursor:
            row = self._entry(cursor, entrada_id)
            cursor.execute("UPDATE entrada SET borrado = %s WHERE id = %s", (self.utc(), entrada_id))
            self.audit(cursor, who, "borrar", "entrada", entrada_id, self.entry_view(row), None)
            return {"borrada": entrada_id, "nombre": row["nombre"], "recuperable_dias": RECOVERABLE_DAYS,
                    "fecha": row["fecha"].isoformat(), "dia": self._day(cursor, row["fecha"])["totales"]}

    def restore_entry(self, who, entrada_id):
        with self.transaction() as cursor:
            row = self._entry(cursor, entrada_id, deleted=True)
            cursor.execute("UPDATE entrada SET borrado = NULL WHERE id = %s", (entrada_id,))
            self.audit(cursor, who, "restaurar", "entrada", entrada_id, None, self.entry_view(row))
            return {"restaurada": entrada_id, "nombre": row["nombre"], "fecha": row["fecha"].isoformat(),
                    "dia": self._day(cursor, row["fecha"])["totales"]}

    def purge(self):
        """Remove entries deleted more than 30 days ago and old idempotency keys."""
        with self.transaction() as cursor:
            cursor.execute("DELETE FROM entrada WHERE borrado < %s",
                           (self.utc() - dt.timedelta(days=RECOVERABLE_DAYS),))
            entries = cursor.rowcount
            cursor.execute("DELETE FROM idempotencia WHERE creado < %s", (self.utc() - dt.timedelta(days=KEY_DAYS),))
            return entries

    # --- Queries (FL-10, FL-11) ------------------------------------------------------------

    @staticmethod
    def entry_view(row):
        hidden = ("por_100g", "creado_por", "creado", "editado", "borrado", "texto_original")
        view = plain({k: v for k, v in row.items() if k not in hidden})
        return view | {"cantidad_confirmada": bool(row["cantidad_confirmada"])}

    @staticmethod
    def totals(rows):
        """Totals and, for each one, the part from an estimated amount or source (FL-04)."""
        total = {n: sum((r[n] for r in rows), Decimal(0)) for n in NUTRIENTS}
        guessed = [r for r in rows if not r["cantidad_confirmada"] or r["fuente"] == "estimado"]
        part = {n: sum((r[n] for r in guessed), Decimal(0)) for n in NUTRIENTS}
        percent = int((part["kcal"] * 100 / total["kcal"]).quantize(Decimal(1), rounding=ROUND_HALF_UP)) \
            if total["kcal"] else 0
        return plain({**total, "estimado": part, "estimado_pct_kcal": percent})

    def _day(self, cursor, day):
        cursor.execute("SELECT * FROM entrada WHERE fecha = %s AND borrado IS NULL", (day,))
        rows = cursor.fetchall()
        cursor.execute("SELECT * FROM dia WHERE fecha = %s", (day,))
        info = cursor.fetchone() or {}
        opened = info.get("abierto") and info["abierto"].replace(tzinfo=dt.timezone.utc).astimezone(ZONE)

        def order(row):
            if row["hora"] is None:
                return (2, 0, row["id"])
            seconds = row["hora"].total_seconds()
            # Before 04:00 it is the end of the day, unless the owner had already opened it.
            early = opened and opened.date() == day and seconds >= opened.hour * 3600 + opened.minute * 60
            if seconds < DAY_STARTS * 3600 and not early:
                seconds += 86400
            return (1, seconds, row["id"])

        rows = sorted(rows, key=order)
        meals = {}
        for row in rows:
            meals.setdefault(row["comida"], []).append(row)
        return {
            "fecha": day.isoformat(), "activo": day == self._active(cursor),
            "comidas": [{"comida": meal, "entradas": [self.entry_view(r) for r in items], "totales": self.totals(items)}
                        for meal, items in meals.items()],
            "totales": self.totals(rows), "peso_kg": plain(info.get("peso_kg")), "nota": info.get("nota")}

    def day(self, fecha=None):
        with self.transaction() as cursor:
            return self._day(cursor, date("fecha", fecha) if fecha else self._active(cursor))

    @staticmethod
    def _range(desde, hasta, limit=MAX_RANGE_DAYS):
        start, end = date("desde", desde), date("hasta", hasta)
        if end < start:
            raise Refused("hasta", "es anterior a desde")
        if limit and (end - start).days >= limit:
            raise Refused("hasta", f"el rango máximo es de {limit} días")
        return start, end

    def summary(self, desde, hasta):
        start, end = self._range(desde, hasta)
        with self.transaction() as cursor:
            cursor.execute("SELECT * FROM entrada WHERE fecha BETWEEN %s AND %s AND borrado IS NULL ORDER BY fecha",
                           (start, end))
            days = {}
            for row in cursor.fetchall():
                days.setdefault(row["fecha"], []).append(row)
            cursor.execute("SELECT fecha, peso_kg, nota FROM dia WHERE fecha BETWEEN %s AND %s "
                           "AND (peso_kg IS NOT NULL OR nota IS NOT NULL)", (start, end))
            info = {r["fecha"]: r for r in cursor.fetchall()}
        everything = [r for rows in days.values() for r in rows]
        average = {n: cents(sum((r[n] for r in everything), Decimal(0)) / len(days)) for n in NUTRIENTS} if days else None
        return plain({
            "desde": start, "hasta": end, "dias_con_registro": len(days), "promedio": average,
            "estimado_pct_kcal": self.totals(everything)["estimado_pct_kcal"],
            "dias": [{"fecha": d, "totales": self.totals(days[d]) if d in days else None,
                      "peso_kg": info.get(d, {}).get("peso_kg"), "nota": info.get(d, {}).get("nota")}
                     for d in sorted(set(days) | set(info))]})

    def search_entries(self, q=None, desde=None, hasta=None, comida=None, page=1, page_size=50):
        for field, value, top in (("page", page, 100000), ("page_size", page_size, MAX_PAGE)):
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= top:
                raise Refused(field, f"debe estar entre 1 y {top}")
        where, values = ["e.borrado IS NULL"], []
        if q:
            where.append("(e.nombre LIKE %s OR a.alias LIKE %s)")
            values += [like(text("q", q, 100))] * 2
        if desde:
            where.append("e.fecha >= %s")
            values.append(date("desde", desde))
        if hasta:
            where.append("e.fecha <= %s")
            values.append(date("hasta", hasta))
        if comida:
            where.append("e.comida = %s")
            values.append(choice("comida", comida, MEALS))
        source = f"FROM entrada e LEFT JOIN alimento a ON a.id = e.alimento_id WHERE {' AND '.join(where)}"
        with self.transaction() as cursor:
            cursor.execute(f"SELECT COUNT(*) AS n {source}", values)
            count = cursor.fetchone()["n"]
            cursor.execute(f"SELECT e.* {source} ORDER BY e.fecha DESC, e.hora DESC, e.id DESC LIMIT %s OFFSET %s",
                           [*values, page_size, (page - 1) * page_size])
            return {"total": count, "page": page, "entradas": [self.entry_view(r) for r in cursor.fetchall()]}

    def export_csv(self, desde, hasta):
        start, end = self._range(desde, hasta, limit=None)
        columns = ("fecha", "hora", "hora_origen", "comida", "nombre", "gramos", "cantidad_confirmada", *NUTRIENTS,
                   "fuente", "texto_original")
        with self.transaction() as cursor:
            cursor.execute("SELECT * FROM entrada WHERE fecha BETWEEN %s AND %s AND borrado IS NULL "
                           "ORDER BY fecha, hora, id", (start, end))
            rows = cursor.fetchall()
        output = io.StringIO()
        writer = csv.writer(output, lineterminator="\r\n")
        writer.writerow(columns)
        for row in rows:
            row["cantidad_confirmada"] = "sí" if row["cantidad_confirmada"] else "no"
            writer.writerow([self._cell(plain(row[c])) for c in columns])
        return output.getvalue()

    @staticmethod
    def _cell(value):
        """A spreadsheet must never read a text as a formula."""
        return "'" + value if isinstance(value, str) and value[:1] in "=+-@\t\r" and value else value

    def goals(self):
        return self.goals_value
