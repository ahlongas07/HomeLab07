"""Food log doors (Sprint 025): the MCP connector at /mcp and the read-only API at /api/v1/.

Logs and metrics never hold foods, amounts, weights, notes or tokens.
"""

import asyncio
import datetime as dt
import functools
import hashlib
import hmac
import json
import os
import tempfile
import threading
from collections import Counter
from typing import Annotated, Any, Literal

import jwt
import pymysql
import uvicorn
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

from core import FoodLog, Refused

COUNTS = Counter()
METRIC = "homelab07_food_log_"


def log(message):
    print(message, flush=True)


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"{name} is required")
    return value


def connector(prefix):
    options = {"host": required("FOOD_LOG_DB_HOST"), "database": required("FOOD_LOG_DB_NAME"),
               "user": required(f"FOOD_LOG_DB_{prefix}_USER"), "password": required(f"FOOD_LOG_DB_{prefix}_PASSWORD"),
               "charset": "utf8mb4", "collation": "utf8mb4_uca1400_ai_ci", "connect_timeout": 5, "read_timeout": 15,
               "write_timeout": 15, "autocommit": False}
    return lambda: pymysql.connect(**options)


def load_goals():
    raw = os.environ.get("FOOD_LOG_GOALS", "").strip()
    goals = json.loads(raw) if raw else {}
    if not isinstance(goals, dict):
        raise SystemExit("FOOD_LOG_GOALS must be a JSON object")
    return goals


# --- Connector sign-in (FL-14) ------------------------------------------------------------


class KeycloakVerifier:
    def __init__(self, issuer, jwks_url, client, audience, role):
        self.issuer, self.client, self.audience, self.role = issuer, client, audience, role
        self.keys = jwt.PyJWKClient(jwks_url, cache_keys=True, timeout=5)

    def claims(self, token):
        key = self.keys.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=self.audience, issuer=self.issuer, leeway=10,
                            options={"require": ["exp", "iat", "aud", "iss", "sub"]})
        if claims.get("typ") != "Bearer":
            raise PermissionError("token type")
        if claims.get("azp") != self.client:
            raise PermissionError("other client")
        if self.role not in (claims.get("realm_access") or {}).get("roles", []):
            raise PermissionError("role missing")
        return claims

    async def verify_token(self, token):
        try:
            claims = await asyncio.to_thread(self.claims, token)
        except Exception as error:  # every failure is a refusal; the token is never logged
            COUNTS["signin_refused"] += 1
            log(f"sign-in refused: {error if isinstance(error, PermissionError) else type(error).__name__}")
            return None
        return AccessToken(token=token, client_id=claims["azp"], scopes=claims.get("scope", "").split(),
                           expires_at=claims["exp"], subject=claims["sub"])


# --- Connector tools (FL-13) ---------------------------------------------------------------

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
RETRY = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
DELETE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

INSTRUCTIONS = """Registro de comidas del dueño. El servidor es la fuente de la verdad.
- Antes de guardar, corregir o borrar, muestra qué vas a hacer (alimento, gramos, kcal, proteína y qué es estimado) y
  espera un sí. Un sí cubre solo esa lista.
- Busca primero con buscar_alimento y usa alimento_id si hay buena coincidencia.
- El servidor no juzga cantidades: si algo parece raro (porción muy lejos de la típica, gramos confundidos con
  mililitros, un peso muy distinto al anterior, una fecha futura), pregunta antes de guardar.
- Envía texto_original con las palabras del dueño y una clave_idempotencia nueva por lista; repite la misma clave solo
  al reintentar la misma lista.
- Para "¿qué comí?" consulta el servidor, nunca la memoria de la conversación.
- Si las metas están en modo solo_medir, muéstralas como referencia y no juzgues lo que comió."""

Meal = Literal["pre-entreno", "desayuno", "media mañana", "almuerzo", "merienda", "cena", "otro"]
Day = Annotated[str, Field(description="AAAA-MM-DD, hora de Colombia")]
Clock = Annotated[str, Field(description="HH:MM en 24 horas")]


class Item(BaseModel):
    """Un alimento de la lista confirmada."""

    gramos: float = Field(description="Gramos comidos")
    cantidad_confirmada: bool = Field(description="true si se pesó o viene de la etiqueta; false si es estimada")
    alimento_id: int | None = Field(None, description="Id de buscar_alimento; el servidor calcula los nutrientes")
    nombre: str | None = Field(None, description="Solo sin alimento_id")
    kcal: float | None = Field(None, description="Solo sin alimento_id: total de esos gramos, no por 100 g")
    prot_g: float | None = None
    carb_g: float | None = None
    grasa_g: float | None = None
    fibra_g: float | None = None


