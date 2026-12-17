#!/usr/bin/env bash
# Read-only check of the AI reader's outbound access (Sprint 024, AR-15):
#   1. the provider's API host resolves only inside the versioned ranges;
#   2. when the egress network exists, a disposable container on it reaches
#      the API on 443 and cannot reach another Internet address, so the host
#      firewall policy hl07-ai-egress is active.
# Exits non-zero when a check fails or cannot run.
source "${BASH_SOURCE%/*}/lib.sh"

print_header "AI Provider Ranges Check"
print_project_root

readonly RANGES_FILE="${PROJECT_ROOT}/services/paperless-ai-reader/provider-ranges.env"
readonly ENV_FILE="${PRIVATE_ROOT}/env/paperless-ai-reader.env"
readonly NETWORK="homelab07-ai-egress"
readonly IMAGE="homelab07/paperless-ai-reader:sprint-024"
# Outside every provider range; answers on 443 when outbound traffic is open.
readonly OUTSIDE_ADDRESS="1.1.1.1"

ranges="$(awk -F= '$1 == "AI_PROVIDER_RANGES" { print $2 }' "${RANGES_FILE}")"
host="$(awk -F= '$1 == "AI_READER_API_HOST" { print $2 }' "${ENV_FILE}" 2>/dev/null || true)"
if [[ -z "${ranges}" || -z "${host}" || "${host}" == "<"* ]]; then
    echo "[FAIL] Ranges or AI_READER_API_HOST missing (${RANGES_FILE}, private environment)"
    exit 1
fi

addresses="$(getent ahosts "${host}" | awk '{ print $1 }' | sort -u)"
if [[ -z "${addresses}" ]]; then
    echo "[FAIL] The provider's API host does not resolve"
    exit 1
fi
outside="$(python3 - "${ranges}" ${addresses} <<'PY'
import ipaddress
import sys

networks = [ipaddress.ip_network(r) for r in sys.argv[1].split()]
for raw in sys.argv[2:]:
    address = ipaddress.ip_address(raw)
    if not any(address.version == n.version and address in n for n in networks):
        print(raw)
PY
)"
if [[ -n "${outside}" ]]; then
    echo "[FAIL] The API host resolves outside the versioned ranges: $(paste -sd ' ' - <<<"${outside}")"
    echo "Update services/paperless-ai-reader/provider-ranges.env and the hl07-ai-egress policy"
    echo "(docs/security/HOST_HARDENING.md) through a reviewed change."
    exit 1
fi
echo "[PASS] The API host resolves inside the $(wc -w <<<"${ranges}" | tr -d ' ') versioned ranges"

if ! docker network inspect "${NETWORK}" >/dev/null 2>&1; then
    echo "[INFO] ${NETWORK} does not exist yet; outbound probe skipped"
    exit 0
fi
api_address="$(grep -v ':' <<<"${addresses}" | head -1)"
probe="$(docker run --rm --network "${NETWORK}" --read-only --cap-drop ALL \
    --security-opt no-new-privileges:true --user 65534:65534 --entrypoint python3 "${IMAGE}" -c '
import socket, sys
for label, address in (("api", sys.argv[1]), ("outside", sys.argv[2])):
    try:
        socket.create_connection((address, 443), timeout=5).close()
        print(label, "open")
    except OSError:
        print(label, "blocked")
' "${api_address}" "${OUTSIDE_ADDRESS}" 2>/dev/null || true)"
if [[ "${probe}" == *"api open"* && "${probe}" == *"outside blocked"* ]]; then
    echo "[PASS] From ${NETWORK}: the API answers on 443 and another address is blocked"
    exit 0
fi
echo "[FAIL] Outbound probe from ${NETWORK}: ${probe:-no result}"
echo "Check the hl07-ai-egress policy (docs/security/HOST_HARDENING.md)."
exit 1
