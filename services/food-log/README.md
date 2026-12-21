# Food Log

## Purpose

Keeps the owner's meals, fasting weight and daily notes. The owner tells the
assistant what was eaten, from the phone; the assistant turns it into foods and
grams, and this service validates, calculates and stores it.

## Responsibilities

- Serve the connector at `/mcp` (reads and writes) and the read-only API at
  `/api/v1/`, over the same rules.
- Calculate nutrients and totals, and show how much of each is estimated.
- Keep the foods, the active day, recoverable deletions and the audit.

It has no model, user interface or outbound call, and never reads medical
exams.

## Technology

| Component | Choice |
|---|---|
| Runtime | Python 3.13 on Alpine, pinned by digest, with the shared hardening of HomeLab07 Python images (`docs/security/VULNERABILITY_MANAGEMENT.md`) |
| Connector | Official MCP Python SDK, streamable HTTP without sessions |
| Sign-in | Keycloak access tokens, checked with PyJWT |
| Data | Shared MariaDB, own database |
| Packages | Pinned by hash in `requirements.txt`; pip is removed from the image |

## Directory Structure

```text
services/food-log/
├── core.py        rules and queries
├── server.py      connector, API, sign-in and metrics
├── manage.py      migrations and food table check
├── migrations/    schema versions
├── seed/          reviewed food tables, one version each
└── tests/
```

## Configuration

Copy `.env.example` to `HomeLab07.private/env/food-log.env`, mode `600`.

Keycloak, created by hand in `<realm>`:

- realm role `<food-log-role>`, assigned only to the owner's account;
- client `<connector-client>`: client authentication on, standard flow only,
  PKCE `S256` required, the assistant's callback as the only redirect URI, no
  web origin;
- in its dedicated scope: an audience mapper that adds
  `<food-log-audience>` to the access token, full scope off, and only
  `<food-log-role>` assigned.

Removing the role from the account closes the connector within minutes.

Three database users keep each part to what it needs:

| User | Rights |
|---|---|
| Administration | The whole database; used only by `operation/food-log.sh` and never given to the running service |
| Connector | Reads and writes foods, entries, days and keys; adds to the audit, of which it can read only the time and the action |
| API | Reads foods, entries and days |

## Deployment

```bash
./operation/compose.sh food-log build
./operation/food-log.sh token      # keep the token; its SHA-256 goes in the environment
./operation/food-log.sh db-init    # database, users, schema and rights
./operation/compose.sh food-log up -d
```

The domain must be in `caddy.env` as `CADDY_FOOD_LOG_DOMAIN` before the route
reaches the host.

The owner adds the connector once on the assistant's web, with the address
`https://<food-log-domain>/mcp`, the option for an own OAuth client, and the
client's identifier and secret. From then on it works from the phone.

For the project threads, add to the assistant's environment the domain and the
header `Authorization: Bearer <rest-token>`, with an own `User-Agent`.

### Food table

```bash
./operation/food-log.sh seed-check foods.csv
```

`ERROR` lines block the table; the owner compares the `CHECK` lines with their
source. A reviewed table is added as `seed/NNNN_name.csv` and loaded with
`./operation/food-log.sh migrate`. An applied version never changes: a
correction is a new version. A seed never replaces an own food with the same
name.

## Assistant instructions

The connector sends its basic rules by itself. The owner adds these to the
assistant's project and to its follow-up skill:

> - Para registrar comidas usa el conector del registro de comidas. Antes de
>   guardar, corregir o borrar, muéstrame alimento, gramos, kcal y proteína, y
>   qué es estimado; espera mi sí. Un sí cubre solo esa lista.
> - Busca primero el alimento y usa su id si coincide bien. Si viene de una
>   etiqueta, créalo antes como alimento propio, por 100 g.
> - Pregúntame antes de guardar si algo se ve raro: una porción muy lejos de la
>   típica, más de 900 kcal o de 100 g de un nutriente por 100 g, un peso muy
>   distinto al último, una fecha futura, o gramos confundidos con onzas o
>   mililitros.
> - Si cuento una comida que ya pasó sin decir la hora, pregúntame la hora
>   aproximada.
> - Cuando diga "hoy es un nuevo día", abre el día. Si el día activo ya es hoy
>   y tiene comidas, pregúntame antes.
> - Envía mis palabras en `texto_original` y una clave nueva por lista. Repite la
>   misma clave solo al reintentar.
> - Convierte "ayer" o "el martes" a una fecha, en hora de Colombia.
> - Para "¿qué comí?" consulta siempre el registro, nunca tu memoria.
> - En modo `solo_medir`, las metas son solo referencia: no juzgues lo que comí.

## Validation

The tests need a disposable MariaDB, given by `TEST_DB_HOST` and
`TEST_DB_PASSWORD`, and run inside the image with the `tests` folder mounted at
`/srv/food-log/tests`:

```bash
python3 -m unittest discover -s tests
```

On the host: `./operation/compose.sh food-log config --quiet`, the security
audit, a `401` from `/mcp` and `/api/v1/dia-activo` without a token through the
public route, and one meal registered, corrected, deleted and restored from
the phone.

## Backup

The platform's MariaDB dump holds the whole database, taken in one transaction
while the service runs. There is no other state.

## Restore

See [Disaster Recovery](../../docs/backup/DISASTER_RECOVERY.md#food-log). A
single deleted entry is restored through the connector for 30 days.

## Security

- Public only through Cloudflare and Caddy; no published port.
- The connector checks signature, issuer, expiry, audience, client, token type
  and role on every call. The two doors do not accept each other's token.
- The API is limited twice: it answers `405` to any write, and its database
  user can only read.
- Container baseline: non-root user, read-only root file system,
  `cap_drop: ALL`, `no-new-privileges`, memory and PID limits.
- It makes no outbound call, although the proxy network has a route outside.
- Logs and metrics hold counts and error types, never foods, amounts, weights,
  notes or tokens. Unexpected errors never reach the assistant in detail.

## Rollback

Stop and remove the container and disable `<connector-client>`. The database
stays until the owner decides to delete it.

## Related Sprint

[Sprint 025 — Food Log Service](../../sprints/SPRINT-025.md)
