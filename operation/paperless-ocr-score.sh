#!/usr/bin/env bash

# Paperless OCR reading score (Sprint 023).
#
# Usage:
#   ./operation/paperless-ocr-score.sh [score]            score every document now
#   ./operation/paperless-ocr-score.sh check              validate the private configuration
#   ./operation/paperless-ocr-score.sh access-init        reconcile the scoring account (administrator token on stdin)
#   ./operation/paperless-ocr-score.sh baseline-reset ID...  set these documents' baselines again (owner only)
#
# The running container scores by itself (hourly check, daily run); these are
# manual commands. They wait for a run in progress. The job never writes to
# Paperless and publishes its own batch status.

source "${BASH_SOURCE%/*}/lib.sh"

readonly SERVICE="paperless-ocr-score"
readonly command="${1:-score}"
[[ $# -gt 0 ]] && shift

run_job() {
    local tty_args=()
    [[ -t 0 && -t 1 ]] || tty_args=(-T)
    compose "${SERVICE}" run --rm --no-deps "${tty_args[@]}" "${SERVICE}" "$@"
}

case "${command}" in
    score)
        print_header "Paperless OCR Score"
        run_job score
        ;;
    check | access-init)
        print_header "Paperless OCR Score (${command})"
        run_job "${command}"
        ;;
    baseline-reset)
        [[ $# -gt 0 ]] || { echo "Usage: $0 baseline-reset <document-id>..." >&2; exit 2; }
        print_header "Paperless OCR Score (baseline-reset)"
        # Recorded in the baseline as who set it again.
        run_job baseline-reset "${SUDO_USER:-$(id -un)}" "$@"
        ;;
    *)
        echo "Usage: $0 [score|check|access-init|baseline-reset <document-id>...]" >&2
        exit 2
        ;;
esac
print_footer
