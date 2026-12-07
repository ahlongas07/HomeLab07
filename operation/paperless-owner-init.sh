#!/usr/bin/env bash

# Default owner for documents without an uploader (Sprint 022, MQ-15 and MQ-18).
#
# Usage: ./operation/paperless-owner-init.sh <paperless-username>
#
# Creates, or verifies, the workflow that gives documents from the consume
# folder and from mail rules to one user, and lists every object without owner.
# Documents uploaded through the API or the web keep their uploader.
#
# The temporary superuser token is read from stdin (hidden prompt on a
# terminal), never from an argument, and is sent only to Paperless-ngx inside
# its own container.

source "${BASH_SOURCE%/*}/lib.sh"

readonly CONTAINER="homelab07-paperless-ngx"
readonly username="${1:-}"

[[ -n "${username}" && "$#" -eq 1 ]] || {
    echo "Usage: $0 <paperless-username>" >&2
    exit 2
}

print_header "Paperless Default Owner"

if [[ -t 0 ]]; then
    read -r -s -p "Temporary Paperless administrator token: " token
    echo
else
    read -r token || true
fi
[[ -n "${token}" ]] || { echo "An API token is required on stdin."; exit 1; }

INIT="$(cat <<'PY'
import json, sys, urllib.error, urllib.request

username, token = sys.argv[1], sys.stdin.readline().strip()
BASE = "http://localhost:8000"
NAME = "Propietario por defecto"
CONSUMPTION, ASSIGNMENT = 1, 1
SOURCES = [1, 3]  # Consume folder and mail fetch.


def call(method, path, body=None):
    request = urllib.request.Request(
        BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Token {token}", "Accept": "application/json; version=10",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        sys.exit(f"ERROR {method} {path.split('?')[0]}: HTTP {error.code}")


def items(path):
    found, page = [], 1
    while True:
        data = call("GET", f"{path}?page={page}&page_size=100")
        found += data.get("results", [])
        if not data.get("next"):
            return found
        page += 1


owner = next((u["id"] for u in items("/api/users/") if u["username"] == username), None)
if owner is None:
    sys.exit("ERROR the user does not exist in Paperless; nothing was changed")

trigger = {"type": CONSUMPTION, "sources": SOURCES, "filter_filename": "*"}
action = {"type": ASSIGNMENT, "assign_owner": owner}
existing = [w for w in items("/api/workflows/") if w["name"] == NAME]
if existing:
    defaults = {"is_insensitive", "matching_algorithm", "schedule_recurring_interval_days", "schedule_date_field"}

    def values(item):
        return {k: sorted(map(int, v)) if k == "sources" else v for k, v in item.items()
                if k != "id" and k not in defaults and v not in (None, "", [], {}, False)}

    workflow = existing[0]
    if not (len(existing) == 1 and workflow["enabled"]
            and [values(t) for t in workflow["triggers"]] == [trigger]
            and [values(a) for a in workflow["actions"]] == [action]):
        sys.exit(f"ERROR workflow {NAME!r} differs from the contract; delete it in Paperless and run this again")
    print(f"verified workflow {NAME}")
else:
    call("POST", "/api/workflows/", {"name": NAME, "order": 20, "enabled": True,
                                     "triggers": [trigger], "actions": [action]})
    print(f"created workflow {NAME}")

unowned = 0
for path in ("/api/documents/", "/api/tags/", "/api/correspondents/", "/api/document_types/"):
    ids = [str(i["id"]) for i in items(path) if i.get("owner") is None]
    unowned += len(ids)
    print(f"without owner in {path}: {', '.join(ids) or 'none'}")
if unowned:
    sys.exit("ERROR assign an owner to the objects listed above: every user with the model permission sees them")
PY
)"
readonly INIT

status=0
printf '%s\n' "${token}" | docker exec -i "${CONTAINER}" python3 -c "${INIT}" "${username}" || status=$?
unset token

echo
echo "Revoke the temporary administrator token now."
[[ "${status}" -eq 0 ]] || exit "${status}"
print_footer