def build_connector(food_log, domain, issuer, verifier):
    mcp = MCPServer("Registro de comidas", instructions=INSTRUCTIONS, token_verifier=verifier, log_level="WARNING",
                    auth=AuthSettings(issuer_url=issuer, resource_server_url=f"https://{domain}/mcp",
                                      scopes_supported=["openid"], validate_token_resource=False))

    def tool(annotations):
        def wrap(function):
            @functools.wraps(function)
            def call(*args, **kwargs):
                try:
                    answer = function(*args, **kwargs)
                except Refused as error:
                    COUNTS["mcp", "refused"] += 1
                    raise ToolError(f"{error.field}: {error.message}") from None
                except pymysql.err.MySQLError as error:
                    COUNTS["mcp", "error"] += 1
                    log(f"{function.__name__}: database error {error.args[0] if error.args else ''}")
                    raise ToolError("el registro no está disponible; no se guardó nada, intenta de nuevo") from None
                except Exception as error:
                    COUNTS["mcp", "error"] += 1
                    log(f"{function.__name__}: {type(error).__name__}")
                    raise ToolError("error interno; no se guardó nada") from None
                COUNTS["mcp", "ok"] += 1
                return answer
            return mcp.tool(annotations=annotations, structured_output=False)(call)
        return wrap

    def who():
        token = get_access_token()
        if not token or not token.subject:
            raise PermissionError("no identity")
        return f"conector:{token.subject}"[:80]

    given = lambda values: {k: v for k, v in values.items() if v is not None}

    @tool(READ)
    def buscar_alimento(q: str) -> dict[str, Any]:
        """Busca alimentos por nombre o alias, sin distinguir tildes. Valores por 100 g."""
        return food_log.search_foods(q)

    @tool(WRITE)
    def crear_alimento(nombre: str, kcal: float, prot_g: float, carb_g: float, grasa_g: float, fibra_g: float,
                       fuente: Literal["etiqueta", "propio", "estimado"], porcion_nombre: str | None = None,
                       porcion_g: float | None = None, alias: str | None = None,
                       estado: Literal["crudo", "cocido", "preparado"] | None = None) -> dict[str, Any]:
        """Crea un alimento propio con valores POR 100 g. Convierte los de la etiqueta si vienen por porción."""
        return food_log.create_food(who(), nombre=nombre, kcal=kcal, prot_g=prot_g, carb_g=carb_g, grasa_g=grasa_g,
                                    fibra_g=fibra_g, fuente=fuente, porcion_nombre=porcion_nombre, porcion_g=porcion_g,
                                    alias=alias, estado=estado)

    @tool(WRITE)
    def corregir_alimento(alimento_id: int, nombre: str | None = None, kcal: float | None = None,
                          prot_g: float | None = None, carb_g: float | None = None, grasa_g: float | None = None,
                          fibra_g: float | None = None, porcion_nombre: str | None = None, porcion_g: float | None = None,
                          alias: str | None = None) -> dict[str, Any]:
        """Corrige un alimento propio (valores por 100 g). No cambia las comidas ya registradas."""
        return food_log.correct_food(who(), alimento_id, **given(dict(
            nombre=nombre, kcal=kcal, prot_g=prot_g, carb_g=carb_g, grasa_g=grasa_g, fibra_g=fibra_g,
            porcion_nombre=porcion_nombre, porcion_g=porcion_g, alias=alias)))

    @tool(RETRY)
    def registrar_comida(clave_idempotencia: str, comida: Meal, entradas: list[Item], texto_original: str,
                         fecha: Day | None = None, hora: Clock | None = None) -> dict[str, Any]:
        """Guarda una comida YA CONFIRMADA por el dueño y devuelve los totales del día.

        Sin fecha usa el día activo. Sin hora usa la del registro, marcada como hora_registro.
        """
        return food_log.register(who(), clave_idempotencia, comida, [e.model_dump(exclude_none=True) for e in entradas],
                                 texto_original, fecha, hora)

    @tool(WRITE)
    def corregir_entrada(entrada_id: int, gramos: float | None = None, comida: Meal | None = None,
                         fecha: Day | None = None, hora: Clock | None = None,
                         cantidad_confirmada: bool | None = None) -> dict[str, Any]:
        """Corrige una entrada; al cambiar los gramos se recalculan sus nutrientes."""
        return food_log.correct_entry(who(), entrada_id, gramos, comida, fecha, hora, cantidad_confirmada)

    @tool(DELETE)
    def borrar_entrada(entrada_id: int) -> dict[str, Any]:
        """Borra una entrada. Se puede recuperar durante 30 días con restaurar_entrada."""
        return food_log.delete_entry(who(), entrada_id)

    @tool(WRITE)
    def restaurar_entrada(entrada_id: int) -> dict[str, Any]:
        """Recupera una entrada borrada en los últimos 30 días."""
        return food_log.restore_entry(who(), entrada_id)

    @tool(WRITE)
    def nuevo_dia() -> dict[str, Any]:
        """Abre el día siguiente cuando el dueño dice "hoy es un nuevo día".

        Si el día activo ya es hoy y tiene comidas, pregunta antes: abriría mañana.
        """
        return food_log.new_day(who())

    @tool(WRITE)
    def registrar_dia(peso_kg: float | None = None, nota: str | None = None, fecha: Day | None = None) -> dict[str, Any]:
        """Guarda el peso en ayunas, la nota del día o los dos. La nota reemplaza la anterior."""
        return food_log.set_day(who(), fecha, peso_kg, nota)

    @tool(READ)
    def ver_dia(fecha: Day | None = None) -> dict[str, Any]:
        """Comidas, horas, totales, peso y nota de un día. Sin fecha, el día activo."""
        return food_log.day(fecha)

    @tool(READ)
    def resumen(desde: Day, hasta: Day) -> dict[str, Any]:
        """Totales por día y promedio de los días con registro, hasta 92 días."""
        return food_log.summary(desde, hasta)

    @tool(READ)
    def buscar_comidas(q: str | None = None, desde: Day | None = None, hasta: Day | None = None,
                       comida: Meal | None = None, page: int = 1) -> dict[str, Any]:
        """En qué días y comidas aparece un alimento, de lo más reciente a lo más antiguo."""
        return food_log.search_entries(q, desde, hasta, comida, page)

    @tool(READ)
    def ver_metas() -> dict[str, Any]:
        """Metas diarias y modo (por ejemplo, solo_medir)."""
        return food_log.goals()

    return mcp


