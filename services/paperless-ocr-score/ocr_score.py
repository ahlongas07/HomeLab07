#!/usr/bin/env python3
"""HomeLab07 Paperless OCR reading score (Sprint 023).

Scores how well the text Paperless-ngx holds for each document matches what
the document says, without AI and without writing to Paperless.

Commands:
  watch                keep running: score at start, when the documents of
                       Paperless change, and at least once a day
  score                score every document, update the private report and
                       the metrics; store a baseline for documents scored for
                       the first time
  baseline-reset ID... set the baseline of these documents again from their
                       current score (owner only; records who and when)
  access-init          reconcile the view-only scoring account, its view on
                       every document and the workflow that covers new
                       documents; reads a temporary administrator token on stdin
  check                validate the configuration without calling Paperless
  build-words FILE...  image build only: fold expanded dictionaries into the
                       general word list on stdout

Standard library only, plus pdftotext from poppler-utils for the text layer
of born-digital PDFs. Document text and original files are held in memory or
in the tmpfs at OCR_SCORE_TMP only; nothing of their content is written to
disk, metrics, logs, baselines or reports (OS-15).
"""

import csv
import fcntl
import getpass
import http.client
import json
import math
import os
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field

# --- Score model (OS-02 to OS-05) --------------------------------------------
# Weights and scales are public; every change increases SCORE_VERSION (OS-03).

SCORE_VERSION = 3

DENSITY_FULL = 200        # non-space characters per page that count as full density
WORDS_FULL = 0.85         # share of recognizable words that counts as full
NOISE_FULL = 0.20         # share of affected characters that counts as full noise

WEIGHTS_LAB = {"density": 0.25, "words": 0.30, "noise": 0.20, "structure": 0.25}
# Other kinds share the weight of structure among D, R and N in proportion.
_REST = 1 - WEIGHTS_LAB["structure"]
WEIGHTS_OTHER = {name: WEIGHTS_LAB[name] / _REST for name in ("density", "words", "noise")}

GREEN_FROM = 80
YELLOW_FROM = 60
# OCR of photos and screens can drop decimals that no text signal sees, so an
# image is never green; documents that are mostly image stay yellow (OS-03b).
IMAGE_MAX = GREEN_FROM - 1

COLOURS = ("green", "yellow", "red", "unscored")
COLOUR_RANK = {"red": 0, "yellow": 1, "green": 2}
SCOPES = ("medical", "quotations", "other", "unowned")
KINDS = ("lab", "imaging", "monitoring", "summary", "other")
SOURCES = ("born_digital", "scan", "image", "other_format")
CHANGES = ("improved", "same", "worse", "not_comparable")
REASONS = ("density", "words", "noise_symbols", "noise_split", "noise_confusion", "structure", "text_layer",
           "image", "image_only")
SIGNALS = ("density", "words", "noise", "structure", "text_layer")
# AI reading state from the Sprint 024 tags; accepting is an owner action, not
# a state. When a document carries several AI tags, the first in this order wins.
AI_STATES = ("requested", "proposed", "rejected", "read", "failed")
AI_STATE_ORDER = ("failed", "proposed", "rejected", "requested", "read")
# Grafana groups monitoring apart from the source formats (OS-24).
FORMATS = SOURCES + ("monitoring",)
SCORE_BANDS = tuple(str(low) for low in range(0, 101, 5))
NOISE_PARTS = ("symbols", "split", "confusion")

# Tie order of OS-03a: the first in this list wins a tie.
REASON_TIE_ORDER = ("text_layer", "structure", "words", "density", "noise")

# Characters that are ordinary in reports and quotations; any other symbol or
# punctuation character counts as noise.
ORDINARY_SYMBOLS = set(".,;:()[]{}%/\\-+<>=≤≥±–—_'\"«»“”‘’´`°ºª#*&@$€£¥!?¿¡·•|~^µ×÷²³½¼¾")

# Units and codes that legitimately mix letters and digits. Scope term lists
# add their own (for example analyte codes); these are generic.
GENERIC_CODES = {
    "m2", "m3", "cm2", "cm3", "mm2", "mm3", "km2", "dm3", "co2", "o2", "h2o", "h2",
    "b1", "b2", "b6", "b9", "b12", "d2", "d3", "k2", "t3", "t4", "a1", "a4", "a3",
    "1er", "2do", "3er", "4to", "1st", "2nd", "3rd", "4th", "20ft", "40ft", "40hc", "45hc",
    "mp3", "mp4", "pdf2", "x2", "x3", "2x", "3x", "4x",
}

LETTER_RUN = re.compile(r"[^\W\d_]+")
TOKEN = re.compile(r"\S+")
NUMBER = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")
RANGE = re.compile(
    r"\d+(?:[.,]\d+)?\s*[-–]\s*\d+(?:[.,]\d+)?"
    r"|[<>≤≥]\s*=?\s*\d+(?:[.,]\d+)?"
    r"|\bhasta\s+\d+(?:[.,]\d+)?",
)
# Three or more single letters in a row: "G l u c o s a".
SPLIT_RUN = re.compile(r"(?<!\S)(?:[^\W\d_][ \t]){2,}[^\W\d_](?!\S)")
# A number with letters that look like digits inside it: "1O0", "l00", "2,O".
NUMBER_CONFUSION = re.compile(r"^(?=.*\d)(?=.*[OoIl])[\dOoIl]+(?:[.,][\dOoIl]+)*$")
# A word with a 0 or 1 between letters: "creatin1na", "c0lesterol".
WORD_CONFUSION = re.compile(r"[^\W\d_][01][^\W\d_]")


