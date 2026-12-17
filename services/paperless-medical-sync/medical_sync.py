#!/usr/bin/env python3
"""HomeLab07 medical exam synchronization for Paperless-ngx (Sprint 015).

Commands:
  sync                 upload new exams from the read-only source folder
  preview              print the date, category and title of every source file;
                       no Paperless access, nothing uploaded
  model-init           create the Paperless data model (requires an administrator token)
  reader-cleanup       remove read-only users from tags and correspondents outside
                       their scope (one-off, Sprint 019; requires an administrator token)
  retag-preview        list the tags and correspondents that retag would add to the
                       archived exams; nothing is written (requires an administrator token)
  retag                add them; never removes or replaces (Sprint 022; requires an
                       administrator token)
  next-delay           print seconds until the next scheduled run
  wait-ready           wait until Paperless answers HTTP (used once at start-up)
  wait-change SECONDS  wait up to SECONDS for a stable change in the source folder

Only the Python standard library is used.
"""

import datetime as dt
import fcntl
import getpass
import hashlib
import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.parse
import uuid

# -----------------------------------------------------------------------------
# Contract constants (Sprint 015)
# -----------------------------------------------------------------------------

API_VERSION = 10
DOCUMENT_TYPE = "Examen médico"
TYPE_SUMMARY = "Resumen"
TAG_MEDICAL = "medico"
TAG_REVIEW_DATE = "revisar-fecha"
TAG_REVIEW_TITLE = "revisar-titulo"
FIELD_PATH = "Ruta origen"
FIELD_HASH = "Hash origen"
SYNC_USERNAME = "sync-medico"
WORKFLOW_NAME = "Exámenes médicos"
SYNC_PERMISSIONS = [
    "view_document",
    "add_document",
    "view_tag",
    # Paperless applies match rules with the rights of the uploading user.
    "view_correspondent",
    "view_documenttype",
    "view_customfield",
    "view_paperlesstask",
]

# Read-only users (SYNC_READER_USERNAMES) can view exams and their metadata
# but never add, change or delete anything.
READER_PERMISSIONS = [
    "view_document",
    "view_tag",
    "view_correspondent",
    "view_documenttype",
    "view_customfield",
]

# The AI reader account (Sprint 024) views and changes the exam owner's
# exams, adds and deletes its own notes and assigns the AI tags. It never
# gets a group, staff or superuser rights.
AI_READER_PERMISSIONS = [
    "view_document",
    "change_document",
    "view_note",
    "add_note",
    "delete_note",
    "view_tag",
]
# SYNC_AI_TAGS keys: the tags the owner and the AI reader use as controls.
AI_TAG_KEYS = ("request", "proposed", "accept", "reject", "rejected", "read", "failed")

# Paperless enums used by the workflow definition.
MATCH_NONE = 0
MATCH_ALGORITHMS = {"any": 1, "all": 2, "literal": 3, "regex": 4}
TRIGGER_DOCUMENT_ADDED = 2
SOURCE_API_UPLOAD = 2
ACTION_ASSIGNMENT = 1

SOURCE_DIR = "/source"
METRICS_DIR = "/metrics"
WORK_DIR = "/run/sync"
LOCK_FILE = os.path.join(WORK_DIR, "sync.lock")
SNAPSHOT_FILE = os.path.join(WORK_DIR, "snapshot")
METRICS_FILE = "paperless-medical-sync.prom"
METRICS_PREFIX = "homelab07_paperless_medical_sync"

SUPPORTED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
CHUNK_SIZE = 1024 * 1024

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_LOCKED = 3
EXIT_UNREACHABLE = 75

MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}

# Date review (Sprint 022, MQ-05): a created date is accepted when its month
# and year match a sample or service date labelled in the report. Dates
# labelled as print, validation, reception or birth dates are ignored.
DATE_IN_TEXT = re.compile(
    r"(?<!\d)(?:(\d{1,2})[/.\-](\d{1,2})[/.\-](20\d{2})|(20\d{2})[/.\-](\d{1,2})[/.\-](\d{1,2})"
    r"|(\d{1,2})[ /\-]*(?:de )?([a-z]{3})[a-z]*\.?[ /\-]*(?:del? )?(20\d{2}))(?!\d)",
    re.IGNORECASE,
)
SAMPLE_LABEL = re.compile(r"toma|muestra|servicio|examen|estudio|ingreso|procedimiento|realiza|atenci", re.IGNORECASE)
OTHER_LABEL = re.compile(r"nac|impres|valida|recep|report|entrega|result|anterior|previ", re.IGNORECASE)

RESULTS = (
    "uploaded", "skipped", "modified", "duplicate",
    "encrypted_no_password", "unsupported", "failed", "deferred",
)


class Unreachable(Exception):
    """Paperless could not be reached; the run should be retried soon."""


class ApiError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def log(message):
    print(f"{dt.datetime.now().isoformat(timespec='seconds')} {message}", flush=True)


# -----------------------------------------------------------------------------
# Text helpers
# -----------------------------------------------------------------------------

def nfc(value):
    return unicodedata.normalize("NFC", value)


def fold(value):
    """Case- and accent-insensitive form used for folder matching."""
    decomposed = unicodedata.normalize("NFD", value.casefold())
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn").strip()


def int_env(name, default):
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        raise SystemExit(f"{name} must be an integer") from None