# --- Read-only API (FL-12) ------------------------------------------------------------------


def api_routes(food_log, token_sha256):
    def endpoint(function):
        async def handle(request):
            scheme, _, token = request.headers.get("authorization", "").partition(" ")
            digest = hashlib.sha256(token.strip().encode()).hexdigest()
            if scheme.lower() != "bearer" or not hmac.compare_digest(digest, token_sha256):
                COUNTS["signin_refused"] += 1
                COUNTS["api", "4xx"] += 1
                return JSONResponse({"error": "token"}, 401, {"WWW-Authenticate": "Bearer"})
            if request.method not in ("GET", "HEAD"):
                COUNTS["api", "4xx"] += 1
                return JSONResponse({"error": "solo lectura"}, 405, {"Allow": "GET"})
            try:
                answer = await asyncio.to_thread(function, request)
            except Refused as error:
                COUNTS["api", "4xx"] += 1
                return JSONResponse({"error": error.message, "campo": error.field}, 404 if error.missing else 400)
            except Exception as error:
                COUNTS["api", "5xx"] += 1
                log(f"api: {type(error).__name__}")
                return JSONResponse({"error": "error interno"}, 500)
            COUNTS["api", "2xx"] += 1
            return answer if isinstance(answer, Response) else JSONResponse(answer)
        return handle

    def arg(request, name):
        return request.query_params.get(name) or None

    def whole(request, name, default):
        value = arg(request, name)
        if value is None:
            return default
        if not value.isdigit():
            raise Refused(name, "no es un número entero")
        return int(value[:9])

    handlers = {
        "/alimentos": lambda r: food_log.search_foods(arg(r, "q") or ""),
        "/entradas": lambda r: food_log.search_entries(arg(r, "q"), arg(r, "desde"), arg(r, "hasta"), arg(r, "comida"),
                                                       whole(r, "page", 1), whole(r, "page_size", 50)),
        "/dias/{fecha}": lambda r: food_log.day(r.path_params["fecha"]),
        "/dia-activo": lambda r: food_log.active_day(),
        "/resumen": lambda r: food_log.summary(arg(r, "desde") or "", arg(r, "hasta") or ""),
        "/export.csv": lambda r: PlainTextResponse(food_log.export_csv(arg(r, "desde") or "", arg(r, "hasta") or ""),
                                                   media_type="text/csv; charset=utf-8"),
        "/metas": lambda r: food_log.goals(),
    }
    methods = ["GET", "POST", "PUT", "PATCH", "DELETE"]
    return [Route("/api/v1" + path, endpoint(handler), methods=methods) for path, handler in handlers.items()]


