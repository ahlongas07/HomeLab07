"""Connector, API, metrics and seed of the food log (Sprint 025), with synthetic keys and data."""

import hashlib
import http.server
import json
import os
import pathlib
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

import jwt
import pymysql
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa

from support import ROOT, WHO, connect, core, create_database, manage

DB, DOMAIN, ISSUER = "food_log_doors", "food.example.invalid", "https://id.example.invalid/realms/r"
API_TOKEN = "synthetic-api-token"
GOOD, BAD = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
FOOD = dict(nombre="Avena de prueba", kcal=380, prot_g=13, carb_g=67, grasa_g=7, fibra_g=10, fuente="etiqueta")


class Keys(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(GOOD.public_key())) | {"kid": "k", "alg": "RS256", "use": "sig"}
        self.send_response(200), self.end_headers(), self.wfile.write(json.dumps({"keys": [jwk]}).encode())

    def log_message(self, *args):
        pass


def sign(key=GOOD, alg="RS256", **claims):
    now = int(time.time())
    base = dict(iss=ISSUER, aud="food-log", azp="food-log-connector", typ="Bearer", sub="owner", iat=now, exp=now + 300,
                realm_access={"roles": ["food-log"]}) | claims
    return jwt.encode({k: v for k, v in base.items() if v is not None}, key, algorithm=alg, headers={"kid": "k"})