def json_env(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError as error:
        raise SystemExit(f"{name} is not valid JSON: {error.msg}") from None


# -----------------------------------------------------------------------------
# Paperless API client
# -----------------------------------------------------------------------------

class Paperless:
    def __init__(self, base_url, token):
        parsed = urllib.parse.urlsplit(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise SystemExit("PAPERLESS_INTERNAL_URL must be an http(s) URL")
        self.scheme = parsed.scheme
        self.host = parsed.hostname
        self.port = parsed.port
        self.base_path = parsed.path.rstrip("/")
        self.headers = {"Accept": f"application/json; version={API_VERSION}"}
        if token:
            self.headers["Authorization"] = f"Token {token}"
        # Replaced by Namer.mask so error excerpts never expose personal data.
        self.redact = lambda text: text

    def _connection(self, timeout=60):
        cls = http.client.HTTPSConnection if self.scheme == "https" else http.client.HTTPConnection
        return cls(self.host, self.port, timeout=timeout)

    def request(self, method, path, query=None, body=None, headers=None, timeout=60):
        url = self.base_path + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        all_headers = dict(self.headers)
        all_headers.update(headers or {})
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            all_headers["Content-Type"] = "application/json"
        connection = self._connection(timeout)
        try:
            connection.request(method, url, body=body, headers=all_headers)
            response = connection.getresponse()
            payload = response.read()
        except (OSError, http.client.HTTPException) as error:
            # Only connection-level errors abort the run and trigger the retry.
            raise Unreachable(f"{method} {path}: {error.__class__.__name__}") from None
        finally:
            connection.close()
        if response.status >= 400:
            excerpt = self.redact(payload[:300].decode("utf-8", "replace"))
            raise ApiError(f"{method} {path}: HTTP {response.status}: {excerpt}", response.status)
        self.last_api_version = response.getheader("X-Api-Version")
        if not payload:
            return None
        return json.loads(payload)

    def get(self, path, **query):
        return self.request("GET", path, query=query or None)

    def post(self, path, body):
        return self.request("POST", path, body=body)

    def results(self, path, **query):
        query.setdefault("page_size", 100)
        data = self.get(path, **query)
        items = data.get("results", []) if isinstance(data, dict) else (data or [])
        return items

    def all_results(self, path, **query):
        """Yield every item of a paginated list endpoint."""
        page = 1
        while True:
            data = self.get(path, page=page, page_size=100, **query)
            if not isinstance(data, dict):
                yield from data or []
                return
            yield from data.get("results", [])
            if not data.get("next"):
                return
            page += 1

    def find_by_name(self, path, name, field="name", accept=lambda item: True):
        wanted = nfc(name).casefold()

        def match(items):
            for item in items:
                if nfc(str(item.get(field, ""))).casefold() == wanted and accept(item):
                    return item
            return None

        if item := match(self.results(path, **{f"{field}__iexact": name})):
            return item
        # The server compares raw strings, so a name stored in another Unicode
        # form (for example NFD from a macOS client) is only found locally.
        return match(self.all_results(path))

    def check_version(self):
        try:
            self.get("/api/document_types/", page_size=1)
        except ApiError as error:
            # Paperless still starting: retry the whole run later.
            if error.status and error.status >= 500:
                raise Unreachable(str(error)) from None
            raise
        reported = self.last_api_version
        if not reported or not reported.isdigit() or int(reported) < API_VERSION:
            raise SystemExit(
                f"Paperless reports API version {reported!r}; version {API_VERSION} is required"
            )

    def upload(self, file_path, fields):
        """Stream a multipart upload from disk without buffering the file."""
        boundary = f"homelab07-{uuid.uuid4().hex}"
        parts = []
        for name, value in fields:
            if name == "document":
                continue
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n"
                f"{value}\r\n".encode()
            )
        filename = dict(fields)["document"]
        file_header = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"document\"; "
            f"filename=\"{filename}\"\r\nContent-Type: application/octet-stream\r\n\r\n"
        ).encode()
        closing = f"\r\n--{boundary}--\r\n".encode()
        length = sum(len(p) for p in parts) + len(file_header) + os.path.getsize(file_path) + len(closing)

        def body():
            yield from parts
            yield file_header
            with open(file_path, "rb") as handle:
                while chunk := handle.read(CHUNK_SIZE):
                    yield chunk
            yield closing

        return self.request(
            "POST", "/api/documents/post_document/", body=body(), timeout=300,
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Content-Length": str(length),
            },
        )


# -----------------------------------------------------------------------------
# Naming rules
# -----------------------------------------------------------------------------

DATE_DMY = re.compile(r"(?<!\d)(\d{2})-(\d{2})-(\d{4})(?!\d)")
DATE_YMD_COMPACT = re.compile(r"(?<!\d)(\d{8})(?!\d)")
FOLDER_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
YEAR = re.compile(r"^\d{4}$")
UUID_LIKE = re.compile(r"^[0-9a-f]{8}[- ]?[0-9a-f]{4}[- ]?[0-9a-f]{4}[- ]?[0-9a-f]{4}[- ]?[0-9a-f]{12}$", re.I)


def valid_date(year, month, day, lower=dt.date(1900, 1, 1)):
    try:
        value = dt.date(int(year), int(month), int(day))
    except ValueError:
        return None
    return value if lower <= value <= dt.date.today() else None


def derive_date(stem, folders):
    """Return the document date following the Sprint 015 precedence, or None."""
    for match in DATE_DMY.finditer(stem):
        day, month, year = match.groups()
        if value := valid_date(year, month, day):
            return value
    # Rule 2 only accepts a delimited YYYYMMDD from 2000 onwards, so digits
    # inside longer identifiers or document numbers never become dates.
    for match in DATE_YMD_COMPACT.finditer(stem):
        digits = match.group(1)
        if value := valid_date(digits[:4], digits[4:6], digits[6:], lower=dt.date(2000, 1, 1)):
            return value
    for folder in reversed(folders):
        if match := FOLDER_ISO.match(folder):
            if value := valid_date(*match.groups()):
                return value
    for index in range(len(folders) - 1, 0, -1):
        month = MONTHS.get(fold(folders[index]))
        if month and YEAR.match(folders[index - 1]):
            if value := valid_date(folders[index - 1], month, 1):
                return value
    return None


class Namer:
    def __init__(self, category_map, personal_patterns):
        self.categories = {fold(key): nfc(value) for key, value in category_map.items()}
        self.patterns = [re.compile(pattern, re.IGNORECASE) for pattern in personal_patterns]

    def mask(self, text):
        for pattern in self.patterns:
            text = pattern.sub("***", text)
        return text

    def category(self, folders):
        for folder in reversed(folders):
            if value := self.categories.get(fold(folder)):
                return value
        return None

    def title(self, stem, category, date):
        """Return (title, needs_review)."""
        text = DATE_YMD_COMPACT.sub(" ", DATE_DMY.sub(" ", stem))
        bare = re.sub(r"[\s_\-.]+", "", text)
        generic = not bare or bare.isdigit() or UUID_LIKE.match(text.strip(" _-."))
        if not generic:
            text = re.sub(r"[_\-]+", " ", text)
            for pattern in self.patterns:
                text = pattern.sub(" ", text)
            text = re.sub(r"\s+", " ", text).strip(" .,;:()[]")
            generic = len(re.sub(r"[^\w]", "", text)) < 3 or text.replace(" ", "").isdigit()
        if not generic:
            return text, False
        parts = [DOCUMENT_TYPE, category, date.isoformat() if date else None]
        return " ".join(p for p in parts if p), True

    def describe(self, relative):
        """Return (date, category, title, needs_title_review) for a source path."""
        stem = os.path.splitext(os.path.basename(relative))[0]
        folders = relative.split("/")[:-1]
        date = derive_date(stem, folders)
        category = self.category(folders)
        return (date, category, *self.title(stem, category, date))


# -----------------------------------------------------------------------------
# PDF handling
# -----------------------------------------------------------------------------

QPDF_ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin"}


def qpdf(arguments, password=None):
    return subprocess.run(
        ["qpdf", *arguments],
        input=(password + "\n").encode() if password is not None else None,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env=QPDF_ENV, check=False,
    ).returncode


def decrypt_if_needed(source, passwords):
    """Return (path_to_upload, temporary_path_or_None). Raises PermissionError."""
    status = qpdf(["--requires-password", source])
    if status == 2:  # not encrypted
        return source, None
    candidates = [""] if status == 3 else passwords
    for password in candidates:
        handle, target = tempfile.mkstemp(dir=WORK_DIR, suffix=".pdf")
        os.close(handle)
        if qpdf(["--password-file=-", "--decrypt", source, target], password) in (0, 3):
            return target, target
        os.unlink(target)
    raise PermissionError("no configured password opens the PDF")


def source_files():
    """Yield (absolute, relative) for every visible file in the source folder."""
    for root, directories, files in os.walk(SOURCE_DIR):
        directories[:] = sorted(d for d in directories if not d.startswith("."))
        for name in sorted(files):
            if name.startswith("."):
                continue
            absolute = os.path.join(root, name)
            yield absolute, nfc(os.path.relpath(absolute, SOURCE_DIR).replace(os.sep, "/"))


