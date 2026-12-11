#!/usr/bin/env bash

# Paperless OCR reading score (Sprint 023).
#
# Usage:
#   ./operation/paperless-ocr-score.sh [score]            score every document (the systemd timer runs this)
#   ./operation/paperless-ocr-score.sh check              validate the private configuration
#   ./operation/paperless-ocr-score.sh access-init        reconcile the scoring account (administrator token on stdin)
#   ./operation/paperless-ocr-score.sh baseline-reset ID...  set these documents' baselines again (owner only)
#
# The job never writes to Paperless. Only "score" publishes the batch status
# through observability-metrics-lib.sh; the job writes its own document counts.

source "${BASH_SOURCE%/*}/lib.sh"
source "${BASH_SOURCE%/*}/observability-metrics-lib.sh"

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
        started_epoch="$(date +%s)"
        status=0
        run_job score || status=$?
        if [[ "${status}" -eq 0 ]]; then
            observability_publish_batch_metrics paperless_ocr_score 1 "${started_epoch}"
        else
            observability_publish_batch_metrics paperless_ocr_score 0 "${started_epoch}"
            echo "Scoring failed with status ${status}; the last report and the baselines are unchanged."
            exit "${status}"
        fi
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
