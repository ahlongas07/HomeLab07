# HomeLab07 Paperless AI reader (Sprint 024).
# Base image and packages are pinned; update them deliberately and rescan.
FROM python:3.13-alpine3.25@sha256:87f4d9a392eadb3a39dc97fbed5a9cc78656c84b3d9b90661ec819ac16aa44c5

# Runtime hardening, the same in every HomeLab07 Python image (see
# docs/security/VULNERABILITY_MANAGEMENT.md): security fixes newer than the
# base image, no SQLite (no service uses it) and no apk after the last install.
# The package record stays, so scans still list every package.
# hadolint ignore=DL3018,SC2086
RUN deps="$(apk info -R .python-rundeps | tail -n +2 | grep -v '^so:libsqlite3' | grep .)" \
    && apk add --no-cache --virtual .python-rundeps $deps \
    && apk add --no-cache ca-certificates-bundle \
        busybox=1.38.0-r13 busybox-binsh=1.38.0-r13 ssl_client=1.38.0-r13 \
    && apk del --no-cache sqlite-libs apk-tools \
    && cd /usr/local/lib/python3.13 \
    && rm -r sqlite3 lib-dynload/_sqlite3.* lib-dynload/_tkinter.* tkinter turtledemo turtle.py idlelib ensurepip

# The provider's official SDK, every package pinned by hash; pip is removed
# afterwards and never runs at runtime.
COPY requirements.txt /tmp/requirements.txt
RUN python3 -m pip install --no-cache-dir --root-user-action=ignore --require-hashes --only-binary=:all: \
        -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt \
    && python3 -m pip uninstall --yes --root-user-action=ignore pip

COPY --chmod=0755 ai_reader.py /usr/local/bin/ai-reader

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# The runtime UID/GID come from Compose so they can write the private state
# and the metrics folders.
USER 65534:65534

ENTRYPOINT ["/usr/local/bin/ai-reader"]
CMD ["watch"]