def source_snapshot():
    """Digest of (path, size, mtime) for every source file; cheap stat-only walk."""
    snapshot = hashlib.sha256()
    for absolute, relative in source_files():
        try:
            info = os.stat(absolute)
        except OSError:
            continue
        snapshot.update(f"{relative}\0{info.st_size}\0{info.st_mtime_ns}\n".encode())
    return snapshot.hexdigest()


def remember_snapshot():
    try:
        with open(SNAPSHOT_FILE, "w", encoding="utf-8") as handle:
            handle.write(source_snapshot())
    except OSError as error:
        log(f"WARNING: unable to record the source snapshot: {error.__class__.__name__}")


def read_snapshot():
    """Baseline of the last run, or None when no run recorded one or it was dropped."""
    try:
        with open(SNAPSHOT_FILE, encoding="utf-8") as handle:
            return handle.read().strip() or None
    except OSError:
        return None


def forget_snapshot():
    try:
        os.unlink(SNAPSHOT_FILE)
    except FileNotFoundError:
        pass


def digests(path):
    sha256, md5 = hashlib.sha256(), hashlib.md5(usedforsecurity=False)
    with open(path, "rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            sha256.update(chunk)
            md5.update(chunk)
    return sha256.hexdigest(), md5.hexdigest()


# -----------------------------------------------------------------------------
# Metrics
# -----------------------------------------------------------------------------

def sample_months(content):
    """Return the (year, month) of every sample or service date labelled in the text."""
    months = set()
    for match in DATE_IN_TEXT.finditer(content or ""):
        label = content[max(0, match.start() - 32):match.start()]
        if not SAMPLE_LABEL.search(label) or OTHER_LABEL.search(label):
            continue
        g = match.groups()
        if g[0]:
            year, month = int(g[2]), int(g[1])
        elif g[3]:
            year, month = int(g[3]), int(g[4])
        else:
            year, month = int(g[8]), MONTHS.get(fold(g[7]), 0) or {
                "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7,
                "ago": 8, "sep": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12}.get(fold(g[7])[:3], 0)
        if 1 <= month <= 12:
            months.add((year, month))
    return months


def publish_metrics(status, started, counts, date_review=None):
    final = os.path.join(METRICS_DIR, METRICS_FILE)
    now = int(time.time())
    last_success = now if status == 1 else 0
    if status != 1 and os.path.exists(final):
        with open(final, encoding="utf-8") as handle:
            for line in handle:
                name, _, value = line.strip().partition(" ")
                if name == f"{METRICS_PREFIX}_last_success_timestamp_seconds" and value.isdigit():
                    last_success = int(value)
    lines = []
    for name, value, text in (
        ("last_run_timestamp_seconds", now, "Unix time of the latest completed attempt."),
        ("last_success_timestamp_seconds", last_success, "Unix time of the latest successful attempt."),
        ("last_status", status, "Status of the latest completed attempt, one for success."),
        ("last_duration_seconds", now - int(started), "Duration of the latest completed attempt."),
    ):
        lines += [f"# HELP {METRICS_PREFIX}_{name} {text}",
                  f"# TYPE {METRICS_PREFIX}_{name} gauge",
                  f"{METRICS_PREFIX}_{name} {value}"]
    lines += [f"# HELP {METRICS_PREFIX}_files Files per result in the latest completed attempt.",
              f"# TYPE {METRICS_PREFIX}_files gauge"]
    lines += [f'{METRICS_PREFIX}_files{{result="{key}"}} {counts.get(key, 0)}' for key in RESULTS]
    if date_review is not None:
        lines += [f"# HELP {METRICS_PREFIX}_date_review Exams whose date has another month or year than the report.",
                  f"# TYPE {METRICS_PREFIX}_date_review gauge",
                  f"{METRICS_PREFIX}_date_review {date_review}"]
    try:
        handle, temporary = tempfile.mkstemp(dir=METRICS_DIR, prefix=f".{METRICS_FILE}.")
        with os.fdopen(handle, "w", encoding="utf-8") as output:
            output.write("\n".join(lines) + "\n")
        os.chmod(temporary, 0o644)
        os.replace(temporary, final)
    except OSError as error:
        log(f"WARNING: unable to publish metrics: {error.__class__.__name__}")


# -----------------------------------------------------------------------------
# Synchronization
# -----------------------------------------------------------------------------

class Sync:
    def __init__(self, api, namer, passwords, task_timeout, settle_seconds):
        self.api = api
        self.namer = namer
        self.passwords = passwords
        self.task_timeout = task_timeout
        self.settle_seconds = settle_seconds
        self.counts = dict.fromkeys(RESULTS, 0)

    def resolve_model(self):
        def required(path, name):
            item = self.api.find_by_name(path, name)
            if not item:
                raise SystemExit(f"Missing Paperless object {name!r}; run model-init first")
            return item["id"]

        self.type_id = required("/api/document_types/", DOCUMENT_TYPE)
        self.tags = {name: required("/api/tags/", name)
                     for name in (TAG_MEDICAL, TAG_REVIEW_DATE, TAG_REVIEW_TITLE)}
        self.category_tags = {}
        for category in set(self.namer.categories.values()):
            self.category_tags[category] = required("/api/tags/", category)
        self.field_path = required("/api/custom_fields/", FIELD_PATH)
        self.field_hash = required("/api/custom_fields/", FIELD_HASH)

    def existing(self, relative):
        """Return (found, stored_hash, user_can_change) for this source path."""
        query = json.dumps([self.field_path, "exact", relative])
        for document in self.api.results("/api/documents/", custom_field_query=query, page_size=5):
            values = {f.get("field"): f.get("value") for f in document.get("custom_fields", [])}
            if values.get(self.field_path) == relative:
                return True, values.get(self.field_hash), document.get("user_can_change")
        return False, None, None

    def is_duplicate(self, upload_path):
        """True only when Paperless confirms an identical stored file."""
        for checksum in digests(upload_path):
            for document in self.api.results("/api/documents/", checksum__iexact=checksum, page_size=3):
                metadata = self.api.get(f"/api/documents/{document['id']}/metadata/") or {}
                if str(metadata.get("original_checksum", "")).lower() == checksum:
                    return True
        return False

    def wait_for_task(self, task_id):
        """Poll an API v10 task: lowercase status, related_document_ids and result_data."""
        deadline = time.monotonic() + self.task_timeout
        while time.monotonic() < deadline:
            data = self.api.get("/api/tasks/", task_id=task_id)
            tasks = data.get("results", []) if isinstance(data, dict) else (data or [])
            if tasks:
                task = tasks[0]
                status = str(task.get("status", "")).lower()
                result = task.get("result_data") or {}
                if status == "success":
                    ids = task.get("related_document_ids") or []
                    document_id = result.get("document_id") or (ids[0] if ids else None)
                    if document_id is None:
                        return "failure", None
                    return "success", document_id
                if status in ("failure", "revoked"):
                    if result.get("duplicate_of"):
                        return "duplicate", None
                    return "failure", None
            time.sleep(5)
        return "timeout", None

    def verify_document(self, document_id):
        """post_document makes the uploader the owner; the workflow must reassign it."""
        document = self.api.get(f"/api/documents/{document_id}/")
        if not document or document.get("owner") is None:
            raise ApiError("uploaded exam has no owner; check the ownership workflow")
        if document.get("user_can_change") is not False:
            raise ApiError("sync-medico still owns the uploaded exam; check the ownership workflow")
        fields = {f.get("field") for f in document.get("custom_fields", [])}
        if self.field_path not in fields or self.field_hash not in fields:
            raise ApiError("custom fields were not stored with the upload")

    def process(self, absolute, relative, original_hash, ident):
        extension = os.path.splitext(relative)[1]
        if extension.lower() not in SUPPORTED_EXTENSIONS:
            self.counts["unsupported"] += 1
            log(f"UNSUPPORTED {ident}")
            return
        found, stored_hash, can_change = self.existing(relative)
        if found:
            # Re-checked on every run: sync-medico must never own an exam.
            if can_change is True:
                self.counts["failed"] += 1
                log(f"ERROR sync-medico still owns an uploaded exam; check the ownership workflow: {ident}")
            elif stored_hash == original_hash:
                self.counts["skipped"] += 1
            else:
                self.counts["modified"] += 1
                log(f"WARNING modified after upload, not re-uploaded: {ident}")
            return

        temporary = None
        try:
            upload_path = absolute
            if extension.lower() == ".pdf":
                try:
                    upload_path, temporary = decrypt_if_needed(absolute, self.passwords)
                except PermissionError:
                    self.counts["encrypted_no_password"] += 1
                    log(f"ERROR encrypted PDF without a working password: {ident}")
                    return
            if self.is_duplicate(upload_path):
                self.counts["duplicate"] += 1
                log(f"WARNING duplicate content already in Paperless: {ident}")
                return

            date, category, title, review_title = self.namer.describe(relative)
            tags = [self.tags[TAG_MEDICAL]]
            if category:
                tags.append(self.category_tags[category])
            if date is None:
                tags.append(self.tags[TAG_REVIEW_DATE])
            if review_title:
                tags.append(self.tags[TAG_REVIEW_TITLE])

            fields = [
                ("document", f"{title}{extension.lower()}".replace('"', "")),
                ("title", title),
                ("document_type", self.type_id),
                ("custom_fields", json.dumps({str(self.field_path): relative,
                                              str(self.field_hash): original_hash})),
            ]
            fields += [("tags", tag) for tag in tags]
            if date:
                fields.append(("created", date.isoformat()))

            task_id = self.api.upload(upload_path, fields)
            outcome, document_id = self.wait_for_task(str(task_id).strip('"'))
            if outcome == "success":
                self.verify_document(document_id)
                self.counts["uploaded"] += 1
                log(f"UPLOADED {ident}")
            elif outcome == "duplicate":
                self.counts["duplicate"] += 1
                log(f"WARNING Paperless rejected a duplicate: {ident}")
            else:
                self.counts["failed"] += 1
                log(f"ERROR upload {outcome}: {ident}")
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)

    def run(self):
        self.api.check_version()
        self.resolve_model()
        for absolute, relative in source_files():
            ident = self.namer.mask(relative)
            try:
                # A file still being copied is left for the next run. Only
                # ctime is used: the copying client sets mtime, which may be in
                # the past or the future, but every write updates ctime. A
                # ctime ahead of the clock never defers, so it cannot loop.
                age = time.time() - os.stat(absolute).st_ctime
                if 0 <= age < self.settle_seconds:
                    self.counts["deferred"] += 1
                    log(f"DEFERRED recently changed, retried after it settles: {ident}")
                    continue
                original_hash, _ = digests(absolute)
                ident = f"{ident}#{original_hash[:12]}"
                self.process(absolute, relative, original_hash, ident)
            except OSError as error:
                self.counts["failed"] += 1
                log(f"ERROR unreadable {ident}: {error.__class__.__name__}")
            except ApiError as error:
                # Includes HTTP 5xx: only this file fails; the run continues.
                self.counts["failed"] += 1
                log(f"ERROR {ident}: {self.namer.mask(str(error))}")
        if self.counts["deferred"]:
            # Without a baseline the watcher treats the folder as changed and
            # starts another run once it is stable.
            forget_snapshot()
        summary = " ".join(f"{key}={value}" for key, value in self.counts.items())
        log(f"SUMMARY {summary}")
        return self.counts["failed"] == 0 and self.counts["encrypted_no_password"] == 0

    def date_review(self, accepted):
        """Count exams whose created month or year differs from the report (MQ-05).

        Read-only: sync-medico cannot change exams, so the owner corrects the
        date in Paperless or lists the id in SYNC_DATE_ACCEPTED. Exams without a
        labelled sample date, summaries and accepted ids are not counted.
        """
        summary = self.api.find_by_name("/api/document_types/", TYPE_SUMMARY)
        flagged = []
        for document in self.api.all_results("/api/documents/", tags__id__all=self.tags[TAG_MEDICAL],
                                              fields="id,created,document_type,content"):
            if document["id"] in accepted or (summary and document.get("document_type") == summary["id"]):
                continue
            months = sample_months(document.get("content"))
            created = str(document.get("created") or "")[:7]
            if months and created not in {f"{year:04d}-{month:02d}" for year, month in months}:
                flagged.append(document["id"])
        if flagged:
            log(f"WARNING date month or year differs from the report; correct it in Paperless or accept it: ids "
                f"{', '.join(map(str, sorted(flagged)))}")
        return len(flagged)


