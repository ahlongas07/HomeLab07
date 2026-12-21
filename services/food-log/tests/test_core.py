"""Food log rules (Sprint 025), with synthetic data. See the README for how to run them."""

import csv
import io
import json
import threading
import unittest

from support import WHO, Clock, connect, core, create_database, manage

DB = "food_log_core"
RICE = dict(nombre="Arroz de prueba", alias="arroz; arrocito", kcal=130, prot_g=2.7, carb_g=28.2, grasa_g=0.3,
            fibra_g=0.4, fuente="propio", porcion_nombre="taza", porcion_g=150)
FREE = dict(nombre="Jugo inventado", gramos=200, cantidad_confirmada=False, kcal=90, prot_g=1, carb_g=21, grasa_g=0,
            fibra_g=0.5)


def setUpModule():
    create_database(DB)


class Case(unittest.TestCase):
    def setUp(self):
        connection = connect(DB)
        with connection.cursor() as cursor:
            cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
            for table in ("entrada", "alimento", "dia", "idempotencia", "auditoria"):
                cursor.execute(f"TRUNCATE {table}")
        connection.close()
        self.clock = Clock("2030-03-20 12:30")
        self.log = core.FoodLog(lambda: connect(DB), {"modo": "solo_medir"}, self.clock)
        self.rice = self.log.create_food(WHO, **RICE)["id"]
        self.keys = 0

    def eat(self, *items, comida="almuerzo", key=None, **options):
        self.keys += 1
        items = list(items) or [dict(alimento_id=self.rice, gramos=200, cantidad_confirmada=True)]
        return self.log.register(WHO, key or f"k{self.keys}", comida, items, "lo que dijo el dueño", **options)

    def refused(self, field, function, *args, **kwargs):
        with self.assertRaises(core.Refused) as raised:
            function(*args, **kwargs)
        self.assertEqual(raised.exception.field, field)

    def rows(self, sql):
        connection = connect(DB)
        with connection.cursor() as cursor:
            cursor.execute(sql)
            result = cursor.fetchall()
        connection.close()
        return result


