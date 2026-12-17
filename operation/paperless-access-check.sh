#!/usr/bin/env bash

# Read-only isolation checks for a Paperless-ngx API token (Sprints 019, 020, 022, 023 and 024).
#
# Usage: ./operation/paperless-access-check.sh juanchoai|medical-reader|cotizaciones-lectores|ocr-score|ai-reader
#
# The ocr-score profile is the opposite of the others: the scoring account
# must see every document (compared with the database count, read without a
# token) and nothing else, and a write with its token must be refused.
#
# The ai-reader profile (Sprint 024, AR-09) proves that the AI reader sees only
# one owner's documents and the AI tags, and cannot write to a document of
# another owner. With the AI tags configured, medical-reader also proves that
# the medical agent views the AI read tag and no other AI tag, and reports how
# many documents carry notes it receives with the document (an accepted risk).
# The AI tag names are read from SYNC_AI_TAGS in the private medical sync
# environment; they are never printed.
#
# Custom field names are visible to every user with the model permission, so
# any name outside the private allowlist fails. The allowlist is
# HomeLab07.private/env/paperless-custom-fields.allow, one name per line.
#
# The token is read from stdin (hidden prompt on a terminal), never from an
# argument, and is sent only to Paperless-ngx inside its own container. Only
# counts are printed: no titles, names or token.

source "${BASH_SOURCE%/*}/lib.sh"

readonly CONTAINER="homelab07-paperless-ngx"
readonly profile="${1:-}"

case "${profile}" in
    juanchoai | medical-reader | cotizaciones-lectores | ocr-score | ai-reader) ;;
    *)
        echo "Usage: $0 juanchoai|medical-reader|cotizaciones-lectores|ocr-score|ai-reader" >&2
        exit 2
        ;;
esac

readonly ALLOWLIST="${PRIVATE_ROOT}/env/paperless-custom-fields.allow"
[[ -r "${ALLOWLIST}" ]] || {
    echo "Missing custom field allowlist: ${ALLOWLIST}" >&2
    exit 1
}

print_header "Paperless Access Check (${profile})"

if [[ -t 0 ]]; then
    read -r -s -p "Paperless API token for the ${profile} user: " token
    echo
else
    read -r token || true
fi
[[ -n "${token}" ]] || { echo "An API token is required on stdin."; exit 1; }

CHECK="$(cat <<'PY'
import json, sys, unicodedata, urllib.error, urllib.request

profile, token = sys.argv[1], sys.stdin.readline().strip()
database_total = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else None
foreign_document = int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4].isdigit() else None
try:
    # The environment file quotes the JSON value with single quotes.
    raw_ai_tags = sys.argv[5].strip().strip("'") if len(sys.argv) > 5 else ""
    ai_tags = json.loads(raw_ai_tags) if raw_ai_tags else {}
except json.JSONDecodeError:
    ai_tags = {}
nfc = lambda name: unicodedata.normalize("NFC", name).strip()
allowed = {nfc(line) for line in sys.argv[2].splitlines() if line.strip() and not line.startswith("#")}
BASE = "http://localhost:8000"
HEADERS = {"Authorization": f"Token {token}", "Accept": "application/json; version=10"}
results = []