def command_sync():
    started = time.time()
    os.makedirs(WORK_DIR, exist_ok=True)
    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        log("Another sync run holds the lock; nothing to do.")
        return EXIT_LOCKED

    # Baseline for wait-change, taken before the walk so that changes made
    # during this run start another one.
    remember_snapshot()

    # Secrets are read once and removed from the process environment.
    token = os.environ.pop("PAPERLESS_SYNC_TOKEN", "")
    passwords = json_env("PDF_PASSWORDS", [])
    os.environ.pop("PDF_PASSWORDS", None)
    counts = {}
    try:
        if not token:
            raise SystemExit("PAPERLESS_SYNC_TOKEN is required")
        if not isinstance(passwords, list) or not all(isinstance(p, str) for p in passwords):
            raise SystemExit("PDF_PASSWORDS must be a JSON list of strings")
        namer = Namer(json_env("SYNC_CATEGORY_MAP", {}), json_env("SYNC_PERSONAL_PATTERNS", []))
        api = Paperless(os.environ.get("PAPERLESS_INTERNAL_URL", "http://homelab07-paperless-ngx:8000"), token)
        api.redact = namer.mask
        sync = Sync(api, namer, passwords, int(os.environ.get("SYNC_TASK_TIMEOUT", "900")),
                    int_env("SYNC_SETTLE_SECONDS", 30))
        counts = sync.counts
        accepted = json_env("SYNC_DATE_ACCEPTED", [])
        if not isinstance(accepted, list) or not all(isinstance(i, int) for i in accepted):
            raise SystemExit("SYNC_DATE_ACCEPTED must be a JSON list of document ids")
        ok = sync.run()
        try:
            review = sync.date_review(set(accepted))
        except ApiError as error:
            # The review never fails the sync; the metric is left out instead.
            log(f"WARNING date review skipped: {namer.mask(str(error))}")
            review = None
        publish_metrics(1 if ok else 0, started, counts, review)
        return EXIT_OK if ok else EXIT_FAILED
    except Unreachable as error:
        log(f"ERROR Paperless unreachable: {error}")
        publish_metrics(0, started, counts)
        return EXIT_UNREACHABLE
    except (SystemExit, ApiError, ValueError, re.error) as error:
        log(f"ERROR {error}")
        publish_metrics(0, started, counts)
        return EXIT_FAILED