# --- Metrics and housekeeping (FL-16) ---------------------------------------------------------


def render_metrics(food_log, now):
    with food_log.transaction() as cursor:
        active = food_log._active(cursor)
        cursor.execute("SELECT COUNT(*) AS n, COALESCE(SUM(NOT cantidad_confirmada OR fuente = 'estimado'), 0) AS e "
                       "FROM entrada WHERE fecha = %s AND borrado IS NULL", (active,))
        today = cursor.fetchone()
        cursor.execute("SELECT accion, COUNT(*) AS n FROM auditoria WHERE momento >= %s GROUP BY accion",
                       (food_log.utc() - dt.timedelta(days=1),))
        actions = {r["accion"]: r["n"] for r in cursor.fetchall()}
    lines = []

    def metric(name, kind, help_text, samples):
        lines.append(f"# HELP {METRIC}{name} {help_text}\n# TYPE {METRIC}{name} {kind}")
        lines.extend(f"{METRIC}{name}{labels} {value}" for labels, value in samples)

    metric("active_day_entries", "gauge", "Entries of the active day.", [("", today["n"])])
    metric("active_day_estimated_entries", "gauge", "Entries of the active day with an estimated amount or source.",
           [("", int(today["e"]))])
    metric("writes_last_day", "gauge", "Writes of the last 24 hours by action.",
           [(f'{{action="{a}"}}', actions.get(a, 0)) for a in ("registrar", "corregir", "borrar", "restaurar")])
    metric("requests_total", "counter", "Requests by door and result since the start.",
           [(f'{{door="{d}",result="{r}"}}', COUNTS[d, r]) for d, results in
            (("mcp", ("ok", "refused", "error")), ("api", ("2xx", "4xx", "5xx"))) for r in results])
    metric("signin_refused_total", "counter", "Refused sign-ins since the start.", [("", COUNTS["signin_refused"])])
    metric("last_success_timestamp_seconds", "gauge", "Last time the database answered.", [("", int(now))])
    return "\n".join(lines) + "\n"


def housekeeping(food_log, directory, stop):
    """Metrics every minute and the removal of expired entries every day."""
    purged = None
    while not stop.is_set():
        try:
            if purged != food_log.utc().date():
                food_log.purge()
                purged = food_log.utc().date()
            content = render_metrics(food_log, dt.datetime.now(dt.timezone.utc).timestamp())
            descriptor, temporary = tempfile.mkstemp(prefix=".food_log.", dir=directory)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(content)
            os.chmod(temporary, 0o644)
            os.replace(temporary, os.path.join(directory, "food_log.prom"))
        except Exception as error:
            log(f"housekeeping: {type(error).__name__}")
        stop.wait(60)


def build_app():
    domain, issuer = required("FOOD_LOG_DOMAIN"), required("FOOD_LOG_ISSUER")
    token_sha256 = required("FOOD_LOG_REST_TOKEN_SHA256").lower()
    if len(token_sha256) != 64:
        raise SystemExit("FOOD_LOG_REST_TOKEN_SHA256 must be a SHA-256 in hexadecimal")
    goals = load_goals()
    writer, reader = FoodLog(connector("APP"), goals), FoodLog(connector("READ"), goals)
    verifier = KeycloakVerifier(issuer, required("FOOD_LOG_JWKS_URL"), required("FOOD_LOG_CLIENT"),
                                required("FOOD_LOG_AUDIENCE"), required("FOOD_LOG_ROLE"))
    mcp = build_connector(writer, domain, issuer, verifier)
    app = mcp.streamable_http_app(stateless_http=True, json_response=True, max_request_body_size=1 << 20,
                                  transport_security=TransportSecuritySettings(allowed_hosts=[domain]))

    async def health(request):
        return PlainTextResponse("ok")

    app.router.routes.extend([*api_routes(reader, token_sha256), Route("/healthz", health)])
    return app, writer


def main():
    app, writer = build_app()
    stop = threading.Event()
    threading.Thread(target=housekeeping, args=(writer, os.environ.get("FOOD_LOG_METRICS", "/metrics"), stop),
                     daemon=True).start()
    log("food log started")
    uvicorn.run(app, host="0.0.0.0", port=8080, access_log=False, log_level="warning")
    stop.set()


if __name__ == "__main__":
    main()