def get(path, **query):
    query = "&".join(f"{key}={value}" for key, value in query.items())
    request = urllib.request.Request(f"{BASE}{path}?{query}", headers=HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, None


def write_status(method, path, body):
    request = urllib.request.Request(f"{BASE}{path}", data=json.dumps(body).encode(), method=method,
                                     headers={**HEADERS, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def items(path):
    """Every item of a list endpoint, or None when the request is refused."""
    found, page = [], 1
    while True:
        status, data = get(path, page=page, page_size=100)
        if status != 200:
            return None
        found += data.get("results", [])
        if not data.get("next"):
            return found
        page += 1


def count(path, **query):
    status, data = get(path, page_size=1, **query)
    return data.get("count") if status == 200 else f"HTTP {status}"


def check(check_id, text, ok, detail):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'} {check_id} {text}: {detail}")


if profile == "juanchoai":
    # Since Sprint 020 the quote sync archives documents as juanchoai, so the
    # visible documents must all be its own and none may carry the medico tag.
    status, settings = get("/api/ui_settings/")
    me = ((settings or {}).get("user") or {}).get("id") if status == 200 else None
    documents = items("/api/documents/")
    foreign = None if documents is None else sum(1 for d in documents if d.get("owner") != me)
    check("ISO-02", "documents visible only its own",
          me is not None and documents is not None and foreign == 0,
          "refused" if documents is None else f"{len(documents)} visible, {foreign} not its own")
    value = count("/api/documents/", tags__name__iexact="medico")
    check("ISO-02", "documents tagged 'medico'", value == 0, value)
    value = count("/api/documents/", query="examen")
    check("ISO-02", "documents matching 'examen'", value == 0, value)
    for path in ("/api/tags/", "/api/document_types/"):
        objects = items(path)
        # user_can_change is true only for the owner or an unowned object,
        # because juanchoai has no change permission on these models.
        foreign = None if objects is None else sum(
            1 for o in objects if o.get("owner") is None or not o.get("user_can_change"))
        check("ISO-03", f"{path} only its own", objects is not None and foreign == 0,
              "refused" if objects is None else f"{len(objects)} visible, {foreign} not its own")
    for path in ("/api/tasks/", "/api/correspondents/"):
        status, _ = get(path)
        check("ISO-04", f"{path} refused", status == 403, f"HTTP {status}")
elif profile == "cotizaciones-lectores":
    documents, tags, types = items("/api/documents/"), items("/api/tags/"), items("/api/document_types/")
    final = {t["id"] for t in tags or [] if t.get("name") == "cotizacion-final"}
    quote = {t["id"] for t in types or [] if nfc(t.get("name", "")) == "Cotización"}
    foreign = None if documents is None else sum(
        1 for d in documents if not final & set(d.get("tags") or []) or d.get("document_type") not in quote)
    check("MQ-16", "every visible document is a quotation", bool(documents) and foreign == 0,
          "refused" if documents is None else f"{len(documents)} visible, {foreign} not a quotation")
    value = count("/api/documents/", tags__name__iexact="medico")
    check("MQ-16", "documents tagged 'medico'", value == 0, value)
    for path, objects, names in (("/api/tags/", tags, {"juanchoai", "cotizacion-final"}),
                                 ("/api/document_types/", types, {"Cotización"})):
        seen = {nfc(o.get("name", "")) for o in objects or []}
        check("MQ-16", f"{path} only the quotation objects", objects is not None and seen == names,
              "refused" if objects is None else f"{len(objects)} visible, {len(seen - names)} unexpected, {len(names - seen)} missing")
    status, data = get("/api/correspondents/")
    check("MQ-16", "/api/correspondents/ none visible", status == 403 or (status == 200 and data.get("count") == 0), f"HTTP {status}")
elif profile == "ai-reader":
    documents = items("/api/documents/")
    owners = {d.get("owner") for d in documents or []}
    check("AR-08", "documents visible only of one owner",
          bool(documents) and len(owners) == 1 and None not in owners,
          "refused" if documents is None else f"{len(documents)} visible, {len(owners)} owners")
    tags = items("/api/tags/")
    names = {nfc(t.get("name", "")) for t in tags or []}
    expected = {nfc(n) for n in ai_tags.values()}
    check("AR-08", "tags visible are exactly the AI tags", bool(expected) and tags is not None and names == expected,
          "refused" if tags is None else f"{len(names)} visible, {len(names - expected)} unexpected, {len(expected - names)} missing")
    check("AR-08", "AI tags owned by the exam owner",
          tags is not None and len(owners) == 1 and all(t.get("owner") in owners for t in tags),
          "refused" if tags is None else f"{sum(t.get('owner') not in owners for t in tags)} of another owner")
    for path in ("/api/tasks/", "/api/users/", "/api/groups/", "/api/mail_accounts/", "/api/workflows/",
                 "/api/config/", "/api/correspondents/", "/api/document_types/", "/api/storage_paths/",
                 "/api/custom_fields/"):
        status, _ = get(path)
        check("AR-08", f"{path} refused", status == 403, f"HTTP {status}")
    if foreign_document is not None:
        # An empty change: if it were accepted, nothing would change.
        status = write_status("PATCH", f"/api/documents/{foreign_document}/", {})
        check("AR-09", "a write to another owner's document is refused", status in (403, 404), f"HTTP {status}")
    else:
        check("AR-09", "a write to another owner's document is refused", False, "no other owner's document to try")
elif profile == "ocr-score":
    documents = items("/api/documents/")
    check("OS-12", "every document visible",
          documents is not None and database_total is not None and len(documents) == database_total,
          "refused" if documents is None else f"{len(documents)} visible of {database_total}")
    for path in ("/api/tasks/", "/api/users/", "/api/groups/", "/api/mail_accounts/", "/api/workflows/",
                 "/api/config/", "/api/tags/", "/api/correspondents/", "/api/document_types/",
                 "/api/storage_paths/", "/api/custom_fields/"):
        status, _ = get(path)
        check("OS-11", f"{path} refused", status == 403, f"HTTP {status}")
    if documents:
        # The same title is sent back: if the write were accepted, nothing would change.
        first = documents[0]
        status = write_status("PATCH", f"/api/documents/{first['id']}/", {"title": first.get("title")})
        check("OS-10", "a document write is refused", status == 403, f"HTTP {status}")
    else:
        check("OS-10", "a document write is refused", False, "no document to try")
else:
    tags = items("/api/tags/")
    medical = [t for t in tags or [] if t.get("name") == "medico"]
    owner = medical[0].get("owner") if len(medical) == 1 else None
    check("ISO-06", "medico tag visible", owner is not None,
          "refused" if tags is None else f"{len(medical)} found")
    for path in ("/api/tags/", "/api/correspondents/"):
        objects = tags if path == "/api/tags/" else items(path)
        foreign = None if objects is None else sum(
            1 for o in objects if o.get("owner") not in (owner, None))
        check("ISO-06", f"{path} only the exam owner", owner is not None and foreign == 0,
              "refused" if objects is None else f"{len(objects)} visible, {foreign} of another owner")
    value = count("/api/documents/")
    check("ISO-06", "exams still visible", isinstance(value, int) and value > 0, value)
    if ai_tags:
        names = {nfc(t.get("name", "")) for t in tags or []}
        read = nfc(ai_tags.get("read", ""))
        others = {nfc(n) for key, n in ai_tags.items() if key != "read"}
        check("AR-09", "AI read tag visible", read in names, "visible" if read in names else "not visible")
        check("AR-09", "no other AI tag visible", not names & others, f"{len(names & others)} visible")
        documents = items("/api/documents/") or []
        status, _ = get(f"/api/documents/{documents[0]['id']}/notes/") if documents else (None, None)
        check("AR-09", "notes endpoint refused", status == 403, f"HTTP {status}")
        # Accepted risk (docs/security/MEDICAL_AGENT_ACCESS.md): notes arrive with the document.
        with_notes = sum(1 for d in documents if d.get("notes"))
        print(f"INFO AR-09 documents whose notes arrive with the document: {with_notes} of {len(documents)}")

# An object without owner is visible to every user with the model permission.
for path in ("/api/documents/", "/api/tags/", "/api/correspondents/", "/api/document_types/"):
    objects = items(path)
    if objects is not None:
        unowned = sum(1 for o in objects if o.get("owner") is None)
        check("MQ-19", f"{path} nothing without owner", unowned == 0, unowned)

# The scoring account and the AI reader see no custom field at all (checked above).
if profile not in ("ocr-score", "ai-reader"):
    fields = items("/api/custom_fields/")
    unknown = None if fields is None else sum(1 for f in fields if nfc(f.get("name", "")) not in allowed)
    check("MQ-21", "custom field names in the allowlist", fields is not None and unknown == 0,
          "refused" if fields is None else f"{len(fields)} visible, {unknown} not allowed")

print(f"{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
PY
)"
readonly CHECK

# Total documents in the database, read without a token: only a number is printed.
database_total=""
if [[ "${profile}" == "ocr-score" ]]; then
    database_total="$(docker exec "${CONTAINER}" sh -c 'cd /usr/src/paperless/src && python3 manage.py shell -c "from documents.models import Document; print(Document.objects.count())" 2>/dev/null' | tail -n 1)"
fi

# A document of another owner than the exams, for the ai-reader write check: only its number.
foreign_document=""
if [[ "${profile}" == "ai-reader" ]]; then
    foreign_document="$(docker exec "${CONTAINER}" sh -c 'cd /usr/src/paperless/src && python3 manage.py shell -c "
from documents.models import Document, Tag
owners = set(Tag.objects.filter(name=\"medico\").values_list(\"owner_id\", flat=True))
other = Document.objects.exclude(owner_id__in=owners).exclude(owner__isnull=True).order_by(\"id\").values_list(\"id\", flat=True).first()
print(other or \"\")" 2>/dev/null' | tail -n 1)"
fi

# AI tag names from the private medical sync environment (Sprint 024); never printed.
ai_tags="$(awk -F= '$1 == "SYNC_AI_TAGS" { print substr($0, index($0, "=") + 1); exit }' \
    "${PRIVATE_ROOT}/env/paperless-medical-sync.env" 2>/dev/null || true)"

status=0
printf '%s\n' "${token}" | docker exec -i "${CONTAINER}" python3 -c "${CHECK}" "${profile}" "$(<"${ALLOWLIST}")" \
    "${database_total}" "${foreign_document}" "${ai_tags}" || status=$?
unset token

if [[ "${status}" -ne 0 ]]; then
    echo
    echo "Access check failed."
    exit "${status}"
fi
print_footer