# -----------------------------------------------------------------------------
# Data model (administrator token, one-off)
# -----------------------------------------------------------------------------

def ensure(api, path, name, payload):
    item = api.find_by_name(path, name)
    if item:
        log(f"exists  {path} {name}")
        return item["id"]
    created = api.post(path, payload)
    log(f"created {path} {name}")
    return created["id"]


def ensure_shared(api, path, name, payload, sharing, rule=None):
    """Create or reconcile an owned object: exam owner + view for sync-medico.

    With a match rule, the rule is reconciled too; without one, the matching
    configured in Paperless is left as it is.

    Names are unique per owner, so another owner may hold the same name. Only an
    object of the exam owner, or else one without owner, is reconciled; objects
    of other owners are never changed (Sprint 019).
    """
    owner_id = sharing["owner"]
    item = (api.find_by_name(path, name, accept=lambda i: i.get("owner") == owner_id)
            or api.find_by_name(path, name, accept=lambda i: i.get("owner") is None))
    if item:
        api.request("PATCH", f"{path}{item['id']}/", body={**sharing, **(rule or {})})
        log(f"reconciled {path} {name} owner and permissions{' and match rule' if rule else ''}")
        return item["id"]
    created = api.post(path, {**payload, **sharing, **(rule or {})})
    log(f"created {path} {name}")
    return created["id"]


def reader_usernames(owner_username):
    readers = json_env("SYNC_READER_USERNAMES", [])
    if not isinstance(readers, list) or not all(isinstance(r, str) and r.strip() for r in readers):
        raise SystemExit("SYNC_READER_USERNAMES must be a JSON list of user names")
    readers = sorted({r.strip() for r in readers})
    # A reader is reduced to view-only rights: never the owner or the uploader.
    if any(r.casefold() in (owner_username.casefold(), SYNC_USERNAME) for r in readers):
        raise SystemExit("SYNC_READER_USERNAMES must not include the exam owner or sync-medico")
    return readers


def ai_reader_config(owner_username, readers):
    """Return (username, {key: tag name}) of the AI reader, or None (Sprint 024).

    Both SYNC_AI_READER_USERNAME and SYNC_AI_TAGS are set, or neither. Every
    value is validated before the first write.
    """
    username = os.environ.get("SYNC_AI_READER_USERNAME", "").strip()
    tags = json_env("SYNC_AI_TAGS", {})
    if not username:
        if tags:
            raise SystemExit("SYNC_AI_TAGS needs SYNC_AI_READER_USERNAME")
        return None
    reserved = {owner_username.casefold(), SYNC_USERNAME, *(r.casefold() for r in readers)}
    if username.casefold() in reserved:
        raise SystemExit("SYNC_AI_READER_USERNAME must not be the exam owner, sync-medico or a read-only user")
    if (not isinstance(tags, dict) or set(tags) != set(AI_TAG_KEYS)
            or not all(isinstance(v, str) and v.strip() for v in tags.values())):
        raise SystemExit(f"SYNC_AI_TAGS must name one tag for each of {', '.join(AI_TAG_KEYS)}")
    names = {k: nfc(v.strip()) for k, v in tags.items()}
    if len({fold(n) for n in names.values()}) != len(names):
        raise SystemExit("SYNC_AI_TAGS must use a different name for each tag")
    return username, names


def reader_tag_names(category_map, tag_rules, ai):
    """Tags read-only users view: the managed tags and, with an AI reader, its read tag."""
    return (*managed_tag_names(category_map, tag_rules), *((ai[1]["read"],) if ai else ()))


def match_rules(variable):
    """Return {name: Paperless matching fields} from a private JSON variable.

    Format: {"Name": {"algorithm": "any|all|literal|regex", "match": "..."}}.
    Every rule is validated before the first write. A regular expression saved
    as a word list matches nothing, and one without a word boundary matches
    short names inside other words, so both are refused.
    """
    configured = json_env(variable, {})
    if not isinstance(configured, dict):
        raise SystemExit(f"{variable} must be a JSON object")
    rules = {}
    for name, rule in configured.items():
        algorithm = rule.get("algorithm") if isinstance(rule, dict) else None
        match = rule.get("match") if isinstance(rule, dict) else None
        if not name.strip() or algorithm not in MATCH_ALGORITHMS or not isinstance(match, str) or not match.strip():
            raise SystemExit(f"{variable}: rule {name!r} needs an algorithm ({', '.join(MATCH_ALGORITHMS)}) and a match")
        if algorithm == "regex":
            try:
                re.compile(match)
            except re.error:
                raise SystemExit(f"{variable}: rule {name!r} is not a valid regular expression") from None
            if "\\b" not in match:
                raise SystemExit(f"{variable}: rule {name!r} needs a word boundary (\\b)")
        elif re.search(r"[\\|()\[\]]", match):
            raise SystemExit(f"{variable}: rule {name!r} looks like a regular expression; use algorithm regex")
        if fold(name) in {fold(n) for n in (TAG_MEDICAL, TAG_REVIEW_DATE, TAG_REVIEW_TITLE)}:
            raise SystemExit(f"{variable}: {name!r} is assigned by the sync and cannot have a match rule")
        rules[nfc(name.strip())] = {"matching_algorithm": MATCH_ALGORITHMS[algorithm],
                                    "match": match, "is_insensitive": True}
    return rules


def rule_matches(rule, content):
    """Evaluate a match rule on document content as Paperless-ngx 3.4 does."""
    algorithm, match = rule["matching_algorithm"], rule["match"]
    if algorithm == MATCH_ALGORITHMS["regex"]:
        return bool(re.search(match, content, re.IGNORECASE))
    if algorithm == MATCH_ALGORITHMS["literal"]:
        return bool(re.search(rf"\b{re.escape(match)}\b", content, re.IGNORECASE))
    terms = [(quoted or word).split() for quoted, word in re.findall(r'"([^"]+)"|(\S+)', match)]
    found = (re.search(r"\b" + r"\s+".join(map(re.escape, term)) + r"\b", content, re.IGNORECASE)
             for term in terms if term)
    return any(found) if algorithm == MATCH_ALGORITHMS["any"] else all(found)


def managed_tag_names(category_map, tag_rules=()):
    return (TAG_MEDICAL, TAG_REVIEW_DATE, TAG_REVIEW_TITLE, *sorted({*category_map.values(), *tag_rules}))


def reader_scope(api, owner_id, tag_names):
    """Tags and correspondents read-only users may view (Sprint 019).

    Only the tags managed by model-init and the correspondents of the exam
    owner. Objects of any other owner, or without owner, are never included.
    """
    names = {nfc(name).casefold() for name in tag_names}
    tags = [t["id"] for t in api.all_results("/api/tags/")
            if t.get("owner") == owner_id and nfc(str(t.get("name", ""))).casefold() in names]
    correspondents = [c["id"] for c in api.all_results("/api/correspondents/")
                      if c.get("owner") == owner_id]
    return {"tags": tags, "correspondents": correspondents}


