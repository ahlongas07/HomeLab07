#!/usr/bin/env python3
"""HomeLab07 Paperless AI reader (Sprint 024).

Reads a poorly read medical document with the accepted AI provider when the
owner asks for it with a Paperless tag, proposes the text as a note, and
replaces the document content only after the owner accepts that unchanged
note. Every number is checked by a person before it reaches the content.

Commands:
  watch          keep running: check the AI tags every AI_READER_POLL_SECONDS
  run            one check now (requests, acceptances, rejections)
  restore ID     put back the content a document had before its AI text was
                 accepted, from the private evidence (AR-07)
  check          validate the configuration without calling Paperless or the API

Document text is held in memory and in the tmpfs only, except the proposal note
in Paperless until the owner's decision and the private evidence of AR-07.
Logs and metrics hold document numbers, states, token counts and reasons,
never text, titles or the API key.
"""

import base64
import fcntl
import hashlib
import http.client
import json
import os
import re
import signal
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass

# --- Contract ------------------------------------------------------------------------

TAG_KEYS = ("request", "proposed", "accept", "reject", "rejected", "read", "failed")
# AI states shown on the dashboard (AR-10). Accepting is an owner action, not a state.
STATES = ("requested", "proposed", "rejected", "read", "failed")
# When a document carries several AI tags, the first state in this order wins.
STATE_ORDER = (("failed", "failed"), ("proposed", "proposed"), ("rejected", "rejected"),
               ("request", "requested"), ("read", "read"))
FAILURE_REASONS = ("api_error", "refusal", "cut", "empty", "too_large", "unsupported_format",
                   "no_proposal", "note_changed", "content_changed", "paperless_refused", "note_not_found")
THINKING_MODES = ("disabled", "between_tools")
PERIODS = ("day", "month")

PROPOSAL_HEADER = "Propuesta de IA — sin revisar"
ORIGIN_LINE = "Leído por IA ({model}, {proposed}), revisado por el dueño ({accepted})"
PROMPT = """Transcribe el documento adjunto. Reglas:
- Copia exactamente el texto visible, en su idioma original. No interpretes, no resumas, no corrijas ni completes valores.
- Separa cada página con una línea «--- Página N ---», donde N es el número de la página.
- En las tablas de resultados escribe un resultado por línea, en el mismo orden del documento: nombre, valor, unidad y rango de referencia, tal como aparecen.
- Si un carácter, número o palabra no se puede leer con certeza, escribe [ilegible] en su lugar. No adivines.
- Responde solo con la transcripción."""

PDF_TYPE = "application/pdf"
IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")

METRIC_PREFIX = "homelab07_paperless_ai_reader_"
METRICS_FILE = "paperless_ai_reader_documents.prom"
STATUS_FILE = "paperless_ai_reader.prom"
USAGE_DAYS_KEPT = 62


def log(message):
    print(message, flush=True)


def today(now=None):
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() if now is None else now))


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- Configuration ---------------------------------------------------------------------


class ConfigError(Exception):
    pass


def whole(name, default, minimum=1):
    raw = os.environ.get(name, "").strip() or str(default)
    if not raw.isdigit() or int(raw) < minimum:
        raise ConfigError(f"{name} must be a whole number, at least {minimum}")
    return int(raw)


def price(name):
    raw = os.environ.get(name, "").strip()
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a price in USD per million tokens") from None
    if value < 0:
        raise ConfigError(f"{name} must not be negative")
    return value


@dataclass
class Config:
    paperless_url: str
    token: str
    owner_id: int
    tags: dict
    model: str
    thinking: str
    daily_limit: int
    pending_limit: int
    poll_seconds: int
    max_file_bytes: int
    max_pages: int
    max_tokens: int
    price_input: float
    price_output: float
    api_key_file: str

    @property
    def tag_ids(self):
        return sorted(self.tags.values())