def http_call(path, token=None, body=None, method=None, host=DOMAIN):
    headers = {"Host": host, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request("http://127.0.0.1:8080" + path, headers=headers, method=method,
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, response.headers, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read().decode()


def rpc(method, params=None, token=None):
    status, _, body = http_call("/mcp", token or sign(), {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
    return status, json.loads(body) if body else {}


def tool(name, **arguments):
    result = rpc("tools/call", {"name": name, "arguments": arguments})[1]["result"]
    text = "".join(c["text"] for c in result["content"])
    return (None, text) if result.get("isError") else (json.loads(text), None)


def setUpModule():
    global server
    create_database(DB)
    keys = http.server.ThreadingHTTPServer(("127.0.0.1", 9000), Keys)
    threading.Thread(target=keys.serve_forever, daemon=True).start()
    root = dict(HOST=os.environ["TEST_DB_HOST"], NAME=DB, APP_USER="root", APP_PASSWORD=os.environ["TEST_DB_PASSWORD"],
                READ_USER="root", READ_PASSWORD=os.environ["TEST_DB_PASSWORD"])
    os.environ.update({f"FOOD_LOG_DB_{k}": v for k, v in root.items()})
    os.environ.update(FOOD_LOG_DOMAIN=DOMAIN, FOOD_LOG_ISSUER=ISSUER, FOOD_LOG_JWKS_URL="http://127.0.0.1:9000/",
                      FOOD_LOG_CLIENT="food-log-connector", FOOD_LOG_AUDIENCE="food-log", FOOD_LOG_ROLE="food-log",
                      FOOD_LOG_GOALS='{"modo": "solo_medir", "kcal": 1234}',
                      FOOD_LOG_REST_TOKEN_SHA256=hashlib.sha256(API_TOKEN.encode()).hexdigest())
    import server as module
    server = module
    app, module.test_writer = module.build_app()
    runner = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8080, access_log=False, log_level="error"))
    threading.Thread(target=runner.run, daemon=True).start()
    while not runner.started:
        time.sleep(0.05)


class SignInTest(unittest.TestCase):
    def test_discovery(self):
        status, headers, _ = http_call("/mcp", body={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(status, 401)
        self.assertIn(f'resource_metadata="https://{DOMAIN}/.well-known/oauth-protected-resource/mcp"', headers["WWW-Authenticate"])
        metadata = json.loads(http_call("/.well-known/oauth-protected-resource/mcp")[2])
        self.assertEqual((metadata["resource"], metadata["authorization_servers"]), (f"https://{DOMAIN}/mcp", [ISSUER]))

    def test_every_other_token_is_refused(self):
        now = int(time.time())
        tokens = {"expired": sign(exp=now - 60), "issuer": sign(iss="https://x.invalid"), "audience": sign(aud="account"),
                  "client": sign(azp="other"), "role": sign(realm_access={"roles": []}), "key": sign(key=BAD),
                  "id token": sign(typ="ID"), "no expiry": sign(exp=None), "no subject": sign(sub=None),
                  "hs256": sign(key="k" * 40, alg="HS256"), "garbage": "abc", "api token": API_TOKEN}
        for name, token in tokens.items():
            self.assertEqual(rpc("tools/list", token=token)[0], 401, name)
        self.assertEqual(http_call("/mcp", sign(), {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, host="evil.invalid")[0], 421)


class ConnectorTest(unittest.TestCase):
    def test_tools_and_annotations(self):
        tools = {t["name"]: t["annotations"] for t in rpc("tools/list")[1]["result"]["tools"]}
        self.assertEqual(set(tools), {"buscar_alimento", "crear_alimento", "corregir_alimento", "registrar_comida",
                                      "corregir_entrada", "borrar_entrada", "restaurar_entrada", "nuevo_dia",
                                      "registrar_dia", "ver_dia", "resumen", "buscar_comidas", "ver_metas"})
        self.assertEqual({n for n, a in tools.items() if a["readOnlyHint"]},
                         {"buscar_alimento", "ver_dia", "resumen", "buscar_comidas", "ver_metas"})
        self.assertEqual({n for n, a in tools.items() if a.get("destructiveHint")}, {"borrar_entrada"})

    def test_a_meal_from_end_to_end(self):
        food = tool("crear_alimento", **FOOD)[0]["id"]
        self.assertEqual(tool("buscar_alimento", q="avena")[0]["alimentos"][0]["id"], food)
        meal = dict(clave_idempotencia="m1", comida="media mañana", texto_original="comí avena",
                    entradas=[dict(alimento_id=food, gramos=50, cantidad_confirmada=True)])
        saved = tool("registrar_comida", **meal)[0]
        self.assertEqual(saved["dia"]["kcal"], 190)
        self.assertTrue(tool("registrar_comida", **meal)[0]["repetida"])
        entry = saved["ids"][0]
        self.assertEqual(tool("corregir_entrada", entrada_id=entry, gramos=100)[0]["dia"]["kcal"], 380)
        self.assertEqual(tool("borrar_entrada", entrada_id=entry)[0]["dia"]["kcal"], 0)
        self.assertEqual(tool("restaurar_entrada", entrada_id=entry)[0]["dia"]["kcal"], 380)
        self.assertEqual(tool("registrar_dia", nota="bien")[0]["nota"], "bien")
        self.assertEqual(tool("ver_dia")[0]["comidas"][0]["comida"], "media mañana")
        self.assertEqual(tool("buscar_comidas", q="AVENA")[0]["total"], 1)
        self.assertEqual(tool("ver_metas")[0]["kcal"], 1234)
        connection = connect(DB)
        with connection.cursor() as cursor:
            cursor.execute("SELECT DISTINCT creado_por FROM entrada")
            self.assertEqual(cursor.fetchall(), ((WHO,),))
        connection.close()

    def test_mistakes_say_what_to_correct_and_crashes_say_nothing(self):
        self.assertIn("entrada_id: no existe la entrada 9999", tool("corregir_entrada", entrada_id=9999, gramos=5)[1])
        self.assertIsNotNone(tool("registrar_comida", clave_idempotencia="x", comida="brunch", texto_original="x", entradas=[])[1])
        original = server.test_writer._connect
        server.test_writer._connect = lambda: (_ for _ in ()).throw(pymysql.err.OperationalError(2003, "secret host"))
        try:
            error = tool("ver_dia")[1]
        finally:
            server.test_writer._connect = original
        self.assertIn("no se guardó nada", error)
        self.assertNotIn("secret", error)


class ApiTest(unittest.TestCase):
    def test_reads_only_with_its_own_token(self):
        for token in (None, "wrong", sign()):
            self.assertEqual(http_call("/api/v1/dia-activo", token)[0], 401)
        today = json.loads(http_call("/api/v1/dia-activo", API_TOKEN)[2])["dia_activo"]
        for path in (f"/dias/{today}", f"/resumen?desde={today}&hasta={today}", "/entradas?q=avena&page_size=5",
                     "/alimentos?q=avena", "/metas", f"/export.csv?desde={today}&hasta={today}"):
            self.assertEqual(http_call("/api/v1" + path, API_TOKEN)[0], 200, path)
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            self.assertEqual(http_call("/api/v1/entradas", API_TOKEN, {}, method)[0], 405, method)
        self.assertEqual(http_call("/api/v1/entradas", None, {}, "POST")[0], 401)
        for path in ("/dias/2030-02-30", "/resumen", "/entradas?page=x", "/alimentos"):
            status, _, body = http_call("/api/v1" + path, API_TOKEN)
            self.assertEqual((status, bool(json.loads(body)["campo"])), (400, True), path)
        self.assertEqual(http_call("/api/v1/auditoria", API_TOKEN)[0], 404)


class MetricsTest(unittest.TestCase):
    def test_metrics_hold_only_counts(self):
        text = server.render_metrics(server.test_writer, 1)
        self.assertIn("homelab07_food_log_active_day_entries ", text)
        for word in ("vena", "kcal", "peso", "bien", "owner"):
            self.assertNotIn(word, text)
        for line in text.splitlines():
            if not line.startswith("#"):
                self.assertRegex(line, r'^homelab07_food_log_[a-z_]+(\{[a-z]+="[a-z0-9]+"(,[a-z]+="[a-z0-9]+")?\})? \d+$')


class SeedTest(unittest.TestCase):
    HEAD = ",".join(manage.COLUMNS) + "\n"

    def check(self, *lines):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", encoding="utf-8", delete=False) as handle:
            handle.write(self.HEAD + "\n".join(lines) + "\n")
        return manage.check_seed(manage.read_seed(handle.name))

    def test_check(self):
        good = "Arroz blanco,arroz,cocido,130,2.7,28.2,0.3,0.4,taza,150,base,Tabla X código 1"
        self.assertEqual(self.check(good), ([], []))
        errors, _ = self.check(good, good)
        self.assertIn("also on line 2", errors[0])
        for bad in ("X,,cocido,130,2.7,28,0.3,0.4,taza,150,base,", "X,,frito,130,2.7,28,0.3,0.4,t,150,estimado,",
                    "X,,cocido,,2.7,28,0.3,0.4,t,150,estimado,", "X,,cocido,-1,2.7,28,0.3,0.4,t,150,estimado,"):
            self.assertTrue(self.check(bad)[0], bad)
        self.assertIn("its nutrients give", self.check("X,,cocido,400,2.7,28,0.3,0.4,t,150,base,T")[1][0])
        self.assertIn("portion", self.check("X,,cocido,130,2.7,28.2,0.3,0.4,,,base,T")[1][0])

    def test_seed_loads_once_and_never_replaces_an_own_food(self):
        folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "migrations", folder / "migrations")
        (folder / "seed").mkdir()
        (folder / "seed" / "9001_x.csv").write_text(
            self.HEAD + "Avena de prueba,,crudo,1,0,0,0,0,taza,40,base,T\nPapa sintética,,cocido,87,1.9,20,0.1,1.8,una,150,base,T\n",
            encoding="utf-8")
        log = core.FoodLog(lambda: connect(DB))
        if not log.search_foods("Avena de prueba")["alimentos"]:
            log.create_food(WHO, **FOOD)
        connection = connect(DB)
        self.assertEqual(manage.migrate(connection, folder), ["9001_x.csv"])
        self.assertEqual(manage.migrate(connection, folder), [])
        self.assertEqual(log.search_foods("Avena de prueba")["alimentos"][0]["kcal"], 380)
        potato = log.search_foods("papa sintetica")["alimentos"][0]
        self.assertEqual((potato["kcal"], potato["propio"], potato["fuente"]), (87, False, "base"))
        (folder / "seed" / "9001_x.csv").write_text(self.HEAD, encoding="utf-8")
        with self.assertRaises(SystemExit):
            manage.migrate(connection, folder)
        connection.close()


if __name__ == "__main__":
    unittest.main()