def grant_ai_reader(api, ai_id, owner_id, medical_tag):
    """Add view and change on the exam owner's exams for the AI reader (Sprint 024)."""
    documents = [d["id"] for d in api.all_results("/api/documents/", tags__id__all=medical_tag, fields="id,owner")
                 if d.get("owner") == owner_id]
    if documents:
        api.post("/api/documents/bulk_edit/", {
            "documents": documents,
            "method": "set_permissions",
            "parameters": {"set_permissions": {"view": {"users": [ai_id], "groups": []},
                                               "change": {"users": [ai_id], "groups": []}},
                           "merge": True},
        })
    log(f"granted the AI reader view and change on {len(documents)} exams")


def grant_readers(api, reader_ids, owner_id, tag_names, medical_tag):
    """Add view for read-only users without removing existing permissions or owners."""
    view = {
        "view": {"users": reader_ids, "groups": []},
        "change": {"users": [], "groups": []},
    }
    for object_type, ids in reader_scope(api, owner_id, tag_names).items():
        if ids:
            api.post("/api/bulk_edit_objects/", {
                "objects": ids,
                "object_type": object_type,
                "operation": "set_permissions",
                "permissions": view,
                "merge": True,
            })
        log(f"granted read-only view on {len(ids)} {object_type}")
    documents = [d["id"] for d in api.all_results("/api/documents/", tags__id__all=medical_tag, fields="id,owner")
                 if d.get("owner") == owner_id]
    if documents:
        api.post("/api/documents/bulk_edit/", {
            "documents": documents,
            "method": "set_permissions",
            "parameters": {"set_permissions": view, "merge": True},
        })
    log(f"granted read-only view on {len(documents)} exams")


def revoke_readers_outside_scope(api, reader_ids, owner_id, tag_names):
    """Remove read-only users from tags and correspondents outside reader_scope.

    Only the read-only users are removed; every other user, group and the owner
    are kept. Returns the number of objects changed.
    """
    readers = set(reader_ids)
    total = 0
    for object_type, allowed in reader_scope(api, owner_id, tag_names).items():
        revoked = 0
        for item in api.all_results(f"/api/{object_type}/", full_perms="true"):
            permissions = item.get("permissions") or {}
            granted = {u for entry in permissions.values() for u in entry.get("users", [])}
            if item["id"] in allowed or not readers & granted:
                continue
            api.request("PATCH", f"/api/{object_type}/{item['id']}/", body={"set_permissions": {
                action: {
                    "users": [u for u in permissions.get(action, {}).get("users", []) if u not in readers],
                    "groups": permissions.get(action, {}).get("groups", []),
                }
                for action in ("view", "change")
            }})
            revoked += 1
        log(f"revoked read-only access on {revoked} {object_type} outside the reader scope")
        total += revoked
    return total


def warn_unowned(api):
    """Log objects without owner: every user with the model permission sees them."""
    found = False
    for path, query in (("/api/documents/", {"fields": "id,owner"}), ("/api/tags/", {}),
                        ("/api/correspondents/", {}), ("/api/document_types/", {})):
        ids = [str(item["id"]) for item in api.all_results(path, **query) if item.get("owner") is None]
        if ids:
            found = True
            log(f"WARNING {len(ids)} without owner in {path}: ids {', '.join(ids)}")
    return found


def admin_session():
    """Validate the configuration, read the administrator token and resolve users.

    Returns (api, owner_id, readers, reader_ids, category_map). Nothing is
    written: a missing owner or read-only user stops before any change.
    """
    owner_username = os.environ.get("SYNC_OWNER_USERNAME", "").strip()
    if not owner_username:
        raise SystemExit("SYNC_OWNER_USERNAME is required")
    readers = reader_usernames(owner_username)
    category_map = {key: nfc(value) for key, value in json_env("SYNC_CATEGORY_MAP", {}).items()}
    prompt = "Temporary Paperless administrator token: "
    admin_token = getpass.getpass(prompt) if sys.stdin.isatty() else sys.stdin.readline().strip()
    if not admin_token:
        raise SystemExit("An administrator token is required on stdin")

    api = Paperless(os.environ.get("PAPERLESS_INTERNAL_URL", "http://homelab07-paperless-ngx:8000"), admin_token)
    api.check_version()

    owner = api.find_by_name("/api/users/", owner_username, field="username")
    if not owner:
        raise SystemExit("SYNC_OWNER_USERNAME does not match a Paperless user")
    # Resolve every read-only user before the first write: a missing one stops
    # without changes. model-init never creates them.
    reader_ids = []
    for name in readers:
        reader = api.find_by_name("/api/users/", name, field="username")
        if not reader:
            raise SystemExit(f"Read-only user {name!r} does not exist in Paperless; create it first")
        reader_ids.append(reader["id"])
    return api, owner["id"], readers, reader_ids, category_map


def command_reader_cleanup():
    """One-off Sprint 019 cleanup of view rights granted by earlier model-init runs."""
    tag_rules = match_rules("SYNC_TAG_RULES")
    api, owner_id, readers, reader_ids, category_map = admin_session()
    if not reader_ids:
        raise SystemExit("SYNC_READER_USERNAMES is empty; nothing to clean up")
    ai = ai_reader_config(os.environ.get("SYNC_OWNER_USERNAME", "").strip(), readers)
    total = revoke_readers_outside_scope(api, reader_ids, owner_id, reader_tag_names(category_map, tag_rules, ai))
    log(f"Cleanup complete: {total} objects changed. Revoke the temporary administrator token now.")
    return EXIT_OK


def owned_by_name(api, path, owner_id, names):
    """Return {name: id} for objects of the exam owner; every name must exist."""
    wanted = {nfc(name).casefold(): name for name in names}
    found = {}
    for item in api.all_results(path):
        name = wanted.get(nfc(str(item.get("name", ""))).casefold())
        if name and item.get("owner") == owner_id:
            found[name] = item["id"]
    if missing := sorted(set(names) - set(found)):
        raise SystemExit(f"Missing Paperless object {missing[0]!r}; run model-init first")
    return found


