"""Food log administration (Sprint 025).

  migrate            apply pending schema and seed versions with the administration user
  seed-check FILE    check a food table before it becomes a seed version
"""

import csv
import hashlib
import pathlib
import re
import sys
from decimal import Decimal, InvalidOperation

import pymysql

from core import NUTRIENTS, STATES

HERE = pathlib.Path(__file__).parent
COLUMNS = ("nombre", "alias", "estado", *NUTRIENTS, "porcion_nombre", "porcion_g", "fuente", "referencia")
SOURCES = ("base", "estimado")
ALCOHOL = ("cerveza", "vino", "aguardiente", "ron", "whisky", "licor", "coctel", "cóctel")


def read_seed(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise SystemExit("missing columns: " + ", ".join(missing))
        return [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]


def check_seed(rows):
    """Return (errors that block the seed, doubts for the owner to compare with the source)."""
    errors, doubts, names = [], [], {}
    for line, row in enumerate(rows, start=2):
        name = row["nombre"]
        where = f"line {line} ({name or 'no name'})"
        if not name or len(name) > 120 or len(row["alias"]) > 500 or len(row["referencia"]) > 300:
            errors.append(f"{where}: name missing or a text is too long")
        for value in {v.strip().casefold() for v in [name, *row["alias"].split(";")] if v.strip()}:
            if value in names and names[value] != line:
                (errors if value == name.casefold() else doubts).append(f"{where}: '{value}' also on line {names[value]}")
            names.setdefault(value, line)
        if row["estado"] not in STATES:
            errors.append(f"{where}: estado must be {', '.join(STATES)}")
        if row["fuente"] not in SOURCES:
            errors.append(f"{where}: fuente must be {' or '.join(SOURCES)}")
        if row["fuente"] == "base" and not row["referencia"]:
            errors.append(f"{where}: a base value needs its referencia; without one it is estimado")
        try:
            v = {n: Decimal(row[n]) for n in NUTRIENTS}
            portion = Decimal(row["porcion_g"]) if row["porcion_g"] else None
        except InvalidOperation:
            errors.append(f"{where}: a number is missing or malformed")
            continue
        if any(not x.is_finite() or x < 0 for x in v.values()) or (portion is not None and portion <= 0):
            errors.append(f"{where}: negative or empty number")
            continue
        if v["kcal"] > 900 or v["prot_g"] + v["carb_g"] + v["grasa_g"] > 101 or v["fibra_g"] > v["carb_g"] + 1:
            doubts.append(f"{where}: impossible per 100 g, or fibre above carbohydrates")
        # Fibre gives 2 kcal/g or less, and tables differ on counting it as carbohydrate.
        high = 4 * v["prot_g"] + 4 * v["carb_g"] + 9 * v["grasa_g"]
        low = high - 4 * v["fibra_g"]
        slack = max(Decimal(15), v["kcal"] * Decimal("0.15"))
        if not low - slack <= v["kcal"] <= high + slack and not any(a in name.casefold() for a in ALCOHOL):
            doubts.append(f"{where}: {v['kcal']} kcal, but its nutrients give {low:.0f} to {high:.0f}")
        if portion is None or not 5 <= portion <= 800:
            doubts.append(f"{where}: typical portion missing or unusual ({row['porcion_g'] or '-'} g)")
    return errors, doubts


def statements(sql):
    sql = re.sub(r"^\s*--.*$", "", sql, flags=re.MULTILINE)
    return [s.strip() for s in sql.split(";") if s.strip()]


def pending(directory=HERE):
    files = [*(directory / "migrations").glob("*.sql"), *(directory / "seed").glob("*.csv")]
    ordered = sorted(files, key=lambda p: p.name)
    versions = [p.name.split("_")[0] for p in ordered]
    if len(set(versions)) != len(versions) or not all(re.fullmatch(r"\d{4}", v) for v in versions):
        raise SystemExit("every version needs its own 4-digit number")
    return ordered


def migrate(connection, directory=HERE):
    applied = []
    with connection.cursor() as cursor:
        cursor.execute("CREATE TABLE IF NOT EXISTS migracion (version VARCHAR(80) NOT NULL PRIMARY KEY, "
                       "huella CHAR(64) NOT NULL, aplicada DATETIME NOT NULL) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4")
        cursor.execute("SELECT version, huella FROM migracion")
        known = dict(cursor.fetchall())
        for path in pending(directory):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if path.name in known:
                if known[path.name] != digest:
                    raise SystemExit(f"{path.name} changed after it was applied; add a new version instead")
                continue
            if path.suffix == ".sql":
                for statement in statements(path.read_text(encoding="utf-8")):
                    cursor.execute(statement)
            else:
                rows = read_seed(path)
                errors, _ = check_seed(rows)
                if errors:
                    raise SystemExit(f"{path.name} has errors:\n" + "\n".join(errors))
                columns = [*COLUMNS, "semilla"]
                updates = ", ".join(f"{c} = IF(semilla, VALUES({c}), {c})" for c in COLUMNS if c != "nombre")
                cursor.executemany(
                    f"INSERT INTO alimento ({', '.join(columns)}, creado) VALUES ({', '.join(['%s'] * len(columns))}, "
                    f"UTC_TIMESTAMP()) ON DUPLICATE KEY UPDATE {updates}",
                    [[row[c] or (None if c != "alias" else "") for c in COLUMNS] + [True] for row in rows])
            cursor.execute("INSERT INTO migracion VALUES (%s, %s, UTC_TIMESTAMP())", (path.name, digest))
            connection.commit()
            applied.append(path.name)
    return applied


def main(argv):
    if argv[1:] == ["migrate"]:
        from server import connector
        connection = connector("ADMIN")()
        try:
            applied = migrate(connection)
        finally:
            connection.close()
        print("applied: " + ", ".join(applied) if applied else "nothing to apply")
        return 0
    if len(argv) == 3 and argv[1] == "seed-check":
        rows = read_seed(argv[2])
        errors, doubts = check_seed(rows)
        for title, items in (("ERROR", errors), ("CHECK", doubts)):
            for item in items:
                print(title, item)
        print(f"{len(rows)} foods, {len(errors)} errors, {len(doubts)} to compare with the source")
        return 1 if errors else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