class RegisterTest(Case):
    def test_known_food_is_calculated_and_free_food_is_estimated(self):
        answer = self.eat(dict(alimento_id=self.rice, gramos=200, cantidad_confirmada=True, kcal=9999), FREE)
        self.assertEqual(len(answer["ids"]), 2)
        self.assertEqual(answer["dia"]["kcal"], 350)           # 260 + 90; the 9999 sent is ignored
        self.assertEqual(answer["dia"]["prot_g"], 6.4)
        self.assertEqual(answer["dia"]["estimado"]["kcal"], 90)
        self.assertEqual(answer["dia"]["estimado_pct_kcal"], 26)
        entries = self.log.day()["comidas"][0]["entradas"]
        self.assertEqual([e["fuente"] for e in entries], ["propio", "estimado"])

    def test_estimated_amount_of_a_known_food_counts_as_estimated(self):
        answer = self.eat(dict(alimento_id=self.rice, gramos=100, cantidad_confirmada=False))
        self.assertEqual(answer["dia"]["estimado_pct_kcal"], 100)

    def test_all_or_nothing(self):
        good = dict(alimento_id=self.rice, gramos=100, cantidad_confirmada=True)
        self.refused("entradas[2].alimento_id", self.eat, good, dict(good, alimento_id=999), key="same")
        self.assertEqual(self.log.day()["comidas"], [])
        self.eat(good, key="same")                              # the refused key was not consumed

    def test_integrity_refusals(self):
        good = dict(alimento_id=self.rice, gramos=100, cantidad_confirmada=True)
        cases = [("entradas[1].gramos", dict(good, gramos=0)), ("entradas[1].gramos", dict(good, gramos=-5)),
                 ("entradas[1].gramos", dict(good, gramos="mucho")), ("entradas[1].gramos", dict(good, gramos=float("nan"))),
                 ("entradas[1].gramos", dict(good, gramos=True)), ("entradas[1].cantidad_confirmada", dict(good, cantidad_confirmada=None)),
                 ("entradas[1].kcal", dict(FREE, kcal=-1)), ("entradas[1].fibra_g", {k: v for k, v in FREE.items() if k != "fibra_g"}),
                 ("entradas[1].nombre", dict(FREE, nombre=" "))]
        for field, item in cases:
            self.refused(field, self.eat, item)
        self.refused("comida", self.eat, comida="brunch")
        self.refused("fecha", self.eat, fecha="2030-02-30")
        self.refused("fecha", self.eat, fecha="20/03/2030")
        self.refused("hora", self.eat, hora="25:00")
        self.refused("entradas", self.log.register, WHO, "k", "cena", [], "x")
        self.refused("entradas", self.eat, *[good] * 31)
        self.refused("texto_original", self.log.register, WHO, "k", "cena", [good], "x" * 2001)
        self.refused("clave_idempotencia", self.eat, key="con espacios")
        self.assertEqual(self.rows("SELECT COUNT(*) FROM entrada")[0][0], 0)

    def test_the_server_does_not_judge_amounts(self):
        self.assertEqual(self.eat(dict(alimento_id=self.rice, gramos=5000, cantidad_confirmada=True))["dia"]["kcal"], 6500)

    def test_retry_returns_the_first_answer(self):
        first = self.eat(key="retry")
        again = self.eat(key="retry")
        self.assertEqual(again["ids"], first["ids"])
        self.assertTrue(again["repetida"])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM entrada")[0][0], 1)
        self.refused("clave_idempotencia", self.eat, FREE, key="retry")

    def test_retries_at_the_same_time_create_one_entry(self):
        answers = []
        threads = [threading.Thread(target=lambda: answers.append(self.log.register(
            WHO, "both", "cena", [dict(FREE)], "x"))) for _ in range(6)]
        [t.start() for t in threads], [t.join() for t in threads]
        self.assertEqual(len(answers), 6)
        self.assertEqual({tuple(a["ids"]) for a in answers}, {tuple(answers[0]["ids"])})
        self.assertEqual(self.rows("SELECT COUNT(*) FROM entrada")[0][0], 1)


class TimeTest(Case):
    def entry(self, **options):
        answer = self.eat(**options)
        return self.log.day(answer["fecha"])["comidas"][0]["entradas"][0]

    def test_origin_of_each_time(self):
        self.assertEqual((self.entry()["hora"], self.entry()["hora_origen"]), ("12:30", "hora_registro"))
        yesterday = self.entry(fecha="2030-03-19")
        self.assertEqual((yesterday["hora"], yesterday["hora_origen"]), (None, "sin_hora"))
        stated = self.entry(fecha="2030-03-18", hora="13:05")
        self.assertEqual((stated["hora"], stated["hora_origen"]), ("13:05", "indicada"))
        today = self.entry(fecha="2030-03-20", comida="cena")
        self.assertEqual(today["hora_origen"], "hora_registro")

    def test_after_midnight_belongs_to_the_active_day_and_sorts_last(self):
        self.eat(comida="cena", hora="20:00")
        self.clock.set("2030-03-21 01:15")
        self.eat(comida="otro")
        day = self.log.day()
        self.assertEqual(day["fecha"], "2030-03-20")
        self.assertEqual([c["comida"] for c in day["comidas"]], ["cena", "otro"])

    def test_early_meal_of_a_day_already_opened_sorts_first(self):
        self.eat()
        self.clock.set("2030-03-21 02:00")
        self.log.new_day(WHO)
        self.clock.set("2030-03-21 02:30")
        self.eat(comida="pre-entreno")
        self.eat(comida="desayuno", hora="07:00")
        self.assertEqual([c["comida"] for c in self.log.day()["comidas"]], ["pre-entreno", "desayuno"])