def retag_plan(api, owner_id, category_map, tag_rules, correspondent_rules):
    """Return (tags, correspondents, ambiguous) that archived exams lack.

    Additive only. The category comes from the source folder; a content rule
    adds a category only to an exam that has none. Other rule tags are added
    wherever they match. A correspondent is set only on an exam without one
    and when exactly one rule matches. Summaries are skipped: they mention
    every specialty.
    """
    categories = set(category_map.values())
    tags = owned_by_name(api, "/api/tags/", owner_id, {TAG_MEDICAL, *categories, *tag_rules})
    correspondents = owned_by_name(api, "/api/correspondents/", owner_id, correspondent_rules)
    summary = owned_by_name(api, "/api/document_types/", owner_id, {TYPE_SUMMARY})[TYPE_SUMMARY]
    path_field = api.find_by_name("/api/custom_fields/", FIELD_PATH)
    if not path_field:
        raise SystemExit(f"Missing Paperless object {FIELD_PATH!r}; run model-init first")
    namer = Namer(category_map, [])
    add_tags, set_correspondents, ambiguous = {}, {}, []
    for document in api.all_results(
            "/api/documents/", tags__id__all=tags[TAG_MEDICAL],
            fields="id,owner,tags,correspondent,document_type,custom_fields,content"):
        if document.get("owner") != owner_id or document.get("document_type") == summary:
            continue
        current = set(document.get("tags") or [])
        content = document.get("content") or ""
        source = next((f.get("value") for f in document.get("custom_fields") or []
                       if f.get("field") == path_field["id"]), None) or ""
        folder_category = namer.category(source.split("/")[:-1])
        has_category = bool(folder_category) or any(tags[name] in current for name in categories)
        matched = {name for name, rule in tag_rules.items()
                   if (name not in categories or not has_category) and rule_matches(rule, content)}
        if folder_category:
            matched.add(folder_category)
        for name in matched:
            if tags[name] not in current:
                add_tags.setdefault(name, []).append(document["id"])
        if document.get("correspondent") is None:
            names = [name for name, rule in correspondent_rules.items() if rule_matches(rule, content)]
            if len(names) == 1:
                set_correspondents.setdefault(names[0], []).append(document["id"])
            elif names:
                ambiguous.append(document["id"])
    return ({tags[name]: (name, ids) for name, ids in add_tags.items()},
            {correspondents[name]: (name, ids) for name, ids in set_correspondents.items()}, ambiguous)


def command_retag(apply=True):
    """One-time assignment of new rules to archived exams (Sprint 022, MQ-10)."""
    tag_rules = match_rules("SYNC_TAG_RULES")
    correspondent_rules = match_rules("SYNC_CORRESPONDENT_RULES")
    api, owner_id, _, _, category_map = admin_session()
    tags, correspondents, ambiguous = retag_plan(api, owner_id, category_map, tag_rules, correspondent_rules)
    verb = "added" if apply else "would add"
    for tag_id, (name, ids) in sorted(tags.items()):
        if apply:
            api.post("/api/documents/bulk_edit/", {
                "documents": ids, "method": "modify_tags",
                "parameters": {"add_tags": [tag_id], "remove_tags": []}})
        log(f"{verb} tag {name} to {len(ids)} exams: ids {', '.join(map(str, sorted(ids)))}")
    for correspondent_id, (name, ids) in sorted(correspondents.items()):
        if apply:
            api.post("/api/documents/bulk_edit/", {
                "documents": ids, "method": "set_correspondent",
                "parameters": {"correspondent": correspondent_id}})
        log(f"{verb} correspondent {name} to {len(ids)} exams: ids {', '.join(map(str, sorted(ids)))}")
    if ambiguous:
        log(f"WARNING several correspondents match; assign by hand: ids {', '.join(map(str, sorted(ambiguous)))}")
    if not tags and not correspondents:
        log("Nothing to add.")
    log(f"{'Retag' if apply else 'Preview'} complete. Revoke the temporary administrator token now.")
    return EXIT_OK


def command_retag_preview():
    return command_retag(apply=False)


def command_model_init():
    # Validated before the first write.
    tag_rules = match_rules("SYNC_TAG_RULES")
    correspondent_rules = match_rules("SYNC_CORRESPONDENT_RULES")
    api, owner_id, readers, reader_ids, category_map = admin_session()
    ai = ai_reader_config(os.environ.get("SYNC_OWNER_USERNAME", "").strip(), readers)
    if ai and {fold(n) for n in ai[1].values()} & {fold(n) for n in managed_tag_names(category_map, tag_rules)}:
        raise SystemExit("SYNC_AI_TAGS must not reuse a tag managed by the sync")

    sync_user = api.find_by_name("/api/users/", SYNC_USERNAME, field="username")
    if sync_user:
        sync_user_id = sync_user["id"]
        # Reconcile privileges so drift (for example manual staff rights) is reverted.
        api.request("PATCH", f"/api/users/{sync_user_id}/", body={
            "is_staff": False,
            "is_superuser": False,
            "user_permissions": SYNC_PERMISSIONS,
        })
        log(f"reconciled /api/users/ {SYNC_USERNAME} permissions")
    else:
        sync_user_id = api.post("/api/users/", {
            "username": SYNC_USERNAME,
            # Random and never stored: the account authenticates by token only.
            "password": secrets.token_urlsafe(48),
            "is_staff": False,
            "is_superuser": False,
            "is_active": True,
            "user_permissions": SYNC_PERMISSIONS,
        })["id"]
        log(f"created /api/users/ {SYNC_USERNAME}")

    for name, reader_id in zip(readers, reader_ids):
        # Groups are emptied too: a group with add or change rights would
        # override the read-only contract.
        api.request("PATCH", f"/api/users/{reader_id}/", body={
            "is_staff": False,
            "is_superuser": False,
            "groups": [],
            "user_permissions": READER_PERMISSIONS,
        })
        log(f"reconciled /api/users/ {name} read-only permissions")

    ai_id = None
    if ai:
        ai_reach = {"is_staff": False, "is_superuser": False, "groups": [],
                    "user_permissions": AI_READER_PERMISSIONS}
        ai_user = api.find_by_name("/api/users/", ai[0], field="username")
        if ai_user:
            ai_id = ai_user["id"]
            api.request("PATCH", f"/api/users/{ai_id}/", body=ai_reach)
            log(f"reconciled /api/users/ {ai[0]} AI reader permissions")
        else:
            ai_id = api.post("/api/users/", {
                "username": ai[0],
                # Random and never stored: the account authenticates by token only.
                "password": secrets.token_urlsafe(48),
                "is_active": True,
                **ai_reach,
            })["id"]
            log(f"created /api/users/ {ai[0]}; create its token in /admin/ → Auth tokens")

    # Types and tags are owned objects in Paperless: global view permission is
    # not enough. The exam owner owns them; sync-medico and the read-only users
    # get view access.
    viewers = [sync_user_id, *reader_ids]
    sharing = {
        "owner": owner_id,
        "set_permissions": {
            "view": {"users": viewers, "groups": []},
            "change": {"users": [], "groups": []},
        },
    }
    no_matching = {"matching_algorithm": MATCH_NONE, "match": ""}
    type_id = ensure_shared(api, "/api/document_types/", DOCUMENT_TYPE,
                            {"name": DOCUMENT_TYPE, **no_matching}, sharing)
    ensure_shared(api, "/api/document_types/", TYPE_SUMMARY, {"name": TYPE_SUMMARY, **no_matching}, sharing)
    medical_tag = None
    for name in managed_tag_names(category_map, tag_rules):
        tag_id = ensure_shared(api, "/api/tags/", name,
                               {"name": name, "is_inbox_tag": False, **no_matching}, sharing, tag_rules.get(name))
        if name == TAG_MEDICAL:
            medical_tag = tag_id
    for name, rule in correspondent_rules.items():
        ensure_shared(api, "/api/correspondents/", name, {"name": name, **no_matching}, sharing, rule)
    for name in (FIELD_PATH, FIELD_HASH):
        ensure(api, "/api/custom_fields/", name, {"name": name, "data_type": "string"})

    ai_tag_ids = {}
    if ai:
        # Owned by the exam owner. The AI reader views every AI tag; read-only
        # users view only the read tag, so they know a text was read by AI.
        for key in AI_TAG_KEYS:
            name = ai[1][key]
            view = [ai_id, *(reader_ids if key == "read" else [])]
            ai_tag_ids[key] = ensure_shared(
                api, "/api/tags/", name, {"name": name, "is_inbox_tag": False, **no_matching},
                {"owner": owner_id, "set_permissions": {"view": {"users": view, "groups": []},
                                                        "change": {"users": [], "groups": []}}})
    changers = [ai_id] if ai_id else []

    existing_workflow = api.find_by_name("/api/workflows/", WORKFLOW_NAME)
    if existing_workflow:
        # Nested workflow updates are not reconciled automatically: verify the
        # contract and stop on drift so the operator recreates it deliberately.
        triggers = existing_workflow.get("triggers", [])
        actions = existing_workflow.get("actions", [])
        trigger_ok = any(
            t.get("type") == TRIGGER_DOCUMENT_ADDED
            and medical_tag in (t.get("filter_has_tags") or [])
            and SOURCE_API_UPLOAD in (t.get("sources") or [])
            for t in triggers
        )
        action_ok = any(
            a.get("assign_owner") == owner_id
            and set(viewers + changers) <= set(a.get("assign_view_users") or [])
            and set(changers) <= set(a.get("assign_change_users") or [])
            for a in actions
        )
        if not (existing_workflow.get("enabled") and trigger_ok and action_ok):
            raise SystemExit(
                f"Workflow {WORKFLOW_NAME!r} differs from the Sprint 015 contract; "
                "delete it in Paperless and run model-init again"
            )
        log(f"verified /api/workflows/ {WORKFLOW_NAME}")
    else:
        create_workflow(api, owner_id, viewers + changers, type_id, medical_tag, changers)

    if reader_ids:
        grant_readers(api, reader_ids, owner_id, managed_tag_names(category_map, tag_rules), medical_tag)
    if ai_id:
        grant_ai_reader(api, ai_id, owner_id, medical_tag)
        # The AI reader and the score job are configured with these numbers.
        log("AI tag ids: " + ", ".join(f"{key} {ai_tag_ids[key]}" for key in AI_TAG_KEYS))
    if warn_unowned(api):
        log("Data model ready with warnings: assign an owner to the objects listed above. "
            "Revoke the temporary administrator token now.")
    else:
        log("Data model ready. Revoke the temporary administrator token now.")
    return EXIT_OK


