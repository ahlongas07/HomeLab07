# HomeLab07 Food Log (Sprint 025).
# Base image and packages are pinned; update them deliberately and rescan.
FROM python:3.13-alpine3.25@sha256:87f4d9a392eadb3a39dc97fbed5a9cc78656c84b3d9b90661ec819ac16aa44c5

COPY requirements.txt /tmp/requirements.txt
RUN python3 -m pip install --no-cache-dir --root-user-action=ignore --require-hashes --only-binary=:all: \
        -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt \
    && python3 -m pip uninstall --yes --root-user-action=ignore pip

WORKDIR /srv/food-log
COPY core.py server.py manage.py ./
COPY migrations ./migrations
COPY seed ./seed

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# The runtime UID/GID come from Compose so they can write the metrics folder.
USER 65534:65534

CMD ["python3", "server.py"]
