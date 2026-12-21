# SPRINT-025 — Food Log Service

**Status:** In progress — approved by the owner 2026-12-21; connector proof
(FL-00) passed the same day, next-day check pending; service deployed the
same day with its food table; first meal registered from the phone the same
day (7 entries in one operation, stored only after the owner approved it), and
an entry corrected, another deleted and restored, all correct in the database;
backup restore and time per meal pending

**Classification:** Application Service

**Phase:** Phase 3 — Local Services And Platform Operations

**Depends On:** Sprint 002 (shared MariaDB), Sprint 017 and Sprint 018
(reverse proxy and origin trust), Sprint 021 (container baseline),
[SPIKE-002](SPIKE-002.md) (Keycloak as identity provider).

---

## Decisions recorded for this document

Stated by the owner in the initial specification (2026-12-18 and 2026-12-19):

- **The server holds the truth; the assistant registers and interprets.** The
  service has no model, no agent and no user interface. It validates, stores
  and calculates.
- **Two doors to the same data.** A REST API for the assistant's project
  threads, with a token injected by their environment, and a remote MCP
  connector for the assistant's chat, used mostly from the phone.
- **The assistant writes only after the owner confirms** the list it shows.
- **MariaDB.** The data goes to its own database on the shared instance.

Confirmed by the owner with the approval of this Sprint (2026-12-21):

- **Reduced first delivery.** Photos and files, timed events, and watch
  activity with its energy balance are not part of this Sprint. Symptoms and
  training are written in the note of the day.
- **MariaDB over a document database.** What the owner says is free text, but
  what reaches the server always has the same fields, and the main queries
  are sums and averages by date. MariaDB is already operated, secured and
  backed up; `texto_original` keeps the free text and the audit uses JSON
  columns.
- **Registered only from the phone (owner, 2026-12-21).** The owner always
  carries the phone and logs everything there. The web is used once, to add
  the connector, and otherwise only to consult from the laptop.
- **One door writes.** Only the connector writes, with the owner's sign-in.
  The REST API is read-only: its token is fixed, so a leak could show the log
  but never change it, and the project threads only need to read.
- **Connector proven first (owner, 2026-12-21).** The connector is the only
  public door that writes and the only part of the design not yet tried on
  the platform, so a disposable proof comes before any other work (FL-00).
- **Keycloak validation pattern.** The connector validates Keycloak access
  tokens by issuer, audience, signature keys and expiry, the pattern the
  JuanchoAI API already uses. The discovery and user sign-in the connector
  needs are added here.
- **Accepted risk: confirmation is not enforceable.** The server cannot know
  whether the owner confirmed a list. Confirmation is an instruction to the
  assistant plus the permission prompt of its app, which the owner can
  disable. Recoverable deletion and the audit limit the effect of a mistake.
- **Plausibility belongs to the assistant (owner, 2026-12-21).** The owner is
  the only user, so the server does not second-guess the owner. Checks for
  absurd amounts live in the assistant's skill; the server keeps only the
  integrity of the data.
- **The project threads stay out of this Sprint (owner, 2026-12-21).** The
  REST API is built, tested and deployed, but closed: no `<rest-token>` is
  issued, so every request is refused. Its use on the target host is not part
  of the validation.
- **Accepted risk: health-related data reaches the assistant's provider.**
  Everything the assistant reads or writes passes through it.

## Placeholders and private values

| Placeholder | Kept in | Meaning |
|---|---|---|
| `<food-log-domain>` | private configuration | Public domain of the service |
| `<realm>` | private configuration | Keycloak realm that signs in the owner |
| `<connector-client>` | private configuration | Keycloak client of the connector, created by hand |
| `<assistant-callback-url>` | private configuration | The only redirect URI of `<connector-client>` |
| `<food-log-role>` | private configuration | Role that allows the connector; assigned only to the owner |
| `<goals>` | private configuration | Daily goals and the "measure only" mode |
| `<rest-token>` | private configuration | Token of the project threads; the server keeps only its SHA-256 |

Weights, goals, meals and notes are personal data: none is written in the
repository, logs or metrics.

## Objective

Let the owner register a meal by telling the assistant, in one sentence and
in less than 30 seconds, and answer "what did I eat on day X" from the server
instead of from a conversation, so a complete 14-day intake log can start.

## Scope

### Included

- A disposable connector proof as the first step (FL-00).
- The `food-log` service: rules, REST API and MCP connector in one container
  (FL-01 to FL-16).
- Its database, versioned migrations and reviewed food seed.
- The Keycloak client, role and audience of the connector.
- The public route, metrics, backup coverage and restore procedure.
- The text to add to the assistant's project instructions, and the steps to
  add the domain and `<rest-token>` to its environment, as for Paperless-ngx,
  when the owner opens the REST API.