def create_workflow(api, owner_id, viewers, type_id, medical_tag, changers=()):
    no_matching = {"matching_algorithm": MATCH_NONE, "match": ""}
    ensure(api, "/api/workflows/", WORKFLOW_NAME, {
        "name": WORKFLOW_NAME,
        "order": 0,
        "enabled": True,
        "triggers": [{
            "type": TRIGGER_DOCUMENT_ADDED,
            "sources": [SOURCE_API_UPLOAD],
            "filter_has_tags": [medical_tag],
            **no_matching,
        }],
        "actions": [{
            "type": ACTION_ASSIGNMENT,
            "assign_document_type": type_id,
            "assign_owner": owner_id,
            "assign_view_users": viewers,
            **({"assign_change_users": list(changers)} if changers else {}),
        }],
    })


def command_next_delay():
    hour = int(os.environ.get("SYNC_HOUR", "3"))
    now = dt.datetime.now()
    target = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if target <= now:
        target += dt.timedelta(days=1)
    print(int((target - now).total_seconds()))
    return EXIT_OK


def command_wait_ready():
    """Wait until Paperless answers HTTP before the first run after a start."""
    api = Paperless(os.environ.get("PAPERLESS_INTERNAL_URL", "http://homelab07-paperless-ngx:8000"), None)
    deadline = time.monotonic() + int(os.environ.get("SYNC_STARTUP_WAIT", "600"))
    while time.monotonic() < deadline:
        try:
            api.get("/api/")
            return EXIT_OK
        except ApiError as error:
            if error.status and error.status < 500:
                return EXIT_OK  # Answering (for example 401): ready.
        except Unreachable:
            pass
        time.sleep(15)
    log("Paperless did not answer within SYNC_STARTUP_WAIT; starting anyway.")
    return EXIT_OK


def command_wait_change(seconds):
    """Return after a stable source change or when SECONDS elapse, whichever is first.

    The folder is polled every SYNC_WATCH_INTERVAL seconds with a stat-only walk.
    A snapshot that differs from the last run's baseline must stay unchanged for
    SYNC_SETTLE_SECONDS, so a copy in progress or a batch of files starts one run.
    """
    deadline = time.monotonic() + seconds
    interval = int_env("SYNC_WATCH_INTERVAL", 30)
    settle = int_env("SYNC_SETTLE_SECONDS", 30)
    if interval <= 0:  # Watcher disabled: daily run only.
        time.sleep(max(0, seconds))
        return EXIT_OK
    pending, since = None, None
    while (remaining := deadline - time.monotonic()) > 0:
        time.sleep(min(interval, remaining))
        current = source_snapshot()
        # Re-read every poll: a concurrent manual run may have replaced the
        # baseline or dropped it after deferring files.
        if current == read_snapshot():
            pending = None
        elif current != pending:
            pending, since = current, time.monotonic()
        elif time.monotonic() - since >= settle:
            log("Source folder changed and settled; starting sync.")
            return EXIT_OK
    return EXIT_OK


def command_preview():
    """Show what a sync would derive, before the first load. Nothing is uploaded."""
    namer = Namer(json_env("SYNC_CATEGORY_MAP", {}), json_env("SYNC_PERSONAL_PATTERNS", []))
    for _, relative in source_files():
        extension = os.path.splitext(relative)[1].lower()
        if extension not in SUPPORTED_EXTENSIONS:
            print(f"UNSUPPORTED {namer.mask(relative)}")
            continue
        date, category, title, review_title = namer.describe(relative)
        review = [tag for tag, flag in ((TAG_REVIEW_DATE, date is None),
                                        (TAG_REVIEW_TITLE, review_title)) if flag]
        print(" | ".join((
            namer.mask(relative),
            date.isoformat() if date else "-",
            category or "-",
            title,
            ",".join(review) or "-",
        )))
    return EXIT_OK


def main(arguments):
    commands = {
        "sync": command_sync,
        "preview": command_preview,
        "model-init": command_model_init,
        "reader-cleanup": command_reader_cleanup,
        "retag-preview": command_retag_preview,
        "retag": command_retag,
        "next-delay": command_next_delay,
        "wait-ready": command_wait_ready,
        "wait-change": command_wait_change,
    }
    name, rest = (arguments[0], arguments[1:]) if arguments else (None, [])
    if name == "wait-change" and len(rest) == 1 and rest[0].isdigit():
        rest = [int(rest[0])]
    elif name not in commands or rest or name == "wait-change":
        print(__doc__, file=sys.stderr)
        return 2
    try:
        return commands[name](*rest)
    except SystemExit as error:
        if isinstance(error.code, str):
            log(f"ERROR {error.code}")
            return EXIT_FAILED
        raise


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