def load_config(require_secrets=True):
    raw_tags = os.environ.get("AI_READER_TAGS", "").strip()
    try:
        tags = json.loads(raw_tags) if raw_tags else None
    except json.JSONDecodeError:
        raise ConfigError("AI_READER_TAGS is not valid JSON") from None
    if (not isinstance(tags, dict) or set(tags) != set(TAG_KEYS)
            or not all(isinstance(v, int) or (isinstance(v, str) and v.isdigit()) for v in tags.values())):
        raise ConfigError(f"AI_READER_TAGS must map each of {', '.join(TAG_KEYS)} to a tag ID")
    tags = {key: int(value) for key, value in tags.items()}
    if len(set(tags.values())) != len(tags):
        raise ConfigError("AI_READER_TAGS must use a different tag for each key")
    owner = os.environ.get("AI_READER_OWNER_ID", "").strip()
    if not owner.isdigit():
        raise ConfigError("AI_READER_OWNER_ID must be the numeric ID of the exam owner")
    model = os.environ.get("AI_READER_MODEL", "").strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{2,63}", model):
        raise ConfigError("AI_READER_MODEL must be a model ID")
    thinking = os.environ.get("AI_READER_THINKING", "disabled").strip()
    if thinking not in THINKING_MODES:
        raise ConfigError(f"AI_READER_THINKING must be one of {', '.join(THINKING_MODES)}")
    token = os.environ.get("PAPERLESS_AI_READER_TOKEN", "")
    if require_secrets and not token:
        raise ConfigError("PAPERLESS_AI_READER_TOKEN is required")
    config = Config(
        paperless_url=os.environ.get("PAPERLESS_URL", "http://homelab07-paperless-ngx:8000").rstrip("/"),
        token=token,
        owner_id=int(owner),
        tags=tags,
        model=model,
        thinking=thinking,
        daily_limit=whole("AI_READER_DAILY_LIMIT", 5),
        pending_limit=whole("AI_READER_PENDING_LIMIT", 3),
        poll_seconds=whole("AI_READER_POLL_SECONDS", 300, minimum=60),
        max_file_bytes=whole("AI_READER_MAX_FILE_BYTES", 30 << 20),
        max_pages=whole("AI_READER_MAX_PAGES", 20),
        max_tokens=whole("AI_READER_MAX_TOKENS", 16000, minimum=1024),
        price_input=price("AI_READER_PRICE_INPUT_PER_MTOK"),
        price_output=price("AI_READER_PRICE_OUTPUT_PER_MTOK"),
        api_key_file=os.environ.get("AI_READER_API_KEY_FILE", "/secrets/api-key"),
    )
    if require_secrets:
        read_api_key(config)
    return config


def read_api_key(config):
    try:
        with open(config.api_key_file, encoding="utf-8") as handle:
            key = handle.read().strip()
    except OSError:
        raise ConfigError("the API key file cannot be read") from None
    if not key:
        raise ConfigError("the API key file is empty")
    return key


# --- Private state and evidence (AR-02, AR-07) -------------------------------------------


def state_root():
    return os.environ.get("AI_READER_STATE", "/state")


def metrics_root():
    return os.environ.get("AI_READER_METRICS", "/metrics")


def work_root():
    return os.environ.get("AI_READER_TMP", "/tmp")


def state_path():
    return os.path.join(state_root(), "state.json")


def empty_state():
    return {"pending": {}, "states": {}, "usage": {}}