### Excluded

- Photos, labels as files, exports to the NAS and any Nextcloud library.
- Timed events (symptoms, satiety, training, energy).
- Watch activity and energy balance.
- A web page.
- Any AI, provider key or outbound call from the service.
- Any access to Paperless-ngx or to medical exams.

## Requirements and acceptance criteria

### Connector proof (FL-00)

- **FL-00 Proof before building.** The rest of the Sprint starts only after a
  disposable connector works from the owner's phone. It has one read-only
  tool that returns a fixed text, and no database, volume, secret of another
  service or owner data.
  - It uses the final route, `<food-log-domain>`, `<connector-client>` and
    `<food-log-role>`, so what is proven is what is later used. Its code stays
    outside the repository; the Caddy route is versioned.
  - **Passes when** the owner adds the connector once on the web, signs in
    through Keycloak and from then on gets the text using only the phone; the
    connection still works after the access token expires; and a call without
    a token, with an expired token, for another audience, or from an account
    without the role is refused.
  - The proof settles the exact `<assistant-callback-url>`, because the
    published guides differ. The client starts with the address in the
    provider's current authentication guide; if Keycloak refuses the
    redirect, the address it received is checked against the provider's
    domain and replaces it. A wildcard is never used, and only one address
    stays.
  - It also proves that the identifier and secret of `<connector-client>`,
    entered by hand in the assistant, are kept: the connector signs in again
    after being disconnected, without typing them again.
  - The result records whether Cloudflare let the connector through without
    an exception, and which one it needed if not.
  - **If it fails**, the work stops and the route and the client are removed.
    The REST API alone does not meet the objective, because the owner could
    not register from the phone; the owner decides whether another way in
    justifies the Sprint.
  - At the end the disposable container and its image are deleted.

### Foods (FL-01 and FL-02)

- **FL-01 Seed.** A versioned migration loads the seed of local
  foods and dishes: values per 100 g of energy, protein, carbohydrate, fat and
  fibre, typical portion, aliases and source. The seed changes only by a new
  migration, and it is merged only after this review (owner, 2026-12-21):
  - the owner's agent prepares the table, with the composition table and
    entry used for each food, and whether the weight is raw or cooked. A food
    without a source is marked `estimado`, never given one;
  - an automatic check compares the energy with the one calculated from
    protein, carbohydrate and fat, and looks for duplicates, missing values
    and impossible portions;
  - every row with a code of the national composition table (ICBF TCAC 2018),
    read from a scanned document, is compared with its page before the seed is
    loaded, and the owner compares every food the check marks. Rows with a
    code of USDA SR Legacy are copied from its published data file. This
    replaces comparing the 20 foods eaten most often (owner, 2026-12-21).

  `seed/0002_alimentos.csv` holds 172 foods: 75 from USDA SR Legacy, 23 from
  ICBF and 74 estimates. The check gives no error and no doubt. The owner
  approved it on 2026-12-21 and decided to load it without waiting for the
  comparison of the ICBF rows, which is pending; a correction is a new version.
  Loaded on the target host the same day: 172 rows in the database, all equal
  to the file. Labelled products are not in it; they are created as
  own foods (FL-02).
- **FL-02 Own foods.** **Given** a label or an estimate, **when** a food is
  created, **then** it is stored per 100 g with source `etiqueta`, `propio` or
  `estimado`, and can be corrected. A correction never changes past entries.

### Entries (FL-03 to FL-07)

- **FL-03 Register.** **Given** a list of 1 to 30 confirmed entries, **when**
  it is sent, **then** all are stored or none, and the answer holds their ids
  and the totals of the day. With `alimento_id` the server calculates the
  nutrients from the grams and ignores any sent; without it, it stores the
  values sent and marks the source `estimado`. A labelled product is first
  created as an own food (FL-02).
- **FL-04 Confirmed or estimated amount.** Each entry says whether its grams
  are confirmed (weighed or from a label) or estimated. Every total also
  shows how much of it comes from an estimated amount or source.
- **FL-05 Retries.** **Given** the same idempotency key and identity, **when**
  the same content arrives again, **then** the first answer is returned and
  nothing is created; with other content, the call is refused. Keys are
  kept 30 days, and the key is a required argument of `registrar_comida`.
- **FL-05a Time of the meal.** The time matters to follow the plan, so every
  entry says where its time comes from:
  - stated by the owner: stored as given;
  - not stated, for the active day: the server stores the time of
    registration and marks it `hora_registro`;
  - not stated, for an earlier day: the time stays empty, because the time of
    registration would be false.

  Queries show the mark. Within an active day, times after midnight sort
  after those of the evening.
- **FL-06 Correct and delete.** Grams, meal, date and time can be corrected,
  with recalculation. A deleted entry disappears from every query and total,
  can be restored for 30 days, and is then removed.