class ActiveDayTest(Case):
    def test_changes_by_itself_at_four(self):
        for moment, day in (("2030-03-21 03:59", "2030-03-20"), ("2030-03-21 04:00", "2030-03-21")):
            self.clock.set(moment)
            self.assertEqual(self.log.active_day()["dia_activo"], day)

    def test_new_day(self):
        self.eat()
        self.clock.set("2030-03-20 17:00")
        opened = self.log.new_day(WHO)
        self.assertEqual((opened["dia_activo"], opened["cambio"], opened["cerrado"]["kcal"]), ("2030-03-21", True, 260))
        self.assertEqual(self.log.day()["totales"]["kcal"], 0)
        self.assertFalse(self.log.new_day(WHO)["cambio"])        # said twice: still empty
        self.eat()
        self.assertFalse(self.log.new_day(WHO)["cambio"])        # tomorrow is already open
        self.clock.set("2030-03-21 05:00")
        self.assertEqual(self.log.active_day()["dia_activo"], "2030-03-21")
        self.clock.set("2030-03-22 05:00")
        self.assertEqual(self.log.active_day()["dia_activo"], "2030-03-22")

    def test_said_in_the_morning_after_the_automatic_change(self):
        self.eat()
        self.clock.set("2030-03-21 07:00")
        self.assertEqual(self.log.new_day(WHO)["dia_activo"], "2030-03-21")
        self.assertFalse(self.log.new_day(WHO)["cambio"])

    def test_weight_and_note_keep_each_other(self):
        self.log.set_day(WHO, peso_kg=70.5)
        self.assertEqual(self.log.set_day(WHO, nota="entreno suave"), {"fecha": "2030-03-20", "peso_kg": 70.5, "nota": "entreno suave"})
        self.refused("peso_kg", self.log.set_day, WHO)
        self.refused("peso_kg", self.log.set_day, WHO, peso_kg=0)


class CorrectTest(Case):
    def test_correction_uses_the_values_of_the_registration(self):
        entry = self.eat()["ids"][0]
        self.log.correct_food(WHO, self.rice, kcal=500)
        self.assertEqual(self.log.day()["totales"]["kcal"], 260)
        self.assertEqual(self.log.correct_entry(WHO, entry, gramos=100)["dia"]["kcal"], 130)
        moved = self.log.correct_entry(WHO, entry, fecha="2030-03-19", hora="08:00", comida="desayuno")
        self.assertEqual((moved["fecha"], moved["entrada"]["hora_origen"]), ("2030-03-19", "indicada"))
        self.assertEqual(self.log.day()["comidas"], [])
        self.refused("entrada_id", self.log.correct_entry, WHO, entry)
        self.refused("gramos", self.log.correct_entry, WHO, entry, gramos=0)

    def test_free_food_scales_without_drift(self):
        entry = self.eat(dict(FREE, gramos=3, kcal=1))["ids"][0]
        self.log.correct_entry(WHO, entry, gramos=0.5)
        self.assertEqual(self.log.correct_entry(WHO, entry, gramos=300)["dia"]["kcal"], 100)

    def test_delete_restore_and_purge(self):
        entry = self.eat()["ids"][0]
        self.assertEqual(self.log.delete_entry(WHO, entry)["dia"]["kcal"], 0)
        self.assertEqual(self.log.search_entries()["total"], 0)
        self.assertEqual(self.log.summary("2030-03-20", "2030-03-20")["dias_con_registro"], 0)
        self.refused("entrada_id", self.log.delete_entry, WHO, entry)
        self.refused("entrada_id", self.log.correct_entry, WHO, entry, gramos=5)
        self.clock.set("2030-04-19 12:00")
        self.assertEqual(self.log.purge(), 0)
        self.assertEqual(self.log.restore_entry(WHO, entry)["dia"]["kcal"], 260)
        self.log.delete_entry(WHO, entry)
        self.clock.set("2030-05-20 12:00")
        self.assertEqual(self.log.purge(), 1)
        self.refused("entrada_id", self.log.restore_entry, WHO, entry)

    def test_foods(self):
        self.refused("nombre", self.log.create_food, WHO, **RICE)
        self.refused("fuente", self.log.create_food, WHO, **{**RICE, "nombre": "x", "fuente": "base"})
        self.refused("alimento_id", self.log.correct_food, WHO, 999, kcal=1)
        connection = connect(DB)
        connection.cursor().execute("UPDATE alimento SET semilla = TRUE")
        connection.commit(), connection.close()
        self.refused("alimento_id", self.log.correct_food, WHO, self.rice, kcal=1)

    def test_every_write_is_audited(self):
        entry = self.eat()["ids"][0]
        self.log.correct_entry(WHO, entry, gramos=50)
        self.log.delete_entry(WHO, entry), self.log.restore_entry(WHO, entry)
        self.log.set_day(WHO, peso_kg=70), self.log.new_day(WHO), self.log.correct_food(WHO, self.rice, kcal=131)
        rows = self.rows("SELECT accion, identidad, antes, despues FROM auditoria ORDER BY id")
        self.assertEqual([r[0] for r in rows], ["crear_alimento", "registrar", "corregir", "borrar", "restaurar",
                                                "registrar_dia", "nuevo_dia", "corregir_alimento"])
        self.assertEqual({r[1] for r in rows}, {WHO})
        self.assertEqual((json.loads(rows[2][2])["gramos"], json.loads(rows[2][3])["gramos"]), (200, 50))