def read_state():
    try:
        with open(state_path(), encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return empty_state()
    if not isinstance(data, dict):
        raise ConfigError("state.json is not a JSON object")
    for key, value in empty_state().items():
        data.setdefault(key, value)
    return data


def write_atomic(directory, name, text, mode=0o600):
    os.makedirs(directory, mode=0o700, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{name}.", dir=directory)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, os.path.join(directory, name))
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def write_state(state):
    write_atomic(state_root(), "state.json", json.dumps(state, indent=1, sort_keys=True) + "\n")


def evidence_dir(document_id):
    return os.path.join(state_root(), "evidence", str(document_id))


def keep_evidence(document_id, kind, text, now=None):
    """Kept as long as the document exists (AR-07); files 600 in folders 700."""
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(time.time() if now is None else now))
    name = f"{stamp}-{kind}.txt"
    write_atomic(evidence_dir(document_id), name, text)
    return name


def latest_evidence(document_id, kind):
    directory = evidence_dir(document_id)
    if not os.path.isdir(directory):
        return None
    names = sorted(n for n in os.listdir(directory) if n.endswith(f"-{kind}.txt"))
    return os.path.join(directory, names[-1]) if names else None


@contextmanager
def exclusive():
    """One writer of the state: the watcher or a manual command."""
    os.makedirs(state_root(), mode=0o700, exist_ok=True)
    with open(os.path.join(state_root(), ".lock"), "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


# --- Paperless API ------------------------------------------------------------------------

API_VERSION = "10"


class ApiError(Exception):
    """status is the HTTP status, or None when Paperless could not be reached."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


@contextmanager
def connection_errors():
    try:
        yield
    except (ConnectionError, TimeoutError, http.client.HTTPException) as error:
        raise ApiError(f"Paperless is unreachable: {type(error).__name__}") from None


class Paperless:
    def __init__(self, base, token, timeout=60):
        self.base, self.token, self.timeout = base.rstrip("/"), token, timeout

    def _open(self, method, path, body=None, accept="application/json"):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(f"{self.base}{path}", data=data, method=method, headers={
            "Authorization": f"Token {self.token}",
            "Accept": f"{accept}; version={API_VERSION}" if accept == "application/json" else accept,
            **({"Content-Type": "application/json"} if data is not None else {}),
        })
        try:
            return urllib.request.urlopen(request, timeout=self.timeout)
        except urllib.error.HTTPError as error:
            raise ApiError(f"{method} {path.split('?')[0]} returned HTTP {error.code}", error.code) from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ApiError(f"Paperless is unreachable: {type(error).__name__}") from None

    def request(self, method, path, body=None):
        with self._open(method, path, body) as response, connection_errors():
            raw = response.read()
        return json.loads(raw) if raw else None

    def get(self, path, **query):
        suffix = ("?" + urllib.parse.urlencode(query)) if query else ""
        return self.request("GET", path + suffix)

    def all_results(self, path, **query):
        page = 1
        while True:
            data = self.get(path, page=page, page_size=100, **query)
            yield from data.get("results", [])
            if not data.get("next"):
                return
            page += 1

    def download_original(self, document_id, limit):
        """The original file as bytes, refused above limit bytes (HTTP 413)."""
        with self._open("GET", f"/api/documents/{document_id}/download/?original=true",
                        accept="*/*") as response, connection_errors():
            chunks, size = [], 0
            while chunk := response.read(1 << 16):
                size += len(chunk)
                if size > limit:
                    raise ApiError("original file exceeds AI_READER_MAX_FILE_BYTES", 413)
                chunks.append(chunk)
        return b"".join(chunks)

    # Paperless operations of the AI reader -----------------------------------------------

    def content(self, document_id):
        return self.get(f"/api/documents/{document_id}/", fields="id,content").get("content") or ""

    def set_content(self, document_id, text):
        self.request("PATCH", f"/api/documents/{document_id}/", {"content": text})

    def notes(self, document_id):
        return self.request("GET", f"/api/documents/{document_id}/notes/") or []

    def add_note(self, document_id, text):
        return self.request("POST", f"/api/documents/{document_id}/notes/", {"note": text}) or []

    def delete_note(self, document_id, note_id):
        try:
            self.request("DELETE", f"/api/documents/{document_id}/notes/?id={int(note_id)}")
        except ApiError as error:
            if error.status != 404:
                raise

    def modify_tags(self, document_id, add=(), remove=()):
        """Add and remove only: tags the account cannot see are never touched (AR-08)."""
        self.request("POST", "/api/documents/bulk_edit/", {
            "documents": [document_id], "method": "modify_tags",
            "parameters": {"add_tags": sorted(set(add)), "remove_tags": sorted(set(remove) - set(add))},
        })


# --- AI provider (AR-02, AR-06) -----------------------------------------------------------


class ReadingFailed(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Answer:
    text: str
    input_tokens: int
    output_tokens: int


def answer_from(message):
    """Text of a model answer; anything but a complete text answer is a failure.

    Only text blocks are read: a thinking block is ignored, whatever its order.
    Returns (Answer or None, reason or None) so the tokens are counted either way.
    """
    usage = getattr(message, "usage", None)
    tokens = (getattr(usage, "input_tokens", 0) or 0, getattr(usage, "output_tokens", 0) or 0)
    stop = getattr(message, "stop_reason", None)
    if stop == "refusal":
        return Answer("", *tokens), "refusal"
    if stop != "end_turn":
        return Answer("", *tokens), "cut"
    text = "".join(block.text for block in getattr(message, "content", None) or []
                   if getattr(block, "type", None) == "text").strip()
    if not text:
        return Answer("", *tokens), "empty"
    return Answer(text, *tokens), None


def file_block(mime_type, data):
    encoded = base64.standard_b64encode(data).decode("ascii")
    if mime_type == PDF_TYPE:
        return {"type": "document", "source": {"type": "base64", "media_type": PDF_TYPE, "data": encoded}}
    return {"type": "image", "source": {"type": "base64", "media_type": mime_type, "data": encoded}}


class ProviderReader:
    """The provider's official SDK, with thinking off."""

    def __init__(self, config):
        import anthropic  # imported here so tests and check run without the SDK

        self.anthropic = anthropic
        self.config = config
        self.client = anthropic.Anthropic(api_key=read_api_key(config), max_retries=2, timeout=300)

    def read(self, mime_type, data):
        try:
            message = self.client.messages.create(
                model=self.config.model,
                max_tokens=self.config.max_tokens,
                thinking={"type": self.config.thinking},
                messages=[{"role": "user", "content": [file_block(mime_type, data),
                                                       {"type": "text", "text": PROMPT}]}],
            )
        except self.anthropic.APIError as error:
            # Status and class only: the error body may quote the request.
            log(f"Provider error: {type(error).__name__} {getattr(error, 'status_code', '')}".rstrip())
            return Answer("", 0, 0), "api_error"
        return answer_from(message)


# --- One check ----------------------------------------------------------------------------


def state_of(tag_ids, tags):
    """AI state of a document from its tag numbers (AR-10)."""
    present = set(tags or [])
    for key, state in STATE_ORDER:
        if tag_ids[key] in present:
            return state
    return "none"


class Run:
    def __init__(self, config, api, reader, state, now=None):
        self.config, self.api, self.reader, self.state = config, api, reader, state
        self.now = time.time() if now is None else now
        self.tags = config.tags
        # Paperless applies bulk tag changes in the background, so a list read
        # in the same check can still show the old tags of these documents.
        self.changed = set()

    # Bookkeeping -------------------------------------------------------------------

    def usage(self, day=None):
        return self.state["usage"].setdefault(day or today(self.now),
                                              {"readings": 0, "failures": 0, "input_tokens": 0, "output_tokens": 0})

    def count_tokens(self, answer):
        usage = self.usage()
        usage["input_tokens"] += answer.input_tokens
        usage["output_tokens"] += answer.output_tokens

    def mark(self, document_id, state):
        self.state["states"][str(document_id)] = {"state": state, "at": int(self.now)}
        self.changed.add(int(document_id))

    def save(self):
        write_state(self.state)

    # Outcomes ----------------------------------------------------------------------

    def fail(self, document_id, reason, remove=()):
        self.api.modify_tags(document_id, add=[self.tags["failed"]],
                             remove=[self.tags["request"], *remove])
        self.usage()["failures"] += 1
        self.mark(document_id, "failed")
        self.save()
        log(f"Document {document_id}: failed ({reason}).")

    def discard_note(self, document_id, entry, kind):
        """Keep the note in the evidence and delete it from Paperless."""
        note = next((n for n in self.api.notes(document_id) if n.get("id") == entry.get("note_id")), None)
        if note is not None:
            keep_evidence(document_id, kind, note.get("note") or "", self.now)
            self.api.delete_note(document_id, entry["note_id"])
        return note

    # Requests (AR-01, AR-02, AR-06) -------------------------------------------------

    def read(self, document):
        document_id = document["id"]
        key = str(document_id)
        if key in self.state["pending"]:
            # A proposal exists but the tag change was lost: finish it, never read again.
            self.api.modify_tags(document_id, add=[self.tags["proposed"]], remove=[self.tags["request"]])
            self.mark(document_id, "proposed")
            self.save()
            return
        mime_type = document.get("mime_type") or ""
        if mime_type != PDF_TYPE and mime_type not in IMAGE_TYPES:
            return self.fail(document_id, "unsupported_format")
        if (document.get("page_count") or 1) > self.config.max_pages:
            return self.fail(document_id, "too_large")
        try:
            data = self.api.download_original(document_id, self.config.max_file_bytes)
        except ApiError as error:
            if error.status == 413:
                return self.fail(document_id, "too_large")
            raise
        content_sha = sha256(self.api.content(document_id))

        answer, reason = self.reader.read(mime_type, data)
        del data
        self.usage()["readings"] += 1
        self.count_tokens(answer)
        # A reading is paid for: it is recorded before anything else can fail.
        self.save()
        if reason:
            return self.fail(document_id, reason)

        proposed_at = today(self.now)
        note_text = f"{PROPOSAL_HEADER} · {self.config.model} · {proposed_at}\n\n{answer.text}"
        before = {n.get("id") for n in self.api.notes(document_id)}
        self.api.add_note(document_id, note_text)
        # Paperless answers the creation with the notes as they were before it,
        # so the new note is found by reading the notes again.
        ours = [n["id"] for n in self.api.notes(document_id)
                if n.get("id") not in before and n.get("note") == note_text and isinstance(n.get("id"), int)]
        if len(ours) != 1:
            # Never read again by itself: the owner decides after a failure.
            return self.fail(document_id, "note_not_found")
        self.state["pending"][key] = {"note_id": ours[0], "note_sha": sha256(note_text),
                                      "content_sha": content_sha, "model": self.config.model,
                                      "proposed_at": proposed_at, "applied": False}
        self.save()
        keep_evidence(document_id, "proposal", note_text, self.now)
        self.api.modify_tags(document_id, add=[self.tags["proposed"]], remove=[self.tags["request"]])
        self.mark(document_id, "proposed")
        self.save()
        log(f"Document {document_id}: proposal ready for review ({answer.input_tokens} input, "
            f"{answer.output_tokens} output tokens).")

    # Decisions (AR-03, AR-04) --------------------------------------------------------

    def accept(self, document_id):
        key = str(document_id)
        entry = self.state["pending"].get(key)
        decision_tags = [self.tags["accept"], self.tags["proposed"]]
        if entry is None:
            return self.fail(document_id, "no_proposal", remove=decision_tags)
        if not entry.get("applied"):
            note = next((n for n in self.api.notes(document_id) if n.get("id") == entry["note_id"]), None)
            if note is None or sha256(note.get("note") or "") != entry["note_sha"]:
                if note is not None:
                    keep_evidence(document_id, "changed-proposal", note.get("note") or "", self.now)
                    self.api.delete_note(document_id, entry["note_id"])
                del self.state["pending"][key]
                return self.fail(document_id, "note_changed", remove=decision_tags)
            current = self.api.content(document_id)
            if sha256(current) != entry["content_sha"]:
                self.discard_note(document_id, entry, "proposal-not-applied")
                del self.state["pending"][key]
                return self.fail(document_id, "content_changed", remove=decision_tags)
            transcription = note["note"].split("\n\n", 1)[1]
            origin = ORIGIN_LINE.format(model=entry["model"], proposed=entry["proposed_at"],
                                        accepted=today(self.now))
            keep_evidence(document_id, "previous-content", current, self.now)
            keep_evidence(document_id, "accepted-proposal", note["note"], self.now)
            self.api.set_content(document_id, f"{origin}\n\n{transcription}")
            entry["applied"] = True
            self.save()
        self.api.delete_note(document_id, entry["note_id"])
        self.api.modify_tags(document_id, add=[self.tags["read"]],
                             remove=[*decision_tags, self.tags["rejected"], self.tags["failed"]])
        del self.state["pending"][key]
        self.mark(document_id, "read")
        self.save()
        log(f"Document {document_id}: accepted proposal applied to the content.")

    def reject(self, document_id):
        entry = self.state["pending"].pop(str(document_id), None)
        if entry and not entry.get("applied"):
            self.discard_note(document_id, entry, "rejected-proposal")
        self.api.modify_tags(document_id, add=[self.tags["rejected"]],
                             remove=[self.tags["reject"], self.tags["accept"], self.tags["proposed"]])
        self.mark(document_id, "rejected")
        self.save()
        log(f"Document {document_id}: proposal rejected; content unchanged.")

    def withdraw(self, document_id):
        """A pending proposal whose tag the owner removed: keep it in evidence and delete it."""
        entry = self.state["pending"].pop(str(document_id))
        try:
            if not entry.get("applied"):
                self.discard_note(document_id, entry, "withdrawn-proposal")
        except ApiError as error:
            if error.status != 404:
                raise
        self.save()
        log(f"Document {document_id}: proposal withdrawn.")

    # The check -----------------------------------------------------------------------

    def documents(self):
        tagged = ",".join(str(i) for i in self.config.tag_ids)
        return [d for d in self.api.all_results("/api/documents/", tags__id__in=tagged, ordering="id",
                                                fields="id,owner,tags,mime_type,page_count")
                if d.get("owner") == self.config.owner_id]

    def check(self):
        documents = self.documents()
        tags = self.tags
        by_id = {d["id"]: set(d.get("tags") or []) for d in documents}

        for document_id, present in by_id.items():
            if tags["reject"] in present:
                self.guard(self.reject, document_id)
            elif tags["accept"] in present:
                self.guard(self.accept, document_id)
        for key in list(self.state["pending"]):
            present = by_id.get(int(key), set())
            if not present & {tags["proposed"], tags["request"], tags["accept"], tags["reject"]}:
                self.guard(self.withdraw, int(key))

        documents = self.documents()
        waiting = [d for d in documents if tags["request"] in d["tags"]
                   and not set(d["tags"]) & {tags["rejected"], tags["failed"]}]
        for document in waiting:
            pending = max(sum(1 for d in documents if tags["proposed"] in d["tags"]), len(self.state["pending"]))
            if self.usage()["readings"] >= self.config.daily_limit or pending >= self.config.pending_limit:
                log(f"{len(waiting)} requests wait for the daily limit or a free review slot.")
                break
            self.guard(self.read, document)
            documents = self.documents()
            waiting = [d for d in waiting if d["id"] != document["id"]]

        observed = {d["id"]: state_of(tags, d.get("tags")) for d in self.documents()}
        states = self.state["states"]
        for document_id, state in observed.items():
            if document_id in self.changed:
                continue  # set by this check; the list may not show it yet
            known = states.get(str(document_id))
            if state == "none":
                states.pop(str(document_id), None)
            elif not known or known["state"] != state:
                self.mark(document_id, state)
        for key in [k for k in states if int(k) not in observed]:
            del states[key]
        cutoff = today(self.now - USAGE_DAYS_KEPT * 86400)
        self.state["usage"] = {day: value for day, value in self.state["usage"].items() if day >= cutoff}
        self.save()

    def guard(self, action, argument):
        """A refusal by Paperless fails one document; an unreachable Paperless ends the check."""
        document_id = argument["id"] if isinstance(argument, dict) else argument
        try:
            action(argument)
        except ApiError as error:
            if error.status is None or error.status >= 500:
                raise
            log(f"Document {document_id}: Paperless refused an operation ({error.status}).")
            try:
                self.fail(document_id, "paperless_refused",
                          remove=[self.tags["accept"], self.tags["reject"], self.tags["proposed"]])
            except ApiError as again:
                if again.status is None or again.status >= 500:
                    raise
                log(f"Document {document_id}: the failed tag could not be set ({again.status}).")


# --- Metrics (AR-13) ----------------------------------------------------------------------


class LabelError(ValueError):
    pass


ALLOWED_LABELS = {"document_id": None, "ai_state": STATES, "period": PERIODS}
METRIC_LINE = re.compile(r"^(?P<name>[a-z0-9_]+)(?:\{(?P<labels>[^}]*)\})? -?[0-9.e+]+$")
LABEL = re.compile(r'^(?P<key>[a-z_]+)="(?P<value>[^"]*)"$')


def validate_metrics(text):
    """Only document numbers, AI states and periods reach the metrics."""
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        match = METRIC_LINE.match(line)
        if not match or not match.group("name").startswith(METRIC_PREFIX):
            raise LabelError("unexpected metric line")
        for pair in filter(None, (match.group("labels") or "").split(",")):
            label = LABEL.match(pair)
            if not label or label.group("key") not in ALLOWED_LABELS:
                raise LabelError("label is not allowed")
            key, value = label.group("key"), label.group("value")
            if key == "document_id":
                if not value.isdigit() or not match.group("name").startswith(METRIC_PREFIX + "document_"):
                    raise LabelError("document_id is only allowed, numeric, on per-document metrics")
            elif value not in ALLOWED_LABELS[key]:
                raise LabelError(f"value of {key} is not allowed")


def render_metrics(state, config, now):
    lines = []

    def metric(name, help_text, samples):
        lines.append(f"# HELP {METRIC_PREFIX}{name} {help_text}")
        lines.append(f"# TYPE {METRIC_PREFIX}{name} gauge")
        for labels, value in samples:
            rendered = ",".join(f'{k}="{v}"' for k, v in labels)
            lines.append(f"{METRIC_PREFIX}{name}{{{rendered}}} {value}" if rendered
                         else f"{METRIC_PREFIX}{name} {value}")

    day, month = today(now), today(now)[:7]
    totals = {period: {"readings": 0, "failures": 0, "input_tokens": 0, "output_tokens": 0} for period in PERIODS}
    for date, usage in state["usage"].items():
        for period, match in (("day", date == day), ("month", date.startswith(month))):
            if match:
                for name in totals[period]:
                    totals[period][name] += usage.get(name, 0)
    for name, help_text in (("readings", "Documents sent to the AI provider."),
                            ("failures", "Readings and acceptances that failed."),
                            ("input_tokens", "Input tokens sent to the AI provider."),
                            ("output_tokens", "Output tokens returned by the AI provider.")):
        metric(name, f"{help_text} Per UTC day and month.",
               [((("period", p),), totals[p][name]) for p in PERIODS])
    metric("estimated_cost_usd", "Estimated cost in USD from the configured prices. Per UTC day and month.",
           [((("period", p),), f"{totals[p]['input_tokens'] * config.price_input / 1e6
                                     + totals[p]['output_tokens'] * config.price_output / 1e6:.6f}")
            for p in PERIODS])
    metric("daily_limit", "Most documents read per UTC day.", [((), config.daily_limit)])
    metric("pending_limit", "Most proposals waiting for review at a time.", [((), config.pending_limit)])
    metric("documents", "Documents per AI state.",
           [((("ai_state", s),), sum(1 for v in state["states"].values() if v["state"] == s)) for s in STATES])
    metric("document_state_since_timestamp_seconds",
           "Unix time of the last AI state change of a document, made or seen by the reader.",
           [((("document_id", k), ("ai_state", v["state"])), v["at"])
            for k, v in sorted(state["states"].items(), key=lambda item: int(item[0]))])
    text = "\n".join(lines) + "\n"
    validate_metrics(text)
    return text


def publish_status(success, started, now=None):
    """Batch status with the names and format of observability-metrics-lib.sh."""
    now = int(time.time() if now is None else now)
    prefix = METRIC_PREFIX + "last_"
    last_success = now if success else 0
    if not success:
        try:
            with open(os.path.join(metrics_root(), STATUS_FILE), encoding="utf-8") as handle:
                for line in handle:
                    name, _, value = line.strip().partition(" ")
                    if name == prefix + "success_timestamp_seconds" and value.isdigit():
                        last_success = int(value)
        except FileNotFoundError:
            pass
    lines = []
    for name, help_text, value in (
            ("run_timestamp_seconds", "Unix time of the latest completed attempt.", now),
            ("success_timestamp_seconds", "Unix time of the latest successful attempt.", last_success),
            ("status", "Status of the latest completed attempt, one for success.", int(success)),
            ("duration_seconds", "Duration of the latest completed attempt.", max(0, now - int(started)))):
        lines += [f"# HELP {prefix}{name} {help_text}", f"# TYPE {prefix}{name} gauge", f"{prefix}{name} {value}"]
    try:
        write_atomic(metrics_root(), STATUS_FILE, "\n".join(lines) + "\n", mode=0o644)
    except OSError as error:
        log(f"WARNING: batch status not published: {type(error).__name__}")


# --- Commands -----------------------------------------------------------------------------


def describe_failure(error):
    """(exit status, message) of a failed check; never content or a traceback."""
    if isinstance(error, ConfigError):
        return 3, f"Configuration error: {error}"
    if isinstance(error, ApiError):
        return 75, f"Paperless error: {error}"
    if isinstance(error, LabelError):
        return 4, f"Metric label check failed: {error}"
    return 1, f"Unexpected error: {type(error).__name__}"


def run_once(config, api=None, reader=None, now=None):
    api = api or Paperless(config.paperless_url, config.token)
    with exclusive():
        state = read_state()
        run = Run(config, api, reader or ProviderReader(config), state, now)
        run.check()
        write_atomic(metrics_root(), METRICS_FILE, render_metrics(state, config, run.now), mode=0o644)


def command_run(config=None):
    started = time.time()
    try:
        run_once(config or load_config())
    except Exception as error:
        status, message = describe_failure(error)
        log(message)
        publish_status(False, started)
        return status
    publish_status(True, started)
    return 0


def heartbeat():
    with open(os.path.join(work_root(), "heartbeat"), "w") as handle:
        handle.write(str(int(time.time())))


def command_watch():
    config = load_config()
    while True:
        heartbeat()
        command_run(config)
        deadline = time.monotonic() + config.poll_seconds
        while (left := deadline - time.monotonic()) > 0:
            heartbeat()
            time.sleep(min(left, 60))


def command_restore(arguments):
    if len(arguments) != 1 or not arguments[0].isdigit():
        raise ConfigError("usage: restore <document-id>")
    document_id = int(arguments[0])
    config = load_config()
    path = latest_evidence(document_id, "previous-content")
    if not path:
        raise ConfigError(f"no previous content in the evidence for document {document_id}")
    with open(path, encoding="utf-8") as handle:
        previous = handle.read()
    api = Paperless(config.paperless_url, config.token)
    with exclusive():
        state = read_state()
        keep_evidence(document_id, "content-before-restore", api.content(document_id))
        api.set_content(document_id, previous)
        api.modify_tags(document_id, remove=[config.tags["read"]])
        state["states"].pop(str(document_id), None)
        write_state(state)
    log(f"Document {document_id}: content restored from {os.path.basename(path)}; AI read tag removed.")
    return 0


def command_check():
    load_config(require_secrets=False)
    log("Configuration valid.")
    return 0


def main(argv):
    os.umask(0o077)
    # PID 1 ignores SIGTERM unless it is handled; files are replaced atomically.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    command = argv[1] if len(argv) > 1 else "run"
    try:
        if command == "restore":
            return command_restore(argv[2:])
        commands = {"watch": command_watch, "run": command_run, "check": command_check}
        if command not in commands:
            log(__doc__)
            return 2
        return commands[command]()
    except (ConfigError, ApiError, LabelError) as error:
        status, message = describe_failure(error)
        log(message)
        return status


if __name__ == "__main__":
    sys.exit(main(sys.argv))