- **FL-07 Integrity only.** The server refuses, naming the field,
  only what would break the data: a missing or wrongly typed field, grams or
  weight not above 0, a negative nutrient, a date that does not exist, an
  unknown food or meal, and texts above 2,000 characters. It does not judge
  whether an amount is plausible: that is the assistant's work (see
  Assistant instructions). Valid meals: `pre-entreno`, `desayuno`,
  `media mañana`, `almuerzo`, `merienda`, `cena`, `otro`.

### Day (FL-08 and FL-09)

- **FL-08 Active day.** Every date is in `America/Bogota`. An entry without a
  date goes to the active day, which is:
  - by default, the calendar date of the current time minus four hours, so
    the day changes by itself at 04:00;
  - after "new day", the date that was opened, until the default reaches it.

  "New day" is accepted at any time and opens the date after the active day.
  Two cases change nothing, and the answer says so: the active day has no
  entries yet, or tomorrow is already open. Saying it in the morning, after
  the day changed by itself, or saying it twice therefore never skips a day.

  Closing a day separates its totals; its entries can still be corrected.
- **FL-09 Weight and note.** One row per day with the fasting weight and a
  free note. Sending only one of them keeps the other.

### Queries (FL-10 and FL-11)

- **FL-10 Queries.** A full day with its meals, times, grams, nutrients,
  sources, totals, weight and note; a range of up to 92 days with totals per
  day, days with entries and an average over those days only; entries by food
  name, without distinguishing accents or case, newest first and paginated;
  and CSV, with cells that start like a formula escaped.
- **FL-11 Goals.** The goals and the "measure only" mode are read from
  private configuration and are read-only through both doors.

### Doors (FL-12 to FL-14)

- **FL-12 REST API, read-only.** JSON under `/api/v1/`, with units in the field names:

  | Method and path | Purpose |
  |---|---|
  | `GET /alimentos?q=` | Search foods |
  | `GET /entradas?desde=&hasta=&q=&comida=` | Search entries; `page_size` up to 100 |
  | `GET /dias/{fecha}` | Read a day |
  | `GET /dia-activo` | Read the active day |
  | `GET /resumen?desde=&hasta=` | Totals and average of a range |
  | `GET /export.csv?desde=&hasta=` | Entries as CSV |
  | `GET /metas` | Goals |

  Errors: `400` with the field, `401`, `404`, and `405` for any method other
  than `GET`. The API accepts only `<rest-token>` and reaches MariaDB with a
  user that can only read.
- **FL-13 Connector.** A remote MCP server at `/mcp`, over the same rules as
  the API, with the tools `buscar_alimento`, `crear_alimento`,
  `corregir_alimento`, `registrar_comida`, `corregir_entrada`,
  `borrar_entrada`, `restaurar_entrada`, `nuevo_dia`, `registrar_dia`,
  `ver_dia`, `resumen`, `buscar_comidas` and `ver_metas`. Read tools are
  annotated as read-only and `borrar_entrada` as destructive.
- **FL-14 Connector sign-in.** The connector accepts only Keycloak access
  tokens:
  - without a valid token it answers `401` with a `WWW-Authenticate` header
    that points to its protected resource metadata, which is public and names
    the connector URL and the realm;
  - signature, issuer, expiry, audience and `<food-log-role>` are checked on
    every call; a token of another account, client or audience is refused
    and nothing is written;
  - `<connector-client>` is created by hand with the authorization code flow,
    PKCE `S256` and `<assistant-callback-url>` as its only redirect URI.
    Dynamic client registration stays closed;
  - `<rest-token>` is refused at `/mcp`, and Keycloak tokens at `/api/`.

### Trust and operation (FL-15 and FL-16)

- **FL-15 Audit.** Every write stores the time, the identity that made it,
  the entity, and its values before and after. Entries keep the
  owner's words in `texto_original`. The audit is not writable or readable
  through either door.
- **FL-16 Metrics.** Entries per day, share of estimated entries,
  corrections, deletions, requests by status class and refused sign-ins,
  through the platform's textfile pattern. No food, amount, weight or note
  reaches metrics or logs.

## Data model

Nutrients are stored already calculated in each entry, so a later change of a
food never rewrites the past.

| Table | Content |
|---|---|
| `alimento` | Name, aliases, values per 100 g, portion, source |
| `entrada` | Date, time and its origin, meal, optional food, name, grams, nutrients, source, confirmed amount, `texto_original`, author, deletion time |
| `dia` | Date, opening and closing times, weight, note |
| `idempotencia` | Key, identity, content hash, answer, creation time |
| `auditoria` | Time, identity, action, entity, before and after as JSON |
| `migracion` | Applied schema and seed versions |

## Architecture and security contracts