def fold(text):
    """Lower case without accents: CLINICA matches clínica (OS-02)."""
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return unicodedata.normalize("NFC", "".join(c for c in decomposed if not unicodedata.combining(c)))


# --- Term lists ----------------------------------------------------------------

TERM_CLASSES = ("analyte", "unit", "other")


@dataclass
class Lexicon:
    analytes: list = field(default_factory=list)   # folded terms, may hold spaces
    units: list = field(default_factory=list)
    words: set = field(default_factory=set)        # folded single words of every term
    codes: set = field(default_factory=set)        # folded terms that mix letters and digits

    def add(self, term_class, term):
        folded = fold(term.strip())
        if not folded:
            return
        if term_class == "analyte":
            self.analytes.append(folded)
        elif term_class == "unit":
            self.units.append(folded)
        for word in LETTER_RUN.findall(folded):
            self.words.add(word)
        for token in folded.split():
            if re.search(r"\d", token) and re.search(r"[^\W\d_]", token):
                self.codes.add(token)

    @property
    def empty(self):
        return not (self.analytes or self.units or self.words)


def parse_lexicon(lines):
    """Parse a private term list: 'class<TAB>term' per line, # for comments."""
    lexicon = Lexicon()
    for number, raw in enumerate(lines, 1):
        line = raw.rstrip("\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        term_class, separator, term = line.partition("\t")
        term_class = term_class.strip().lower()
        if not separator or term_class not in TERM_CLASSES or not term.strip():
            raise ConfigError(f"term list line {number}: expected 'analyte|unit|other<TAB>term'")
        lexicon.add(term_class, term)
    return lexicon


def term_pattern(terms):
    """One regex that finds any of the folded terms as whole words."""
    if not terms:
        return None
    alternatives = sorted({re.escape(t) for t in terms}, key=len, reverse=True)
    return re.compile(r"(?<![^\W_])(?:" + "|".join(alternatives) + r")(?![^\W_])")


# --- Signals (OS-02) -------------------------------------------------------------


@dataclass
class Signals:
    density: float = 0.0
    words: float = 0.0
    noise: float = 0.0
    noise_parts: dict = field(default_factory=lambda: dict.fromkeys(NOISE_PARTS, 0.0))
    structure: float = None      # lab only
    text_layer: float = None     # born_digital only
    raw: dict = field(default_factory=dict)


def non_space(text):
    return sum(1 for c in text if not c.isspace())


def density_signal(text, pages):
    pages = pages if isinstance(pages, int) and pages > 0 else 1
    raw = non_space(text) / pages
    return min(1.0, raw / DENSITY_FULL), raw


def candidate_words(text):
    """Folded words of three or more letters."""
    return [fold(w) for w in LETTER_RUN.findall(text) if len(w) >= 3]


def words_signal(text, known, lexicon=None):
    words = candidate_words(text)
    if not words:
        return 0.0, 0.0
    extra = lexicon.words if lexicon else set()
    recognized = sum(1 for w in words if w in known or w in extra)
    raw = recognized / len(words)
    return min(1.0, raw / WORDS_FULL), raw


def is_symbol_noise(char):
    if char.isspace() or char.isalnum() or char in ORDINARY_SYMBOLS:
        return False
    category = unicodedata.category(char)
    return category[0] in "SPC" or char == "�"


def noise_signal(text, lexicon=None):
    """Share of non-space characters affected by each kind of noise."""
    total = non_space(text)
    if total == 0:
        return 0.0, dict.fromkeys(NOISE_PARTS, 0.0)
    symbols = sum(1 for c in text if is_symbol_noise(c))
    split = sum(non_space(m.group(0)) for m in SPLIT_RUN.finditer(text))
    codes = GENERIC_CODES | (lexicon.codes if lexicon else set())
    confusion = 0
    for token in TOKEN.findall(text):
        core = token.strip(".,;:()[]{}\"'«»“”")
        if not core or fold(core) in codes:
            continue
        if NUMBER_CONFUSION.match(core) or WORD_CONFUSION.search(core):
            confusion += len(core)
    parts = {"symbols": symbols / total, "split": split / total, "confusion": confusion / total}
    raw = sum(parts.values())
    return min(1.0, raw / NOISE_FULL), parts


def structure_signal(text, lexicon):
    """Complete analyte lines over analyte lines; 0 without analyte lines."""
    analytes = term_pattern(lexicon.analytes) if lexicon else None
    units = term_pattern(lexicon.units) if lexicon else None
    if analytes is None:
        return 0.0, (0, 0)
    lines = complete = 0
    for line in text.splitlines():
        folded = fold(line)
        if not analytes.search(folded):
            continue
        lines += 1
        has_range = bool(RANGE.search(folded))
        without_range = RANGE.sub(" ", folded)
        has_number = bool(NUMBER.search(without_range))
        has_unit = bool(units and units.search(folded))
        if has_number and has_unit and has_range:
            complete += 1
    return (complete / lines if lines else 0.0), (complete, lines)


def trigrams(text):
    text = " ".join(text.casefold().split())
    return Counter(text[i:i + 3] for i in range(max(0, len(text) - 2)))


def text_layer_similarity(content, layer):
    """Share of the PDF text layer found in the content: character trigram containment.

    Both texts are compared after collapsing whitespace and ignoring case. The
    measure is how many of the layer's character trigrams also appear in the
    content, so a scan whose OCR adds text to a small text layer is not
    penalized, while content that lost or garbled the layer's own text is.
    Linear in the text length, unlike an edit distance.
    """
    a, b = trigrams(content), trigrams(layer)
    total = sum(b.values())
    if total == 0:
        return 1.0
    return sum((a & b).values()) / total


# --- Score, colour and reason (OS-03 to OS-05) --------------------------------------


@dataclass
class Result:
    score: int = None            # None when unscored
    colour: str = "unscored"
    reason: str = ""
    points: dict = field(default_factory=dict)
    signals: Signals = None


def round_half_up(value):
    return int(math.floor(value + 0.5))


def colour_for(score):
    if score is None:
        return "unscored"
    if score >= GREEN_FROM:
        return "green"
    if score >= YELLOW_FROM:
        return "yellow"
    return "red"


def score_document(content, pages, kind, source, known, lexicon=None, text_layer=None, image_only=False):
    """Score one document. text_layer is the PDF's own text for born_digital."""
    if image_only and (not content or not content.strip()):
        return image_only_result(Result(score=0, signals=Signals()))
    if not content or not content.strip():
        # Empty content: 0, red, density, whatever the kind and source (OS-02).
        return Result(score=0, colour="red", reason="density",
                      points={"density": 100.0}, signals=Signals())

    signals = Signals()
    signals.density, signals.raw["density"] = density_signal(content, pages)
    signals.words, signals.raw["words"] = words_signal(content, known, lexicon)
    signals.noise, signals.noise_parts = noise_signal(content, lexicon)
    if kind == "lab":
        signals.structure, signals.raw["structure"] = structure_signal(content, lexicon)
    if source == "born_digital" and text_layer is not None:
        signals.text_layer = text_layer_similarity(content, text_layer)
    result = combine(signals, kind, source)
    return image_only_result(result) if image_only else result


def combine(signals, kind, source=None):
    """Score, colour and reason from the signals (OS-03 to OS-05)."""
    if signals.text_layer is not None:
        # A born-digital PDF is scored by how much of its own text Paperless
        # holds: that text is the document, so the other signals add nothing.
        points = {"text_layer": 100 * (1 - signals.text_layer)}
    else:
        weights = WEIGHTS_LAB if kind == "lab" else WEIGHTS_OTHER
        points = {
            "density": weights["density"] * 100 * (1 - signals.density),
            "words": weights["words"] * 100 * (1 - signals.words),
            "noise": weights["noise"] * 100 * signals.noise,
        }
        if kind == "lab":
            points["structure"] = weights["structure"] * 100 * (1 - (signals.structure or 0.0))
    rounded = round_half_up(100 - sum(points.values()))
    if source == "image" and rounded > IMAGE_MAX:
        points["image"] = rounded - IMAGE_MAX
        rounded = IMAGE_MAX
        reason = "image"
    else:
        # A document that lost no whole point has nothing to explain (OS-05).
        reason = "" if rounded >= 100 else pick_reason(points, signals.noise_parts)
    return Result(score=rounded, colour=colour_for(rounded), reason=reason,
                  points=points, signals=signals)


def image_only_result(result):
    """Documents the owner lists as mostly image stay yellow, reason image_only (OS-03b)."""
    score = min(max(result.score or 0, YELLOW_FROM), IMAGE_MAX)
    return Result(score=score, colour=colour_for(score), reason="image_only",
                  points=result.points, signals=result.signals)


def pick_reason(points, noise_parts):
    best = max(REASON_TIE_ORDER, key=lambda name: (round(points.get(name, 0.0), 9),
                                                    -REASON_TIE_ORDER.index(name)))
    if best != "noise":
        return best
    part = max(NOISE_PARTS, key=lambda name: (noise_parts.get(name, 0.0), -NOISE_PARTS.index(name)))
    return f"noise_{part}"


# --- Baseline and change (OS-17 to OS-19) ----------------------------------------------


def change_for(baseline, colour):
    if not baseline or colour == "unscored" or baseline.get("version") != SCORE_VERSION:
        return "not_comparable"
    before, after = COLOUR_RANK[baseline["colour"]], COLOUR_RANK[colour]
    return "improved" if after > before else "worse" if after < before else "same"


def update_baselines(baselines, scored, now):
    """Add a baseline for documents scored for the first time; never overwrite."""
    added = 0
    for document_id, result in scored.items():
        key = str(document_id)
        if key in baselines or result.score is None:
            continue
        baselines[key] = {"score": result.score, "colour": result.colour,
                          "version": SCORE_VERSION, "at": now, "set_by": "first run"}
        added += 1
    return added


# --- Metrics (OS-23, OS-24) ------------------------------------------------------------

METRIC_PREFIX = "homelab07_paperless_ocr_score_"
ALLOWED_LABELS = {
    "document_id": None,   # numeric, checked separately
    "scope": set(SCOPES),
    "kind": set(KINDS),
    "series": {"baseline", "current"},
    "colour": set(COLOURS),
    "change": set(CHANGES),
    "reason": set(REASONS),
    "signal": set(SIGNALS),
    "format": set(FORMATS),
    "band": set(SCORE_BANDS),
    "ai_state": set(AI_STATES),
}
METRIC_LINE = re.compile(r"^(?P<name>[a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{(?P<labels>[^}]*)\})? -?[0-9]+(?:\.[0-9]+)?$")
LABEL = re.compile(r'^(?P<key>[a-z_]+)="(?P<value>[^"\\]*)"$')


class LabelError(ValueError):
    pass


def validate_metrics(text):
    """Fail on any label or value outside the OS-23 contract."""
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        match = METRIC_LINE.match(line)
        if not match or not match.group("name").startswith(METRIC_PREFIX):
            raise LabelError(f"unexpected metric line: {line.split('{')[0][:80]}")
        labels = match.group("labels")
        if not labels:
            continue
        keys = []
        for pair in labels.split(","):
            label = LABEL.match(pair)
            if not label:
                raise LabelError("malformed label")
            key, value = label.group("key"), label.group("value")
            keys.append(key)
            if key not in ALLOWED_LABELS:
                raise LabelError(f"label {key!r} is not allowed")
            if key == "document_id":
                if not value.isdigit():
                    raise LabelError("document_id must be numeric")
            elif value not in ALLOWED_LABELS[key]:
                raise LabelError(f"value of {key!r} is not allowed")
        if "document_id" in keys and not match.group("name").startswith(METRIC_PREFIX + "document_"):
            raise LabelError("document_id is only allowed on per-document metrics")


def format_for(kind, source):
    return "monitoring" if kind == "monitoring" else source


def band_for(score):
    return str(min(100, score // 5 * 5))


def signal_values(signals):
    """Signals on a 0-100 scale where 100 is best; absent signals are left out."""
    values = {"density": signals.density, "words": signals.words, "noise": 1 - signals.noise,
              "structure": signals.structure, "text_layer": signals.text_layer}
    return [(name, round_half_up(100 * values[name])) for name in SIGNALS if values[name] is not None]


def ai_state_for(tags, ai_tag_map):
    """AI state from a document's tag numbers (Sprint 024, AR-10); "none" without AI tags."""
    present = {ai_tag_map[t] for t in tags or [] if t in ai_tag_map}
    return next((state for state in AI_STATE_ORDER if state in present), "none")


def render_metrics(documents, results, baselines, changes, ai_states=None):
    """documents: id -> (scope, kind, source). Counts for every scope, so zeros show.

    ai_states: id -> AI state; documents with a state other than "none" are
    published like documents to act on, with the ai_state label (AR-10).
    """
    ai_states = ai_states or {}
    lines = []

    def metric(name, help_text, samples):
        lines.append(f"# HELP {METRIC_PREFIX}{name} {help_text}")
        lines.append(f"# TYPE {METRIC_PREFIX}{name} gauge")
        for labels, value in samples:
            rendered = ",".join(f'{k}="{v}"' for k, v in labels)
            lines.append(f"{METRIC_PREFIX}{name}{{{rendered}}} {value}" if rendered
                         else f"{METRIC_PREFIX}{name} {value}")

    by_colour = Counter()
    by_change = Counter()
    by_reason = Counter()
    by_format = Counter()
    by_band = Counter()
    for document_id, (scope, kind, source) in documents.items():
        result = results[document_id]
        baseline = baselines.get(str(document_id))
        by_colour[(scope, "current", result.colour)] += 1
        by_colour[(scope, "baseline", baseline["colour"] if baseline else "unscored")] += 1
        by_change[(scope, changes[document_id])] += 1
        if result.colour in ("yellow", "red"):
            by_reason[(scope, result.reason)] += 1
        by_format[(scope, format_for(kind, source), result.colour)] += 1
        if result.score is not None:
            by_band[(scope, band_for(result.score))] += 1

    metric("version", "Version of the reading score weights and cut-offs.", [((), SCORE_VERSION)])
    metric("documents", "Documents per scope, series and colour.",
           [((("scope", s), ("series", series), ("colour", c)), by_colour[(s, series, c)])
            for s in SCOPES for series in ("baseline", "current") for c in COLOURS])
    metric("change_documents", "Documents per scope and change against the baseline.",
           [((("scope", s), ("change", c)), by_change[(s, c)]) for s in SCOPES for c in CHANGES])
    metric("reason_documents", "Yellow and red documents per scope and reason.",
           [((("scope", s), ("reason", r)), by_reason[(s, r)]) for s in SCOPES for r in REASONS])
    metric("format_documents", "Current documents per scope, format and colour.",
           [((("scope", s), ("format", f), ("colour", c)), by_format[(s, f, c)])
            for s in SCOPES for f in FORMATS for c in COLOURS])
    metric("score_band_documents", "Scored documents per scope and 5-point band of the current score.",
           [((("scope", s), ("band", b)), by_band[(s, b)]) for s in SCOPES for b in SCORE_BANDS])

    scores, info, signal_samples = [], [], []
    for document_id in sorted(documents):
        scope, kind, _source = documents[document_id]
        result, change = results[document_id], changes[document_id]
        ai_state = ai_states.get(document_id, "none")
        if result.colour not in ("yellow", "red") and change not in ("improved", "worse") and ai_state == "none":
            continue
        base = (("document_id", str(document_id)), ("scope", scope), ("kind", kind))
        baseline = baselines.get(str(document_id))
        if result.score is not None:
            scores.append((base + (("series", "current"),), result.score))
        if result.signals is not None:
            signal_samples += [(base + (("signal", name),), value)
                               for name, value in signal_values(result.signals)]
        if baseline:
            scores.append((base + (("series", "baseline"),), baseline["score"]))
        labels = base + (("colour", result.colour), ("change", change))
        if result.reason:
            labels += (("reason", result.reason),)
        if ai_state != "none":
            labels += (("ai_state", ai_state),)
        info.append((labels, 1))
    metric("document_score", "Score of a document to act on, current and baseline.", scores)
    metric("document_info", "Colour, change, reason and AI state of a document to act on.", info)
    metric("document_signal", "Signals of a document to act on, 0 to 100, where 100 is best.",
           signal_samples)

    text = "\n".join(lines) + "\n"
    validate_metrics(text)
    return text


# --- Configuration ---------------------------------------------------------------------


class ConfigError(Exception):
    pass


def json_map(name, values, required=True):
    raw = os.environ.get(name, "").strip()
    if not raw:
        if not required:
            return {}
        raise ConfigError(f"{name} is required")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ConfigError(f"{name} is not valid JSON") from error
    if not isinstance(data, dict):
        raise ConfigError(f"{name} must be a JSON object")
    result = {}
    for key, value in data.items():
        if not str(key).isdigit() or value not in values:
            raise ConfigError(f"{name}: keys must be numeric IDs and values one of {', '.join(values)}")
        result[int(key)] = value
    return result


def config_root():
    return os.environ.get("OCR_SCORE_CONFIG", "/config")


def load_lexicons():
    """Term lists per scope; medical and quotations are required (OS-06)."""
    lexicons = {}
    for scope in ("medical", "quotations"):
        path = os.path.join(config_root(), f"lexicon-{scope}.tsv")
        try:
            with open(path, encoding="utf-8") as handle:
                lexicon = parse_lexicon(handle)
        except FileNotFoundError as error:
            raise ConfigError(f"term list for {scope} is missing") from error
        if lexicon.empty:
            raise ConfigError(f"term list for {scope} is empty")
        lexicons[scope] = lexicon
    return lexicons


def load_id_list(name):
    path = os.path.join(config_root(), name)
    try:
        with open(path, encoding="utf-8") as handle:
            lines = [line.split("#")[0].strip() for line in handle]
    except FileNotFoundError:
        return set()
    if any(line and not line.isdigit() for line in lines):
        raise ConfigError(f"{name} must hold one numeric document ID per line")
    return {int(line) for line in lines if line}


def load_verified_sample():
    return load_id_list("verified-sample.txt")


def load_image_only():
    return load_id_list("image-only.txt")


def load_known_words(candidates):
    """The subset of candidate words found in the general word list.

    The list is streamed once, so memory follows the documents' vocabulary,
    not the size of the dictionaries.
    """
    path = os.environ.get("OCR_SCORE_WORDS", "/usr/share/ocr-score/words.txt")
    known = set()
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                word = line.rstrip("\n")
                if word in candidates:
                    known.add(word)
    except FileNotFoundError as error:
        raise ConfigError("general word list is missing from the image") from error
    return known


# --- Paperless API ---------------------------------------------------------------------

API_VERSION = "10"


class ApiError(Exception):
    """status is the HTTP status, or None when Paperless could not be reached."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


@contextmanager
def connection_errors():
    """Report a connection lost while a response is read as unreachable."""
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

    def post(self, path, body):
        return self.request("POST", path, body)

    def all_results(self, path, **query):
        page = 1
        while True:
            data = self.get(path, page=page, page_size=100, **query)
            yield from data.get("results", [])
            if not data.get("next"):
                return
            page += 1

    def download_original(self, document_id, destination, limit):
        with self._open("GET", f"/api/documents/{document_id}/download/?original=true",
                        accept="*/*") as response, connection_errors():
            size = 0
            with open(destination, "wb") as handle:
                while chunk := response.read(1 << 16):
                    size += len(chunk)
                    if size > limit:
                        raise ApiError("original file exceeds OCR_SCORE_MAX_ORIGINAL_BYTES", 413)
                    handle.write(chunk)


def paperless_url():
    return os.environ.get("PAPERLESS_URL", "http://homelab07-paperless-ngx:8000")


# --- Scoring run -----------------------------------------------------------------------

DOCUMENT_FIELDS = "id,title,owner,document_type,tags,content,page_count,mime_type"


def log(message):
    print(message, flush=True)


def source_for(mime_type, layer):
    if mime_type == "application/pdf":
        return "born_digital" if layer is not None and non_space(layer) >= 20 else "scan"
    if (mime_type or "").startswith("image/"):
        return "image"
    return "other_format"


def pdf_text_layer(path):
    """The PDF's own text layer, or None when pdftotext cannot read it."""
    try:
        completed = subprocess.run(["pdftotext", "-q", "-enc", "UTF-8", path, "-"],
                                   capture_output=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.decode("utf-8", errors="replace")


def kind_for(document, kind_map, kind_tag_map):
    """Kind from a category tag first, then from the document type (OS-01).

    When tags of several kinds are present, the order of KINDS decides.
    """
    tagged = {kind_tag_map[t] for t in document.get("tags") or [] if t in kind_tag_map}
    for kind in KINDS:
        if kind in tagged:
            return kind
    return kind_map.get(document.get("document_type"), "other")


def scope_for(owner, scope_map):
    if owner is None:
        return "unowned"
    return scope_map.get(owner, "other")


@dataclass
class Row:
    document_id: int
    title: str
    scope: str
    kind: str
    source: str
    result: Result
    change: str = "not_comparable"
    ai_state: str = "none"


def score_all(api, scope_map, kind_map, kind_tag_map, lexicons, workdir, max_original, image_only=frozenset(),
              ai_tag_map=None):
    """Read every visible document and score it. Returns rows by document ID."""
    documents = list(api.all_results("/api/documents/", fields=DOCUMENT_FIELDS, ordering="id"))
    vocabulary = set()
    for document in documents:
        vocabulary.update(candidate_words(document.get("content") or ""))
    known = load_known_words(vocabulary)
    del vocabulary

    rows = {}
    for document in documents:
        document_id = document["id"]
        scope = scope_for(document.get("owner"), scope_map)
        kind = kind_for(document, kind_map, kind_tag_map)
        content = document.get("content")
        mime_type = document.get("mime_type") or ""
        layer, source, readable = None, "other_format", content is not None
        if mime_type == "application/pdf":
            path = os.path.join(workdir, f"{document_id}.pdf")
            try:
                api.download_original(document_id, path, max_original)
                layer = pdf_text_layer(path)
            except ApiError as error:
                # One unreadable original is unscored; losing Paperless fails the run.
                if error.status is None or error.status >= 500:
                    raise
                readable = False
            finally:
                if os.path.exists(path):
                    os.unlink(path)
        source = source_for(mime_type, layer)
        if not readable:
            result = Result()
        else:
            result = score_document(content, document.get("page_count"), kind, source, known,
                                    lexicons.get(scope), layer if source == "born_digital" else None,
                                    document_id in image_only)
        rows[document_id] = Row(document_id, document.get("title") or "", scope, kind, source, result,
                                ai_state=ai_state_for(document.get("tags"), ai_tag_map or {}))
        document["content"] = None
        layer = None
    return rows


# --- Private report (OS-20 to OS-22) -------------------------------------------------------

REPORT_PREFIX = "ocr-score-"
REPORTS_KEPT = 30


def report_sort_key(row):
    score = row.result.score
    return (-1 if score is None else score, row.document_id)


def write_report(root, rows, baselines, verified, stamp):
    path = os.path.join(root, "reports", f"{REPORT_PREFIX}{stamp}.csv")
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["document_id", "title", "scope", "kind", "source",
                         "baseline_score", "baseline_colour", "baseline_version",
                         "current_score", "current_colour", "score_version", "change",
                         "reason", "verified", "density", "words",
                         "noise_symbols", "noise_split", "noise_confusion", "structure", "text_layer"])
        for row in sorted(rows.values(), key=report_sort_key):
            baseline = baselines.get(str(row.document_id)) or {}
            signals = row.result.signals
            parts = signals.noise_parts if signals else {}

            def number(value):
                return "" if value is None else f"{value:.3f}"
            writer.writerow([
                row.document_id, row.title, row.scope, row.kind, row.source,
                baseline.get("score", ""), baseline.get("colour", ""), baseline.get("version", ""),
                "" if row.result.score is None else row.result.score, row.result.colour,
                "" if row.result.score is None else SCORE_VERSION, row.change, row.result.reason, "yes" if row.document_id in verified else "",
                number(signals.density if signals else None), number(signals.words if signals else None),
                number(parts.get("symbols")), number(parts.get("split")), number(parts.get("confusion")),
                number(signals.structure if signals else None), number(signals.text_layer if signals else None),
            ])
    os.replace(temporary, path)
    reports = sorted(name for name in os.listdir(os.path.dirname(path))
                     if name.startswith(REPORT_PREFIX) and name.endswith(".csv"))
    for name in reports[:-REPORTS_KEPT]:
        os.unlink(os.path.join(os.path.dirname(path), name))
    return path


def baselines_path(root):
    return os.path.join(root, "baselines.json")


def read_baselines(root):
    try:
        with open(baselines_path(root), encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ConfigError("baselines.json is not a JSON object")
    return data


def write_json_atomic(path, data):
    temporary = f"{path}.tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, path)


def write_text_atomic(directory, name, text, mode=0o644):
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


METRICS_FILE = "paperless_ocr_score_documents.prom"
STATUS_FILE = "paperless_ocr_score.prom"


def report_root():
    return os.environ.get("OCR_SCORE_REPORTS", "/reports")


def metrics_root():
    return os.environ.get("OCR_SCORE_METRICS", "/metrics")


@contextmanager
def exclusive():
    """One writer of reports and baselines: the watcher or a manual command."""
    with open(os.path.join(report_root(), ".lock"), "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def score_documents():
    started = time.time()
    scope_map = json_map("OCR_SCORE_SCOPE_MAP", ("medical", "quotations", "other"))
    kind_map = json_map("OCR_SCORE_KIND_MAP", KINDS)
    kind_tag_map = json_map("OCR_SCORE_KIND_TAG_MAP", KINDS, required=False)
    ai_tag_map = json_map("OCR_SCORE_AI_TAG_MAP", AI_STATES, required=False)
    lexicons = load_lexicons()
    verified = load_verified_sample()
    image_only = load_image_only()
    token = os.environ.get("PAPERLESS_OCR_SCORE_TOKEN", "")
    if not token:
        raise ConfigError("PAPERLESS_OCR_SCORE_TOKEN is required")
    baselines = read_baselines(report_root())

    api = Paperless(paperless_url(), token)
    workdir = os.environ.get("OCR_SCORE_TMP", "/tmp")
    max_original = int(os.environ.get("OCR_SCORE_MAX_ORIGINAL_BYTES", str(100 << 20)))
    rows = score_all(api, scope_map, kind_map, kind_tag_map, lexicons, workdir, max_original, image_only,
                     ai_tag_map)

    # Change is measured against the baseline as it was before this run.
    for row in rows.values():
        row.change = change_for(baselines.get(str(row.document_id)), row.result.colour)
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    added = update_baselines(baselines, {r.document_id: r.result for r in rows.values()}, now)
    for row in rows.values():
        if baselines.get(str(row.document_id), {}).get("at") == now:
            row.change = "same"

    metrics = render_metrics({r.document_id: (r.scope, r.kind, r.source) for r in rows.values()},
                             {r.document_id: r.result for r in rows.values()}, baselines,
                             {r.document_id: r.change for r in rows.values()},
                             {r.document_id: r.ai_state for r in rows.values()})
    # Everything is computed before the first write: a failure leaves the last
    # report, the baselines and the metrics untouched (OS-16).
    write_json_atomic(baselines_path(report_root()), baselines)
    report = write_report(report_root(), rows, baselines, verified, now.replace(":", "").replace("-", ""))
    write_text_atomic(metrics_root(), METRICS_FILE, metrics)

    colours = Counter(r.result.colour for r in rows.values())
    log(f"Scored {len(rows) - colours['unscored']} documents, {colours['unscored']} unscored "
        f"(green {colours['green']}, yellow {colours['yellow']}, red {colours['red']}); "
        f"{added} new baselines; score version {SCORE_VERSION}; "
        f"report {os.path.basename(report)}; {time.time() - started:.0f} s")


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
        write_text_atomic(metrics_root(), STATUS_FILE, "\n".join(lines) + "\n")
    except OSError as error:
        # Publishing never fails the run; the staleness alert reports the gap.
        log(f"WARNING: batch status not published: {type(error).__name__}")


def describe_failure(error):
    """(exit status, message) of a failed run; never content or a traceback."""
    if isinstance(error, ConfigError):
        return 3, f"Configuration error: {error}"
    if isinstance(error, ApiError):
        return 75, f"Paperless error: {error}"
    if isinstance(error, LabelError):
        return 4, f"Metric label check failed (OS-23): {error}"
    return 1, f"Unexpected error: {type(error).__name__}"


def command_score():
    """One run; its status is published whether it succeeds or fails (OS-16)."""
    with exclusive():
        started = time.time()
        try:
            score_documents()
        except Exception as error:
            status, message = describe_failure(error)
            log(message)
            publish_status(False, started)
            return status
        publish_status(True, started)
        return 0


# --- Watcher (OS-14) -------------------------------------------------------------------

HEARTBEAT_SECONDS = 60


def seconds(name, default, minimum=1):
    raw = os.environ.get(name, "").strip() or str(default)
    if not raw.isdigit() or int(raw) < minimum:
        raise ConfigError(f"{name} must be a whole number of seconds, at least {minimum}")
    return int(raw)


def heartbeat():
    with open(os.path.join(os.environ.get("OCR_SCORE_TMP", "/tmp"), "heartbeat"), "w") as handle:
        handle.write(str(int(time.time())))


def pause(duration):
    """Sleep while keeping the container health check fresh."""
    deadline = time.monotonic() + duration
    while (left := deadline - time.monotonic()) > 0:
        heartbeat()
        time.sleep(min(left, HEARTBEAT_SECONDS))
    heartbeat()


def documents_state(api):
    """What changes when a document is added, deleted or edited: count and last change."""
    data = api.get("/api/documents/", ordering="-modified", page_size=1, fields="id,modified")
    latest = data.get("results") or [{}]
    return data.get("count"), latest[0].get("id"), latest[0].get("modified")


def wait_settled(api, state, settle, limit):
    """Wait until the documents stop changing, so an upload is not scored halfway."""
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        pause(settle)
        current = documents_state(api)
        if current == state:
            return
        state = current


def wait_ready(api, limit, retry):
    """After a NAS start or a backup, give Paperless time before a run counts as failed."""
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        try:
            documents_state(api)
            return
        except ApiError as error:
            if error.status is not None and error.status < 500:
                return  # a refused token does not fix itself: let the run report it
        pause(retry)


def command_watch():
    poll = seconds("OCR_SCORE_POLL_SECONDS", 3600)
    settle = seconds("OCR_SCORE_SETTLE_SECONDS", 120)
    retry = seconds("OCR_SCORE_RETRY_SECONDS", 600)
    daily = seconds("OCR_SCORE_MAX_AGE_SECONDS", 86400)
    startup = seconds("OCR_SCORE_STARTUP_WAIT", 600)
    api = Paperless(paperless_url(), os.environ.get("PAPERLESS_OCR_SCORE_TOKEN", ""))

    heartbeat()
    wait_ready(api, startup, 10)
    scored_state, last_success = None, None
    while True:
        heartbeat()
        try:
            # Read before the run: a change during it is seen by the next check.
            state = documents_state(api)
        except ApiError:
            state = None
        if command_score() == 0:
            scored_state, last_success = state, time.monotonic()
        else:
            log(f"Next attempt in {retry} seconds.")
            pause(retry)
            continue

        while True:
            left = daily - (time.monotonic() - last_success)
            if left <= 0:
                log("Daily run.")
                break
            pause(min(poll, left))
            try:
                state = documents_state(api)
                if state != scored_state:
                    log("Paperless documents changed; scoring once they settle.")
                    wait_settled(api, state, settle, poll)
                    break
            except ApiError as error:
                # Only a due run reports a failure; the next check tries again.
                log(f"Check skipped: {error}")


def command_baseline_reset(arguments):
    """Set the baseline of the given documents again from the last report."""
    if len(arguments) < 2:
        raise ConfigError("usage: baseline-reset <operator> <document-id>...")
    operator, ids = arguments[0], arguments[1:]
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", operator) or not all(i.isdigit() for i in ids):
        raise ConfigError("operator must be a user name and document IDs numeric")
    with exclusive():
        return reset_baselines(operator, ids)


def reset_baselines(operator, ids):
    root = report_root()
    baselines = read_baselines(root)
    reports_dir = os.path.join(root, "reports")
    reports = sorted(n for n in os.listdir(reports_dir) if n.startswith(REPORT_PREFIX) and n.endswith(".csv")) \
        if os.path.isdir(reports_dir) else []
    if not reports:
        raise ConfigError("no report yet: run score first")
    with open(os.path.join(reports_dir, reports[-1]), encoding="utf-8", newline="") as handle:
        current = {row["document_id"]: row for row in csv.DictReader(handle)}
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for document_id in ids:
        row = current.get(document_id)
        if not row or not row["current_score"]:
            raise ConfigError(f"document {document_id} has no current score in the last report")
        baselines[document_id] = {"score": int(row["current_score"]), "colour": row["current_colour"],
                                  "version": SCORE_VERSION, "at": now, "set_by": f"reset by {operator}"}
    write_json_atomic(baselines_path(root), baselines)
    log(f"Baseline set again for {len(ids)} documents by {operator} at {now}; "
        "the change shows from the next run.")
    return 0


# --- Access (OS-10, OS-11) -----------------------------------------------------------------

ACCOUNT_PERMISSIONS = ["view_document"]
WORKFLOW_NAME = "OCR score: view on every document"
TRIGGER_DOCUMENT_ADDED = 2
ACTION_ASSIGNMENT = 1
ALL_SOURCES = [1, 2, 3, 4]  # consume folder, API upload, mail, web UI


def workflow_ok(workflow, account_id):
    triggers, actions = workflow.get("triggers") or [], workflow.get("actions") or []
    trigger_ok = (len(triggers) == 1 and triggers[0].get("type") == TRIGGER_DOCUMENT_ADDED
                  and sorted(triggers[0].get("sources") or []) == ALL_SOURCES
                  and not triggers[0].get("filter_has_tags")
                  and not triggers[0].get("filter_filename")
                  and not triggers[0].get("filter_path"))
    action = actions[0] if len(actions) == 1 else {}
    assigned = {k: v for k, v in action.items()
                if k.startswith("assign_") and v not in (None, "", [], {}, False)}
    return (bool(workflow.get("enabled")) and trigger_ok and action.get("type") == ACTION_ASSIGNMENT
            and assigned == {"assign_view_users": [account_id]})


def command_access_init():
    username = os.environ.get("OCR_SCORE_USERNAME", "").strip()
    if not username:
        raise ConfigError("OCR_SCORE_USERNAME is required")
    os.environ.pop("PAPERLESS_OCR_SCORE_TOKEN", None)
    prompt = "Temporary Paperless administrator token: "
    token = getpass.getpass(prompt) if sys.stdin.isatty() else sys.stdin.readline().strip()
    if not token:
        raise ConfigError("An administrator token is required on stdin")
    api = Paperless(paperless_url(), token)

    # Everything is verified before the first write.
    account = next((u for u in api.all_results("/api/users/") if u.get("username") == username), None)
    workflow = next((w for w in api.all_results("/api/workflows/") if w.get("name") == WORKFLOW_NAME), None)
    if workflow and not (account and workflow_ok(workflow, account["id"])):
        raise ConfigError(f"Workflow {WORKFLOW_NAME!r} differs from the Sprint 023 contract; "
                          "delete it in Paperless and run access-init again")

    reach = {"is_staff": False, "is_superuser": False, "groups": [], "user_permissions": ACCOUNT_PERMISSIONS}
    if account:
        api.request("PATCH", f"/api/users/{account['id']}/", reach)
        log("reconciled the scoring account: view_document only, no group, not staff")
    else:
        account = api.post("/api/users/", {"username": username, "is_active": True,
                                           # Random and never stored: the account uses a token only.
                                           "password": secrets.token_urlsafe(48), **reach})
        log("created the scoring account; create its token in /admin/ → Auth tokens")
    account_id = account["id"]

    missing = [d["id"] for d in api.all_results("/api/documents/", full_perms="true", fields="id,permissions")
               if account_id not in ((d.get("permissions") or {}).get("view") or {}).get("users", [])]
    for start in range(0, len(missing), 100):
        api.post("/api/documents/bulk_edit/", {
            "documents": missing[start:start + 100],
            "method": "set_permissions",
            "parameters": {"set_permissions": {"view": {"users": [account_id], "groups": []},
                                               "change": {"users": [], "groups": []}},
                           "merge": True},
        })
    log(f"added view on {len(missing)} documents (merged with existing permissions); "
        "Paperless applies it in the background")

    if workflow:
        log(f"verified workflow {WORKFLOW_NAME}")
    else:
        api.post("/api/workflows/", {
            "name": WORKFLOW_NAME, "order": 100, "enabled": True,
            "triggers": [{"type": TRIGGER_DOCUMENT_ADDED, "sources": ALL_SOURCES}],
            "actions": [{"type": ACTION_ASSIGNMENT, "assign_view_users": [account_id]}],
        })
        log(f"created workflow {WORKFLOW_NAME}")
    log("Scoring access ready. Run access-init again to confirm nothing is left to add, "
        "then revoke the temporary administrator token.")
    return 0


def command_build_words(paths):
    """Fold unmunch output into one sorted list of words of 3 or more letters."""
    words = set()
    for path in paths:
        with open(path, encoding="utf-8", errors="strict") as handle:
            for line in handle:
                word = fold(line.split("/")[0].strip())
                if len(word) >= 3 and word.isalpha():
                    words.add(word)
    sys.stdout.write("".join(f"{w}\n" for w in sorted(words)))
    return 0


def command_check():
    json_map("OCR_SCORE_SCOPE_MAP", ("medical", "quotations", "other"))
    json_map("OCR_SCORE_KIND_MAP", KINDS)
    json_map("OCR_SCORE_KIND_TAG_MAP", KINDS, required=False)
    json_map("OCR_SCORE_AI_TAG_MAP", AI_STATES, required=False)
    load_lexicons()
    load_verified_sample()
    load_image_only()
    load_known_words({"clinica"})
    log("Configuration valid.")
    return 0


def main(argv):
    os.umask(0o077)
    # PID 1 ignores SIGTERM unless it is handled; files are replaced atomically.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    command = argv[1] if len(argv) > 1 else "score"
    commands = {
        "watch": command_watch,
        "score": command_score,
        "access-init": command_access_init,
        "check": command_check,
    }
    try:
        if command == "baseline-reset":
            return command_baseline_reset(argv[2:])
        if command == "build-words":
            return command_build_words(argv[2:])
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