class QueryTest(Case):
    def test_search_ignores_accents_case_and_wildcards(self):
        self.log.create_food(WHO, **{**RICE, "nombre": "Plátano maduro", "alias": "tajadas"})
        self.assertEqual(self.log.search_foods("PLATANO")["alimentos"][0]["nombre"], "Plátano maduro")
        self.assertEqual(self.log.search_foods("tajadas")["alimentos"][0]["nombre"], "Plátano maduro")
        self.assertEqual(self.log.search_foods("arroz")["alimentos"][0]["id"], self.rice)
        self.assertEqual(self.log.search_foods("%")["alimentos"], [])
        self.eat(dict(FREE, nombre="Ají casero"), fecha="2030-03-10", hora="12:00")
        self.eat(dict(FREE, nombre="Ají casero"), fecha="2030-03-12", hora="12:00")
        found = self.log.search_entries("aji")
        self.assertEqual([e["fecha"] for e in found["entradas"]], ["2030-03-12", "2030-03-10"])
        self.assertEqual(self.log.search_entries("arrocito")["total"], 0)
        self.eat()
        self.assertEqual(self.log.search_entries("arrocito")["total"], 1)
        self.assertEqual(len(self.log.search_entries(page_size=1, page=2)["entradas"]), 1)
        self.refused("page_size", self.log.search_entries, page_size=101)

    def test_summary_averages_only_days_with_entries(self):
        self.eat(fecha="2030-03-01"), self.eat(FREE, fecha="2030-03-05")
        self.log.set_day(WHO, fecha="2030-03-03", peso_kg=70)
        result = self.log.summary("2030-03-01", "2030-03-31")
        self.assertEqual((result["dias_con_registro"], result["promedio"]["kcal"]), (2, 175))
        self.assertEqual([d["fecha"] for d in result["dias"]], ["2030-03-01", "2030-03-03", "2030-03-05"])
        self.assertIsNone(self.log.summary("2031-01-01", "2031-01-02")["promedio"])
        self.log.summary("2030-01-01", "2030-04-02")             # 92 days
        self.refused("hasta", self.log.summary, "2030-01-01", "2030-04-03")
        self.refused("hasta", self.log.summary, "2030-01-02", "2030-01-01")

    def test_csv_never_starts_a_formula(self):
        self.eat(dict(FREE, nombre="=HYPERLINK(1)"), dict(FREE, nombre="con, coma"))
        rows = list(csv.DictReader(io.StringIO(self.log.export_csv("2030-03-20", "2030-03-20"))))
        self.assertEqual([r["nombre"] for r in rows], ["'=HYPERLINK(1)", "con, coma"])
        self.assertEqual((rows[0]["kcal"], rows[0]["cantidad_confirmada"], rows[0]["fuente"]), ("90", "no", "estimado"))


class MigrationTest(unittest.TestCase):
    def test_twice_changes_nothing(self):
        connection = connect(DB)
        self.assertEqual(manage.migrate(connection), [])
        connection.close()


if __name__ == "__main__":
    unittest.main()