- One container, `homelab07-food-log`, in Python, with the platform baseline:
  image pinned by digest, packages pinned by hash, non-root user, read-only
  root file system, `cap_drop: ALL`, `no-new-privileges`, memory and PID
  limits, no published port. It keeps no state outside MariaDB.
- Its own database and least-privilege users, created by a script that
  follows `operation/paperless-db-create.sh`. The connector user cannot
  change the schema; migrations run as a separate command with their own
  user.
- Networks: `homelab07-internal` for MariaDB and the Keycloak signature keys,
  and `homelab07-proxy` for Caddy. The proxy network has a route outside the
  NAS, as for the other published applications; the service makes no
  outbound call.
- Public route: Cloudflare → Caddy → service, with the shared
  `cloudflare_proxied` snippet and a request body limit of 1 MB in the
  service.
- Cloudflare: FL-00 tests the route first without any exception. If the edge
  blocks the connector, an exception limited to this domain and to the
  addresses the assistant's provider publishes is documented in
  `docs/security/EDGE_POLICY.md`. A client header may only avoid the check of
  the client type for the REST API; it never skips the managed WAF or replaces
  a token, because a header can be copied.
- Secrets stay in private configuration, mode `600`.
- The medical agent stays view-only on Paperless-ngx: this service neither
  reads exams nor changes that contract.

## Assistant instructions

Delivered in the service README, without private values, and added by the
owner to the assistant's project and to its follow-up skill:

- show the list with grams, energy and protein, say what is estimated, and
  wait for a yes that covers only that list;
- before showing the list, check what looks wrong and ask instead of saving:
  a portion far from the typical one, more than 900 kcal or 100 g of a
  nutrient per 100 g, a weight far from the last one, a future date, or a
  likely confusion of grams, ounces and millilitres;
- on "new day", if the active day is already today and has meals, ask before
  opening tomorrow;
- search the foods first, and use `alimento_id` when the match is good;
- when the owner tells a meal that already passed ("I had lunch a while ago"),
  ask for the approximate time instead of leaving it out;
- send the owner's words and one idempotency key per list;
- turn relative dates into dates in `America/Bogota`;
- answer "what did I eat" from the server, never from the conversation;
- in "measure only" mode, show the goals as reference and do not judge.

## Validation

- FL-00 passed and recorded before the service is built.
- Unit tests with synthetic data: calculation, totals and estimated share,
  every FL-07 refusal, the origin of each time, retries, delete and restore,
  the FL-08 day changes,
  accents in search, CSV escaping, and audit of every write.
- Sign-in tests with synthetic keys: expired token, other issuer, other
  audience, missing role, `<rest-token>` at `/mcp` and the reverse.
- A migration applied twice changes nothing.
- Reads through the REST API with a synthetic token, and every write through it
  refused.
- `docker compose config`, image scan, security audit and platform status.
- On the target host:
  - both doors answer through the public route, and refuse without a token;
  - the connector is added on the web, signs in through Keycloak and works
    from the phone; another account is refused;
  - a list of 3 foods is registered, corrected, deleted and restored through
    the connector;
  - logs and metrics hold no food, amount, weight, note or token;
  - a restore of the backup into a disposable MariaDB returns every table
    with the same row counts.
- One real meal registered by the owner from the phone in less than 30
  seconds.

## Rollback

Remove the route, stop the service and disable `<connector-client>`. The
database stays until the owner decides to delete it; it is included in the
platform backup. No other service depends on it.

## Closure record

Record outcome, sanitized validation summary, deviations and residual work here.
Detailed private evidence remains in its approved private location.
Update the affected living specification under `/specs` before marking this
Sprint complete.

### Connector proof (FL-00), 2026-12-21

A disposable connector with one read-only tool and no data, on the final
route, `<connector-client>` and `<food-log-role>`:

| Check | Result |
|---|---|
| Phone | Added once on the web; the fixed text was returned in the phone's chat |
| Cloudflare | The provider reached the service with no exception. A generic library agent is refused with `403`, as on the other routes |
| `<assistant-callback-url>` | The address of the provider's authentication guide is the one used; the client refuses any other and requires PKCE |
| Client identifier and secret | Kept: after disconnecting, only the owner's password and OTP were asked |
| Renewal | The 5-minute access token was renewed without a new sign-in. The session is an offline one, valid for 30 days without use |
| Account without the role | Refused within minutes of removing the role, and accepted again after restoring it |
| Synthetic tokens | Expired, other issuer, audience, client, key, algorithm or token type, without expiry, and other host: all refused |

- The realm has a single user, which holds `<food-log-role>`; the refusal was
  tested by removing the role from it.
- `caddy.env` must hold the domain before the route reaches the host: without
  it the proxy configuration is invalid and no route would start again.
- The connection after a day without use is not verified yet. The disposable
  container stays until then.
