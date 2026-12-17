#!/usr/bin/env bash

# Paperless AI reader (Sprint 024).
#
# Usage:
#   ./operation/paperless-ai-reader.sh [run]        check the AI tags now
#   ./operation/paperless-ai-reader.sh check        validate the private configuration
#   ./operation/paperless-ai-reader.sh restore ID   put back a document's content from before its AI text
#
# The running container checks by itself every few minutes; these are manual
# commands. They wait for a check in progress.

source "${BASH_SOURCE%/*}/lib.sh"

readonly SERVICE="paperless-ai-reader"
readonly command="${1:-run}"
[[ $# -gt 0 ]] && shift

run_job() {
    local tty_args=()
    [[ -t 0 && -t 1 ]] || tty_args=(-T)
    compose "${SERVICE}" run --rm --no-deps "${tty_args[@]}" "${SERVICE}" "$@"
}

case "${command}" in
    run | check)
        print_header "Paperless AI Reader (${command})"
        run_job "${command}"
        ;;
    restore)
        [[ $# -eq 1 && "$1" =~ ^[0-9]+$ ]] || { echo "Usage: $0 restore <document-id>" >&2; exit 2; }
        print_header "Paperless AI Reader (restore)"
        run_job restore "$1"
        ;;
    *)
        echo "Usage: $0 [run|check|restore <document-id>]" >&2
        exit 2
        ;;
esac
print_footer
