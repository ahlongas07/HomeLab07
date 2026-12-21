#!/usr/bin/env bash

# Food log administration (Sprint 025).
#
# Usage:
#   ./operation/food-log.sh db-init          create the database and its three users, migrate and grant
#   ./operation/food-log.sh migrate          apply pending schema and seed versions, then grant
#   ./operation/food-log.sh seed-check FILE  check a food table before it becomes a seed version
#   ./operation/food-log.sh token            create a read-only API token: shows it once, and its SHA-256
#
# Three users, so no door can do more than it needs: the administration user
# changes the schema and is used only here; the connector user writes rows and
# cannot read or change the audit beyond counting it; the API user only reads.

source "${BASH_SOURCE%/*}/lib.sh"

readonly SERVICE="food-log"
readonly FOOD_ENV="${PRIVATE_ROOT}/env/food-log.env"
readonly MARIADB_ENV="${PRIVATE_ROOT}/env/mariadb.env"
readonly DB_CONTAINER="${FOOD_LOG_DB_CONTAINER:-homelab07-mariadb}"

read_value() { awk -v key="$2" 'index($0, key "=") == 1 { print substr($0, length(key) + 2); exit }' "$1"; }
sql_string() { local value="$1"; value="${value//\\/\\\\}"; value="${value//\'/\'\'}"; printf "'%s'" "${value}"; }

load_database() {
    local name
    [[ -f "${FOOD_ENV}" && -f "${MARIADB_ENV}" ]] || { echo "Missing ${FOOD_ENV} or ${MARIADB_ENV}" >&2; exit 1; }
    root_password="$(read_value "${MARIADB_ENV}" MARIADB_ROOT_PASSWORD)"
    db_name="$(read_value "${FOOD_ENV}" FOOD_LOG_DB_NAME)"
    for name in ADMIN APP READ; do
        printf -v "user_${name}" '%s' "$(read_value "${FOOD_ENV}" "FOOD_LOG_DB_${name}_USER")"
        printf -v "password_${name}" '%s' "$(read_value "${FOOD_ENV}" "FOOD_LOG_DB_${name}_PASSWORD")"
    done
    for name in db_name user_ADMIN user_APP user_READ; do
        [[ "${!name}" =~ ^[A-Za-z0-9_]+$ ]] || { echo "Invalid SQL identifier: ${name}" >&2; exit 1; }
    done
    for name in root_password password_ADMIN password_APP password_READ; do
        [[ -n "${!name}" && "${!name}" != "<"* ]] || { echo "Missing value: ${name}" >&2; exit 1; }
    done
}

run_sql() { docker exec -i -e MYSQL_PWD="${root_password}" "${DB_CONTAINER}" mariadb -u root; }

create_database() {
    {
        echo "CREATE DATABASE IF NOT EXISTS \`${db_name}\` CHARACTER SET utf8mb4 COLLATE utf8mb4_uca1400_ai_ci;"
        local name user password
        for name in ADMIN APP READ; do
            user="user_${name}"; password="password_${name}"
            echo "CREATE USER IF NOT EXISTS '${!user}'@'%' IDENTIFIED BY $(sql_string "${!password}");"
            echo "ALTER USER '${!user}'@'%' IDENTIFIED BY $(sql_string "${!password}");"
        done
        echo "GRANT ALL PRIVILEGES ON \`${db_name}\`.* TO '${user_ADMIN}'@'%';"
    } | run_sql
}

grant() {
    local table
    {
        echo "REVOKE ALL PRIVILEGES, GRANT OPTION FROM '${user_APP}'@'%', '${user_READ}'@'%';"
        for table in alimento dia; do
            echo "GRANT SELECT, INSERT, UPDATE ON \`${db_name}\`.${table} TO '${user_APP}'@'%';"
        done
        for table in entrada idempotencia; do
            echo "GRANT SELECT, INSERT, UPDATE, DELETE ON \`${db_name}\`.${table} TO '${user_APP}'@'%';"
        done
        echo "GRANT INSERT, SELECT (momento, accion) ON \`${db_name}\`.auditoria TO '${user_APP}'@'%';"
        for table in alimento dia entrada; do
            echo "GRANT SELECT ON \`${db_name}\`.${table} TO '${user_READ}'@'%';"
        done
    } | run_sql
    echo "Rights applied to the connector and API users."
}

migrate() { compose "${SERVICE}" run --rm --no-deps -T food-log-manage migrate; }

case "${1:-}" in
    db-init)
        print_header "Food Log Database"
        load_database
        create_database
        migrate
        grant
        ;;
    migrate)
        print_header "Food Log Migrate"
        load_database
        migrate
        grant
        ;;
    seed-check)
        [[ $# -eq 2 && -f "$2" ]] || { echo "Usage: $0 seed-check <file.csv>" >&2; exit 2; }
        docker run --rm --network none --read-only --cap-drop ALL --user 65534:65534 -i \
            homelab07/food-log:sprint-025 sh -c 'python3 manage.py seed-check /dev/stdin' < "$2"
        ;;
    token)
        print_header "Food Log API Token"
        token="$(openssl rand -hex 32)"
        echo "Token (shown once; store it only in the assistant's environment):"
        echo "  ${token}"
        echo "FOOD_LOG_REST_TOKEN_SHA256=$(printf '%s' "${token}" | sha256sum | awk '{ print $1 }')"
        ;;
    *)
        echo "Usage: $0 db-init|migrate|seed-check <file.csv>|token" >&2
        exit 2
        ;;
esac
print_footer
