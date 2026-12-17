#!/usr/bin/env bash

source "${BASH_SOURCE%/*}/lib.sh"

print_header "Read-only Security Audit"
print_project_root

pass_count=0
warning_count=0
failure_count=0

pass() {
    echo "[PASS] $1"
    pass_count=$((pass_count + 1))
}

warn() {
    echo "[WARN] $1"
    warning_count=$((warning_count + 1))
}

fail() {
    echo "[FAIL] $1"
    failure_count=$((failure_count + 1))
}

section() {
    echo
    echo "$1"
    echo
}

is_private_ipv4() {
    local address="$1"
    local first second third fourth octet

    [[ "${address}" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || return 1
    IFS=. read -r first second third fourth <<<"${address}"
    for octet in "${first}" "${second}" "${third}" "${fourth}"; do
        ((10#${octet} >= 0 && 10#${octet} <= 255)) || return 1
    done

    ((10#${first} == 10)) ||
        ((10#${first} == 192 && 10#${second} == 168)) ||
        ((10#${first} == 172 && 10#${second} >= 16 && 10#${second} <= 31))
}

compose_files=("${PROJECT_ROOT}"/services/*/compose.yaml)

section "Repository policy"

if ((${#compose_files[@]} > 0)); then
    pass "Compose definitions discovered: ${#compose_files[@]}"
else
    fail "No service Compose definitions were discovered"
fi

port_files=()
host_network_files=()
mutable_image_count=0

for compose_file in "${compose_files[@]}"; do
    service_id="$(basename "$(dirname "${compose_file}")")"

    if grep -Eq '^[[:space:]]+ports:[[:space:]]*$' "${compose_file}"; then
        port_files+=("${service_id}")
    fi

    if grep -Eq '^[[:space:]]+network_mode:[[:space:]]+host[[:space:]]*$' "${compose_file}"; then
        host_network_files+=("${service_id}")
    fi

    while IFS= read -r image_reference; do
        image_reference="${image_reference#*image:}"
        image_reference="${image_reference#${image_reference%%[![:space:]]*}}"
        if [[ "${image_reference}" != *'@sha256:'* ]]; then
            mutable_image_count=$((mutable_image_count + 1))
        fi
    done < <(grep -E '^[[:space:]]+image:[[:space:]]+' "${compose_file}" || true)
done

unexpected_port_owners=0
for port_owner in "${port_files[@]}"; do
    case "${port_owner}" in
        caddy | observability) ;;
        *) unexpected_port_owners=$((unexpected_port_owners + 1)) ;;
    esac
done
if ((unexpected_port_owners == 0)) &&
    [[ " ${port_files[*]} " == *" caddy "* ]] &&
    [[ " ${port_files[*]} " == *" observability "* ]]; then
    pass "Only Caddy and LAN-only Grafana declare active host port mappings"
else
    fail "Unexpected Compose host-port owners: ${port_files[*]}"
fi

caddy_compose="${PROJECT_ROOT}/services/caddy/compose.yaml"
for mapping in '80:80' '443:443'; do
    if grep -Fq "\"${mapping}\"" "${caddy_compose}"; then
        pass "Caddy declares approved mapping ${mapping}"
    else
        fail "Caddy is missing approved mapping ${mapping}"
    fi
done

admin_lan_mapping='${CADDY_ADMIN_LAN_ADDRESS:?CADDY_ADMIN_LAN_ADDRESS is required}:9443:9443'
if grep -Fq "\"${admin_lan_mapping}\"" "${caddy_compose}"; then
    pass "Caddy binds the LAN administration site to the private LAN address"
else
    fail "Caddy is missing the LAN-bound administration mapping"
fi

if [[ "$(grep -Ec '^[[:space:]]+- "[^"]*:[0-9]+"' "${caddy_compose}")" == "3" ]]; then
    pass "Caddy declares no host port beyond 80, 443 and the LAN administration site"
else
    fail "Caddy declares host ports beyond 80, 443 and the LAN administration site"
fi

admin_lan_site="${PROJECT_ROOT}/services/caddy/sites/admin-lan.caddy"
if grep -Eq '^[[:space:]]+@outside_lan not remote_ip private_ranges[[:space:]]*$' "${admin_lan_site}" 2>/dev/null &&
    grep -Eq '^[[:space:]]+respond @outside_lan 403[[:space:]]*$' "${admin_lan_site}" &&
    grep -Eq '^[[:space:]]+tls internal[[:space:]]*$' "${admin_lan_site}" &&
    ! grep -q 'cloudflare_proxied' "${admin_lan_site}"; then
    pass "LAN administration site serves only private sources with the internal CA"
else
    fail "LAN administration site does not restrict sources to private ranges"
fi

keycloak_route="$(grep -A6 '^{\$CADDY_KEYCLOAK_DOMAIN}' "${PROJECT_ROOT}/services/caddy/sites/homelab07.caddy")"
if grep -Eq '^[[:space:]]+@admin path /admin /admin/\*[[:space:]]*$' <<<"${keycloak_route}" &&
    grep -Eq '^[[:space:]]+respond @admin 403[[:space:]]*$' <<<"${keycloak_route}"; then
    pass "Public identity route denies the administration console and Admin REST API"
else
    fail "Public identity route exposes the administration console"
fi

if grep -Eq '^[[:space:]]+admin[[:space:]]+localhost:2019[[:space:]]*$' "${PROJECT_ROOT}/services/caddy/Caddyfile"; then
    pass "Caddy administration API is limited to the container loopback"
else
    fail "Caddy administration API is not limited to the container loopback"
fi

if "${PROJECT_ROOT}/operation/cloudflare-ranges-check.sh" >/dev/null 2>&1; then
    pass "Versioned Cloudflare ranges match the published ranges"
else
    warn "Versioned Cloudflare ranges differ from the published ranges or could not be fetched; run operation/cloudflare-ranges-check.sh"
fi

# Sprint 024, AR-15: the AI reader reaches only the provider's API.
if "${PROJECT_ROOT}/operation/ai-provider-ranges-check.sh" >/dev/null 2>&1; then
    pass "AI reader egress limited to the provider's versioned ranges"
else
    fail "AI reader egress check failed; run operation/ai-provider-ranges-check.sh"
fi

observability_compose="${PROJECT_ROOT}/services/observability/compose.yaml"
if grep -Fq '"${GRAFANA_LAN_BIND_ADDRESS:?GRAFANA_LAN_BIND_ADDRESS is required}:${GRAFANA_LAN_PORT:-3000}:3000"' "${observability_compose}"; then
    pass "Grafana requires an explicit host bind address"
else
    fail "Grafana is not bound through the required private LAN setting"
fi

if grep -Eq '^[[:space:]]+ports:[[:space:]]*$' "${observability_compose}" &&
    [[ "$(grep -Ec '^[[:space:]]+- .*:3000' "${observability_compose}")" == "1" ]]; then
    pass "Grafana is the sole host-port owner in the observability stack"
else
    fail "Observability host-port ownership differs from policy"
fi

if grep -A2 '^[[:space:]]*homelab07-observability:' "${observability_compose}" |
    grep -Eq '^[[:space:]]+internal:[[:space:]]+true[[:space:]]*$'; then
    pass "The dedicated observability network is internal"
else
    fail "The dedicated observability network is not marked internal"
fi

if ((${#host_network_files[@]} == 1)) && [[ "${host_network_files[0]}" == "homebridge" ]]; then
    pass "EXC-HB-HOST: Homebridge is the sole host-networking service"
else
    fail "Unexpected host-networking service count: ${#host_network_files[@]}"
fi

if grep -RqsE '^[[:space:]]+privileged:[[:space:]]+true[[:space:]]*$' \
    "${PROJECT_ROOT}/services"; then
    fail "A privileged service definition was detected"
else
    pass "No privileged service definition was detected"
fi

if grep -RqsE 'docker\.sock' "${PROJECT_ROOT}/services"; then
    fail "A Docker socket reference was detected"
else
    pass "No Docker socket reference was detected"
fi

# Container baseline (Sprint 021, HH-R4). Every service drops all capabilities,
# sets no-new-privileges and declares memory and PID limits. The exceptions
# below are the only approved deviations; the service README records why.
#   EXC-CAP-CADDY      caddy/caddy adds NET_BIND_SERVICE (binds 80 and 443).
#   EXC-CAP-NC-CRON    nextcloud/nextcloud-cron adds SETGID and SETUID
#                      (busybox crond switches to www-data for each job).
#   EXC-RW-*           writable root file system: MariaDB and Paperless write
#                      unbounded temporary files to /tmp; Keycloak rebuilds its
#                      runtime on every start; the Nextcloud image and Homebridge
#                      write inside the image at start and on upgrades.
approved_cap_add() {
    case "$1" in
        caddy/caddy) echo "NET_BIND_SERVICE" ;;
        nextcloud/nextcloud-cron) echo "SETGID,SETUID" ;;
        *) echo "" ;;
    esac
}

approved_writable_root() {
    case "$1" in
        mariadb/mariadb | keycloak/keycloak | paperless-ngx/paperless-ngx | \
            nextcloud/nextcloud | nextcloud/nextcloud-cron | homebridge/homebridge) return 0 ;;
        *) return 1 ;;
    esac
}

# Older Compose releases cannot decode some fields without interpolation; they
# fall back to the service's private env file, as operation/compose.sh does.
# Only the baseline fields leave jq; no configuration value is printed.
compose_json() {
    local compose_file="$1"
    local service_id="$2"
    local env_file="${PRIVATE_ROOT}/env/${service_id}.env"

    docker compose -f "${compose_file}" config --no-interpolate --format json 2>/dev/null && return 0
    [[ -f "${env_file}" ]] || return 1
    docker compose --env-file "${env_file}" -f "${compose_file}" config --format json 2>/dev/null
}

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
    fail "Docker Compose is unavailable; the container baseline cannot be evaluated"
else
    baseline_services=0
    baseline_deviations=()
    for compose_file in "${compose_files[@]}"; do
        service_id="$(basename "$(dirname "${compose_file}")")"
        if ! service_rows="$(compose_json "${compose_file}" "${service_id}" |
            jq -r '.services | to_entries[] | [
                .key,
                ((.value.cap_drop // []) | join(",")),
                ((.value.cap_add // []) | sort | join(",")),
                (((.value.security_opt // []) | index("no-new-privileges:true")) != null | tostring),
                ((.value.mem_limit // "") | tostring),
                ((.value.pids_limit // "") | tostring),
                ((.value.read_only // false) | tostring)
            ] | join("|")')"; then
            baseline_deviations+=("${service_id}: Compose definition could not be read")
            continue
        fi
        while IFS='|' read -r name cap_drop cap_add no_new_privileges mem_limit pids_limit read_only; do
            [[ -n "${name}" ]] || continue
            baseline_services=$((baseline_services + 1))
            key="${service_id}/${name}"
            [[ "${cap_drop}" == "ALL" ]] || baseline_deviations+=("${key}: cap_drop is not ALL")
            [[ "${cap_add}" == "$(approved_cap_add "${key}")" ]] ||
                baseline_deviations+=("${key}: cap_add '${cap_add}' is not the approved set")
            [[ "${no_new_privileges}" == "true" ]] || baseline_deviations+=("${key}: no-new-privileges is missing")
            [[ -n "${mem_limit}" && "${mem_limit}" != "0" ]] || baseline_deviations+=("${key}: mem_limit is missing")
            [[ -n "${pids_limit}" && "${pids_limit}" != "0" ]] || baseline_deviations+=("${key}: pids_limit is missing")
            if [[ "${read_only}" != "true" ]] && ! approved_writable_root "${key}"; then
                baseline_deviations+=("${key}: read_only is missing")
            elif [[ "${read_only}" == "true" ]] && approved_writable_root "${key}"; then
                baseline_deviations+=("${key}: read_only is set but listed as an EXC-RW exception")
            fi
        done <<<"${service_rows}"
    done

    if ((${#baseline_deviations[@]} == 0)); then
        pass "Container baseline declared by all ${baseline_services} services; capability and writable-root exceptions match EXC-CAP-CADDY, EXC-CAP-NC-CRON and EXC-RW"
    else
        for deviation in "${baseline_deviations[@]}"; do
            fail "Container baseline deviation: ${deviation}"
        done
    fi
fi

if ((mutable_image_count == 0)); then
    pass "All image references declare immutable SHA-256 digests"
else
    warn "EXC-IMAGE-MUTABLE: ${mutable_image_count} version-pinned or unresolved image reference(s) do not declare an immutable SHA-256 digest"
fi

for service_id in mariadb valkey; do
    compose_file="${PROJECT_ROOT}/services/${service_id}/compose.yaml"
    if grep -Eq '^[[:space:]]+ports:[[:space:]]*$|^[[:space:]]+expose:[[:space:]]*$' "${compose_file}"; then
        fail "${service_id} declares an application or host port"
    else
        pass "${service_id} declares no application or host port"
    fi
done

for service_id in jellyfin landing-page nextcloud paperless-ngx; do
    compose_file="${PROJECT_ROOT}/services/${service_id}/compose.yaml"
    if grep -Eq '^[[:space:]]+ports:[[:space:]]*$' "${compose_file}"; then
        fail "${service_id} bypasses the reverse proxy with a host port"
    elif grep -q 'homelab07-proxy' "${compose_file}"; then
        pass "${service_id} reaches publication through the proxy network"
    else
        fail "${service_id} lacks the expected proxy-network membership"
    fi
done

if git -C "${PROJECT_ROOT}" ls-files | grep -Eq '(^|/)HomeLab07\.private/|(^|/)\.env$'; then
    fail "A private configuration path or environment file is tracked by Git"
else
    pass "No private configuration path or environment file is tracked by Git"
fi

section "Private configuration"

if [[ ! -d "${PRIVATE_ROOT}/env" || ! -d "${PRIVATE_ROOT}/secrets" ]]; then
    warn "Private env or secrets directory is unavailable; permission checks skipped"
else
    insecure_private_files=0
    while IFS= read -r -d '' private_file; do
        permissions="$(stat -c '%a' "${private_file}" 2>/dev/null || stat -f '%Lp' "${private_file}" 2>/dev/null || true)"
        if [[ "${permissions}" =~ ^[0-7]{3,4}$ ]] && ((10#${permissions} % 100 != 0)); then
            insecure_private_files=$((insecure_private_files + 1))
        fi
    done < <(find "${PRIVATE_ROOT}/env" "${PRIVATE_ROOT}/secrets" -type f -print0 2>/dev/null || true)

    if ((insecure_private_files == 0)); then
        pass "Private env and secret files are not accessible to group or other users"
    else
        fail "Private configuration files with broad permissions: ${insecure_private_files}"
    fi
fi

section "Runtime posture"

if ! command -v docker >/dev/null 2>&1; then
    warn "Docker CLI unavailable; runtime checks skipped"
elif ! docker info >/dev/null 2>&1; then
    warn "Docker daemon unavailable; runtime checks skipped"
else
    mapfile_supported=true
    if ! command -v mapfile >/dev/null 2>&1; then
        mapfile_supported=false
    fi

    container_names=()
    if [[ "${mapfile_supported}" == true ]]; then
        mapfile -t container_names < <(docker ps -a --filter 'name=homelab07-' --format '{{.Names}}')
    else
        while IFS= read -r container_name; do
            [[ -n "${container_name}" ]] && container_names+=("${container_name}")
        done < <(docker ps -a --filter 'name=homelab07-' --format '{{.Names}}')
    fi

    if ((${#container_names[@]} == 0)); then
        warn "No HomeLab07 runtime containers were detected"
    else
        pass "HomeLab07 runtime containers discovered: ${#container_names[@]}"

        runtime_failures=0
        unhealthy_count=0
        restarting_count=0
        runtime_host_network=0

        for container_name in "${container_names[@]}"; do
            privileged="$(docker inspect -f '{{.HostConfig.Privileged}}' "${container_name}")"
            network_mode="$(docker inspect -f '{{.HostConfig.NetworkMode}}' "${container_name}")"
            state="$(docker inspect -f '{{.State.Status}}' "${container_name}")"
            health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "${container_name}")"
            socket_mount="$(docker inspect -f '{{range .Mounts}}{{if eq .Source "/var/run/docker.sock"}}yes{{end}}{{end}}' "${container_name}")"

            [[ "${privileged}" == "true" ]] && runtime_failures=$((runtime_failures + 1))
            [[ "${socket_mount}" == "yes" ]] && runtime_failures=$((runtime_failures + 1))
            [[ "${network_mode}" == "host" ]] && runtime_host_network=$((runtime_host_network + 1))
            [[ "${health}" == "unhealthy" ]] && unhealthy_count=$((unhealthy_count + 1))
            [[ "${state}" == "restarting" ]] && restarting_count=$((restarting_count + 1))
        done

        if ((runtime_failures == 0)); then
            pass "Running definitions use no privileged mode or Docker socket mount"
        else
            fail "Runtime privileged/socket violations detected: ${runtime_failures}"
        fi

        if ((runtime_host_network == 1)); then
            pass "Runtime host-network exception count matches policy"
        else
            fail "Runtime host-network exception count is ${runtime_host_network}; expected 1"
        fi

        if ((unhealthy_count == 0 && restarting_count == 0)); then
            pass "No unhealthy or restarting container was detected"
        else
            fail "Unhealthy containers: ${unhealthy_count}; restarting containers: ${restarting_count}"
        fi
    fi

    caddy_container="homelab07-caddy"
    if [[ "$(docker inspect -f '{{.State.Running}}' "${caddy_container}" 2>/dev/null || true)" == "true" ]]; then
        runtime_bindings="$(docker inspect -f '{{json .HostConfig.PortBindings}}' "${caddy_container}")"
        admin_lan_host_ip="$(jq -r '."9443/tcp"[0].HostIp // empty' <<<"${runtime_bindings}")"
        if [[ "$(jq -r 'keys | sort | join(",")' <<<"${runtime_bindings}")" == "443/tcp,80/tcp,9443/tcp" ]] &&
            is_private_ipv4 "${admin_lan_host_ip}"; then
            pass "Runtime Caddy mappings are 80, 443 and 9443 bound to an RFC1918 host address"
        else
            fail "Runtime Caddy mappings differ from policy"
        fi

        if [[ "$(docker inspect -f '{{.Config.User}}' "${caddy_container}")" =~ ^[1-9][0-9]*: ]]; then
            pass "Runtime Caddy runs as a non-root user"
        else
            fail "Runtime Caddy runs as root"
        fi

        if docker exec "${caddy_container}" caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1; then
            pass "Running Caddy configuration validates"
        else
            fail "Running Caddy configuration does not validate"
        fi

        # Certificates live on the host data root, readable by the operator.
        caddy_env="${PRIVATE_ROOT}/env/caddy.env"
        caddy_data_root="$(awk -F= '$1 == "HOMELAB07_DATA_ROOT" { print substr($0, index($0, "=") + 1); exit }' \
            "${caddy_env}" 2>/dev/null || true)"
        certificate_count=0
        expiring_count=0
        # Internal CA certificates (LAN administration site) last hours by design
        # and are renewed automatically; only ACME certificates are checked.
        while IFS= read -r -d '' certificate; do
            certificate_count=$((certificate_count + 1))
            openssl x509 -checkend 1209600 -noout -in "${certificate}" >/dev/null 2>&1 ||
                expiring_count=$((expiring_count + 1))
        done < <(find "${caddy_data_root:-/nonexistent}/caddy/data/caddy/certificates" \
            -path '*/certificates/local' -prune -o \
            -type f -name '*.crt' -print0 2>/dev/null || true)
        # An expired origin pull certificate makes Cloudflare fail every route.
        origin_pull_certificate="${PRIVATE_ROOT}/certs/cloudflare-aop/client.pem"
        if [[ ! -f "${origin_pull_certificate}" ]]; then
            fail "Origin pull client certificate is missing"
        elif openssl x509 -checkend 5184000 -noout -in "${origin_pull_certificate}" >/dev/null 2>&1; then
            pass "Origin pull client certificate is valid beyond 60 days"
        else
            fail "Origin pull client certificate expires within 60 days; rotate it in Cloudflare and here"
        fi

        if grep -Eq '^[[:space:]]+mode[[:space:]]+require_and_verify[[:space:]]*$' \
            "${PROJECT_ROOT}/services/caddy/snippets/cloudflare-proxied.caddy"; then
            pass "Origin pull client certificates are required"
        else
            warn "Origin pull client certificates are verified but not yet required"
        fi

        if ((certificate_count == 0)); then
            warn "Caddy certificate expiry metadata could not be read"
        elif ((expiring_count == 0)); then
            pass "Caddy certificates are valid beyond 14 days: ${certificate_count}"
        else
            fail "Caddy certificates expiring within 14 days: ${expiring_count}"
        fi
    else
        fail "Caddy reverse proxy container is not running"
    fi

    grafana_container="homelab07-grafana"
    if docker inspect "${grafana_container}" >/dev/null 2>&1; then
        grafana_bindings="$(docker inspect -f '{{json .HostConfig.PortBindings}}' "${grafana_container}")"
        grafana_host_ip="$(jq -r '."3000/tcp"[0].HostIp // empty' <<<"${grafana_bindings}")"
        if is_private_ipv4 "${grafana_host_ip}"; then
            pass "Runtime Grafana administration is bound to an RFC1918 host address"
        else
            fail "Runtime Grafana administration lacks the required RFC1918 host binding"
        fi

        observability_port_failure=0
        for internal_container in homelab07-prometheus homelab07-loki homelab07-alloy; do
            if docker inspect "${internal_container}" >/dev/null 2>&1 &&
                [[ -n "$(docker port "${internal_container}" 2>/dev/null || true)" ]]; then
                observability_port_failure=$((observability_port_failure + 1))
            fi
        done
        if ((observability_port_failure == 0)); then
            pass "Prometheus, Loki and Alloy publish no runtime host ports"
        else
            fail "Internal observability services publish host ports"
        fi
    else
        warn "Grafana container is unavailable; LAN binding checks skipped"
    fi
fi

section "Host posture"

# Sprint 021 (HH-R1 to HH-R3). Only non-root sources are used; sshd -T and
# firewall-cmd stay in the root procedure of docs/security/HOST_HARDENING.md.
if ! command -v systemctl >/dev/null 2>&1; then
    warn "systemd is unavailable; host posture checks run only on the platform host"
else
    if systemctl is-active --quiet firewalld; then
        pass "Host firewall (firewalld) is active"
    else
        fail "Host firewall (firewalld) is not active"
    fi

    if systemctl is-active --quiet rpcbind.socket || systemctl is-active --quiet rpcbind.service; then
        fail "rpcbind is active"
    else
        pass "rpcbind is inactive"
    fi

    # A client that requests no authentication method receives the list the
    # server offers.
    if ! command -v ssh >/dev/null 2>&1; then
        warn "SSH client is unavailable; offered authentication methods not checked"
    else
        ssh_reply="$(ssh -F /dev/null -o BatchMode=yes -o PreferredAuthentications=none \
            -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
            -o ConnectTimeout=5 -o LogLevel=ERROR 127.0.0.1 true 2>&1 || true)"
        ssh_methods="$(sed -n 's/.*Permission denied (\(.*\))\..*/\1/p' <<<"${ssh_reply}" | tail -1)"
        if [[ "${ssh_methods}" == "publickey" ]]; then
            pass "SSH offers only publickey authentication"
        elif [[ -z "${ssh_methods}" ]]; then
            fail "SSH authentication methods could not be read"
        else
            fail "SSH offers authentication methods beyond publickey: ${ssh_methods}"
        fi
    fi

    # A disposable container on the proxy network must not reach host services
    # on the bridge gateway or the host LAN address. It uses an image already on
    # the host, a read-only root file system and --rm, so it writes nothing and
    # leaves no container behind.
    probe_image="$(docker inspect -f '{{.Config.Image}}' homelab07-caddy 2>/dev/null || true)"
    probe_gateway="$(docker network inspect -f '{{(index .IPAM.Config 0).Gateway}}' homelab07-proxy 2>/dev/null || true)"
    probe_lan_address="$(ip -4 route get 1.1.1.1 2>/dev/null |
        awk '{ for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1) }' || true)"
    if [[ -z "${probe_image}" || -z "${probe_gateway}" || -z "${probe_lan_address}" ]]; then
        fail "Container-to-host probe could not determine its image, bridge gateway or host LAN address"
    else
        # Ports: SSH, file sharing (139, 445), NAS management (8443) and its
        # internal application port (8001).
        probe_open="$(docker run --rm --network homelab07-proxy --read-only --cap-drop ALL \
            --security-opt no-new-privileges:true --entrypoint sh "${probe_image}" -c "
                for host in ${probe_gateway} ${probe_lan_address}; do
                    for port in 22 139 445 8443 8001; do
                        nc -z -w 2 \"\${host}\" \"\${port}\" 2>/dev/null && echo \"\${host}:\${port}\"
                    done
                done; true" 2>/dev/null)" || probe_open="probe-error"
        if [[ -z "${probe_open}" ]]; then
            pass "A container on the proxy network cannot reach host SSH, file sharing or management ports"
        elif [[ "${probe_open}" == "probe-error" ]]; then
            fail "Container-to-host probe could not run"
        else
            fail "A container on the proxy network reaches host services: $(tr '\n' ' ' <<<"${probe_open}")"
        fi
    fi
fi

section "External validation boundary"

warn "EXT-WAN: confirm externally that only approved gateway ports are reachable"
warn "EXT-GRAFANA: confirm the Grafana port is reachable only from approved LANs"
warn "EXT-ADMIN-LAN: confirm the LAN administration port 9443 is reachable only from approved LANs"
warn "EXT-EDGE: confirm proxied routes use edge controls and direct-origin requests are denied"
warn "EXT-DNS-ONLY: validate DNS-only services independently; edge controls do not apply"

echo
echo "Summary"
echo "  Pass     : ${pass_count}"
echo "  Warning  : ${warning_count}"
echo "  Failure  : ${failure_count}"
echo

if ((failure_count > 0)); then
    echo "Security audit failed. No state was changed."
    exit 1
fi

echo "Security audit completed without required-control failures."
echo "Warnings identify documented exceptions or checks requiring external evidence."
