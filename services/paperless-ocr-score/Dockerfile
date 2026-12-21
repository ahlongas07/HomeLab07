# HomeLab07 Paperless OCR reading score (Sprint 023).
# Base image, packages and the word list are pinned; update them deliberately,
# rescan the image and record the new word list checksum.

# --- General word list --------------------------------------------------------
# The Spanish and English hunspell dictionaries are expanded and folded at build
# time; only the resulting list reaches the runtime image. Their licences are
# recorded in the README.
FROM python:3.13-alpine3.25@sha256:87f4d9a392eadb3a39dc97fbed5a9cc78656c84b3d9b90661ec819ac16aa44c5 AS words

# hadolint ignore=DL3018
RUN apk add --no-cache hunspell=1.7.3-r0 hunspell-en-us=2020.12.07-r4 hunspell-es-ar=2.9-r0

COPY ocr_score.py /build/ocr_score.py

ARG WORDS_SHA256=745cb7b757867727624a7eb4c684bc96170d9b35da992693f92dd5fb6efe0890
RUN cd /usr/share/hunspell \
    && unmunch es_AR.dic es_AR.aff >/build/es.txt 2>/dev/null \
    && unmunch en_US.dic en_US.aff >/build/en.txt 2>/dev/null \
    && python3 /build/ocr_score.py build-words /build/es.txt /build/en.txt >/build/words.txt \
    && sha256sum /build/words.txt \
    && echo "${WORDS_SHA256}  /build/words.txt" | sha256sum -c -

# --- Runtime --------------------------------------------------------------------
FROM python:3.13-alpine3.25@sha256:87f4d9a392eadb3a39dc97fbed5a9cc78656c84b3d9b90661ec819ac16aa44c5

# Runtime hardening, the same in every HomeLab07 Python image (see
# docs/security/VULNERABILITY_MANAGEMENT.md): security fixes newer than the
# base image, no SQLite (no service uses it) and no apk after the last install.
# The package record stays, so scans still list every package.
# pdftotext, from poppler-utils, reads the text layer of born-digital PDFs.
# hadolint ignore=DL3018,SC2086
RUN deps="$(apk info -R .python-rundeps | tail -n +2 | grep -v '^so:libsqlite3' | grep .)" \
    && apk add --no-cache --virtual .python-rundeps $deps \
    && apk add --no-cache ca-certificates-bundle \
        busybox=1.38.0-r13 busybox-binsh=1.38.0-r13 ssl_client=1.38.0-r13 \
        poppler-utils=25.12.0-r1 \
    && apk del --no-cache sqlite-libs apk-tools \
    && cd /usr/local/lib/python3.13 \
    && rm -r sqlite3 lib-dynload/_sqlite3.* lib-dynload/_tkinter.* tkinter turtledemo turtle.py idlelib ensurepip

# The code uses only the standard library; pip and its vendored packages are
# never run, so they are removed from the runtime image.
RUN python3 -m pip uninstall --yes --root-user-action=ignore pip

COPY --from=words /build/words.txt /usr/share/ocr-score/words.txt
COPY --chmod=0755 ocr_score.py /usr/local/bin/ocr-score

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# The runtime UID/GID come from Compose so they can write the metrics and the
# private report folders.
USER 65534:65534

ENTRYPOINT ["/usr/local/bin/ocr-score"]
CMD ["watch"]
