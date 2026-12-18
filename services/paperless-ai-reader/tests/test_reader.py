"""Tests for the Paperless AI reader (Sprint 024).

Standard library only; Paperless and the AI provider are replaced by fakes, and
every document is synthetic. Run from the repository root:

    python3 -m unittest discover -s services/paperless-ai-reader/tests
"""

import io
import json
import os
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ai_reader as ar  # noqa: E402

OWNER = 3
TAGS = {"request": 101, "proposed": 102, "accept": 103, "reject": 104, "rejected": 105, "read": 106, "failed": 107}
OTHER_TAG = 9
LOCAL_TEXT = "Glucosa 8B.1 mg/dl"
AI_TEXT = "--- Página 1 ---\nGlucosa: 88.1 mg/dL (70 - 100)"
NOW = 1_800_000_000  # 2027-01-15 UTC


class FakePaperless:
    def __init__(self):
        self.documents = {}
        self.notes_by_doc = {}
        self.next_note = 500
        self.calls = []
        self.refuse = set()

    def add(self, document_id, tags, content=LOCAL_TEXT, mime="application/pdf", pages=1, owner=OWNER,
            original=b"%PDF-1.7 synthetic"):
        self.documents[document_id] = {"id": document_id, "owner": owner, "tags": list(tags), "content": content,
                                       "mime_type": mime, "page_count": pages, "original": original,
                                       "title": "Synthetic", "custom_fields": [{"field": 1, "value": "x"}],
                                       "created": "2026-01-01"}

    def tags_of(self, document_id):
        return set(self.documents[document_id]["tags"])

    def all_results(self, path, **query):
        wanted = {int(t) for t in query["tags__id__in"].split(",")}
        for document_id in sorted(self.documents):
            document = self.documents[document_id]
            if wanted & set(document["tags"]):
                yield {k: document[k] for k in ("id", "owner", "tags", "mime_type", "page_count")}

    def download_original(self, document_id, limit):
        self.calls.append(("download", document_id))
        data = self.documents[document_id]["original"]
        if len(data) > limit:
            raise ar.ApiError("too large", 413)
        return data

    def content(self, document_id):
        return self.documents[document_id]["content"]

    def set_content(self, document_id, text):
        self.calls.append(("set_content", document_id))
        self.documents[document_id]["content"] = text

    def notes(self, document_id):
        return [dict(n) for n in self.notes_by_doc.get(document_id, [])]

    def add_note(self, document_id, text):
        """Like Paperless-ngx 3.6.1: the answer lists the notes as they were before."""
        self.calls.append(("add_note", document_id))
        stale = self.notes(document_id)
        self.next_note += 1
        self.notes_by_doc.setdefault(document_id, []).append({"id": self.next_note, "note": text})
        return stale

    def delete_note(self, document_id, note_id):
        self.calls.append(("delete_note", document_id))
        self.notes_by_doc[document_id] = [n for n in self.notes_by_doc.get(document_id, []) if n["id"] != note_id]

    def modify_tags(self, document_id, add=(), remove=()):
        if document_id in self.refuse:
            raise ar.ApiError("refused", 403)
        self.calls.append(("modify_tags", document_id, tuple(sorted(add)), tuple(sorted(set(remove) - set(add)))))
        tags = (set(self.documents[document_id]["tags"]) - set(remove)) | set(add)
        self.documents[document_id]["tags"] = sorted(tags)


class FakeReader:
    def __init__(self, text=AI_TEXT, reason=None):
        self.text, self.reason, self.calls = text, reason, 0

    def read(self, mime_type, data):
        self.calls += 1
        return ar.Answer("" if self.reason else self.text, 1700, 400), self.reason


def config(**changes):
    values = dict(paperless_url="http://paperless", token="t", owner_id=OWNER, tags=dict(TAGS),
                  model="model-under-test", thinking="disabled", daily_limit=5, pending_limit=3,
                  poll_seconds=300, max_file_bytes=1 << 20, max_pages=20, max_tokens=16000,
                  price_input=0.10, price_output=0.50, api_key_file="/nonexistent")
    values.update(changes)
    return ar.Config(**values)


class ReaderCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for name, sub in (("AI_READER_STATE", "state"), ("AI_READER_METRICS", "metrics"), ("AI_READER_TMP", "tmp")):
            path = os.path.join(self.tmp.name, sub)
            os.makedirs(path)
            os.environ[name] = path
            self.addCleanup(os.environ.pop, name, None)
        self.api = FakePaperless()
        self.reader = FakeReader()
        self.config = config()
        self.output = io.StringIO()

    def check(self, now=NOW, reader=None, cfg=None):
        with redirect_stdout(self.output):
            ar.run_once(cfg or self.config, self.api, reader or self.reader, now)
        return ar.read_state()

    def logs(self):
        return self.output.getvalue()


class RequestTest(ReaderCase):
    def test_request_becomes_a_review_note_and_nothing_else_changes(self):
        self.api.add(1, [TAGS["request"], OTHER_TAG])
        state = self.check()
        document = self.api.documents[1]
        self.assertEqual(set(document["tags"]), {TAGS["proposed"], OTHER_TAG})
        self.assertEqual(document["content"], LOCAL_TEXT)
        self.assertEqual(document["custom_fields"], [{"field": 1, "value": "x"}])
        note = self.api.notes(1)[0]["note"]
        self.assertTrue(note.startswith(f"{ar.PROPOSAL_HEADER} · model-under-test · 2027-01-15\n\n"))
        self.assertTrue(note.endswith(AI_TEXT))
        entry = state["pending"]["1"]
        self.assertEqual(entry["note_id"], self.api.notes(1)[0]["id"])
        self.assertEqual(entry["content_sha"], ar.sha256(LOCAL_TEXT))
        self.assertEqual(state["states"]["1"], {"state": "proposed", "at": NOW})
        self.assertNotIn(AI_TEXT, self.logs())
        self.assertNotIn(LOCAL_TEXT, self.logs())

    def test_state_and_evidence_are_private(self):
        self.api.add(1, [TAGS["request"]])
        self.check()
        root = os.environ["AI_READER_STATE"]
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(root, "state.json")).st_mode), 0o600)
        directory = ar.evidence_dir(1)
        self.assertEqual(stat.S_IMODE(os.stat(directory).st_mode), 0o700)
        for name in os.listdir(directory):
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(directory, name)).st_mode), 0o600)

    def test_other_owners_documents_are_never_read(self):
        self.api.add(1, [TAGS["request"]], owner=50)
        self.check()
        self.assertEqual(self.reader.calls, 0)
        self.assertEqual(self.api.calls, [])

    def test_pending_limit_makes_the_next_request_wait(self):
        for document_id in range(1, 5):
            self.api.add(document_id, [TAGS["request"]])
        self.check()
        proposed = [d for d in self.api.documents.values() if TAGS["proposed"] in d["tags"]]
        self.assertEqual(len(proposed), 3)
        self.assertIn(TAGS["request"], self.api.documents[4]["tags"])
        self.assertEqual(self.reader.calls, 3)
        self.assertIn("1 requests wait", self.logs())

    def test_daily_limit_counts_readings_of_the_utc_day(self):
        cfg = config(daily_limit=2, pending_limit=10)
        for document_id in range(1, 4):
            self.api.add(document_id, [TAGS["request"]])
        self.check(cfg=cfg)
        self.assertEqual(self.reader.calls, 2)
        self.check(cfg=cfg, now=NOW + 3600)
        self.assertEqual(self.reader.calls, 2)
        self.check(cfg=cfg, now=NOW + 86400)
        self.assertEqual(self.reader.calls, 3)

    def test_rejected_or_failed_request_waits_for_the_owner(self):
        self.api.add(1, [TAGS["request"], TAGS["rejected"]])
        self.api.add(2, [TAGS["request"], TAGS["failed"]])
        state = self.check()
        self.assertEqual(self.reader.calls, 0)
        self.assertEqual(state["states"]["1"]["state"], "rejected")
        self.assertEqual(state["states"]["2"]["state"], "failed")

    def test_a_same_text_note_already_present_is_never_taken(self):
        """The new note is the one that was not there before, even with the same text."""
        self.api.add(1, [TAGS["request"]])
        old_text = f"{ar.PROPOSAL_HEADER} · model-under-test · 2027-01-15\n\n{AI_TEXT}"
        self.api.notes_by_doc[1] = [{"id": 400, "note": old_text}]
        state = self.check()
        self.assertEqual(state["pending"]["1"]["note_id"], 501)

    def test_note_not_found_fails_and_counts_the_reading(self):
        self.api.add(1, [TAGS["request"]])
        self.api.add_note = lambda document_id, text: []  # the note never appears
        state = self.check()
        self.assertEqual(set(self.api.documents[1]["tags"]), {TAGS["failed"]})
        self.assertEqual(state["pending"], {})
        self.assertEqual(state["usage"]["2027-01-15"]["readings"], 1)
        self.assertEqual(state["usage"]["2027-01-15"]["input_tokens"], 1700)
        self.check()
        self.assertEqual(self.reader.calls, 1)

    def test_lost_tag_change_never_reads_twice(self):
        self.api.add(1, [TAGS["request"]])
        self.api.refuse.add(1)
        self.check()
        self.api.refuse.clear()
        self.api.documents[1]["tags"] = [TAGS["request"]]  # the proposal tag never landed
        self.check()
        self.assertEqual(self.reader.calls, 1)
        self.assertEqual(set(self.api.documents[1]["tags"]), {TAGS["proposed"]})


class LaggingTagsTest(ReaderCase):
    """Paperless applies bulk tag changes in the background."""

    def lagging(self):
        applied = self.api.modify_tags
        queue = []
        self.api.modify_tags = lambda document_id, add=(), remove=(): queue.append((document_id, add, remove))
        return lambda: [applied(*item) for item in queue] and queue.clear()

    def test_state_set_in_the_check_survives_a_stale_list(self):
        self.api.add(1, [TAGS["request"]])
        self.check()
        self.api.modify_tags(1, add=[TAGS["reject"]])
        self.lagging()
        state = self.check()
        self.assertEqual(state["states"]["1"]["state"], "rejected")

    def test_pending_limit_holds_with_a_stale_list(self):
        for document_id in range(1, 6):
            self.api.add(document_id, [TAGS["request"]])
        self.lagging()
        self.check()
        self.assertEqual(self.reader.calls, 3)


class FailureTest(ReaderCase):
    def assert_failed(self, document_id, reason):
        self.assertEqual(set(self.api.documents[document_id]["tags"]), {TAGS["failed"]})
        self.assertEqual(self.api.notes(document_id), [])
        self.assertIn(f"Document {document_id}: failed ({reason}).", self.logs())

    def test_model_failures_add_no_note(self):
        for document_id, reason in enumerate(("refusal", "cut", "empty", "api_error"), start=1):
            self.api.add(document_id, [TAGS["request"]])
            self.check(reader=FakeReader(reason=reason))
            self.assert_failed(document_id, reason)

    def test_file_above_the_limits_is_never_sent(self):
        self.api.add(1, [TAGS["request"]], pages=21)
        self.api.add(2, [TAGS["request"]], original=b"x" * 2048)
        self.check(cfg=config(max_file_bytes=1024))
        self.assertEqual(self.reader.calls, 0)
        self.assert_failed(1, "too_large")
        self.assert_failed(2, "too_large")
        self.assertNotIn(("download", 1), self.api.calls)

    def test_unsupported_format(self):
        self.api.add(1, [TAGS["request"]], mime="text/plain")
        self.check()
        self.assert_failed(1, "unsupported_format")

    def test_the_reader_never_retries_by_itself(self):
        self.api.add(1, [TAGS["request"]])
        self.check(reader=FakeReader(reason="api_error"))
        self.check(reader=self.reader)
        self.assertEqual(self.reader.calls, 0)
        self.api.modify_tags(1, add=[TAGS["request"]], remove=[TAGS["failed"]])
        self.check()
        self.assertEqual(self.reader.calls, 1)

    def test_refusal_by_paperless_fails_one_document(self):
        self.api.add(1, [TAGS["request"]])
        with redirect_stdout(self.output):
            run = ar.Run(self.config, self.api, self.reader, ar.empty_state(), NOW)
            run.guard(lambda _: (_ for _ in ()).throw(ar.ApiError("no", 403)), 1)
        self.assertIn(TAGS["failed"], self.api.documents[1]["tags"])

    def test_unreachable_paperless_ends_the_check(self):
        run = ar.Run(self.config, self.api, self.reader, ar.empty_state(), NOW)
        with self.assertRaises(ar.ApiError):
            run.guard(lambda _: (_ for _ in ()).throw(ar.ApiError("down", None)), 1)


class AnswerTest(unittest.TestCase):
    @staticmethod
    def message(blocks, stop="end_turn"):
        return SimpleNamespace(stop_reason=stop, usage=SimpleNamespace(input_tokens=10, output_tokens=5),
                               content=[SimpleNamespace(**b) for b in blocks])

    def test_thinking_block_first_uses_the_text_block(self):
        answer, reason = ar.answer_from(self.message([{"type": "thinking", "thinking": ""},
                                                      {"type": "text", "text": AI_TEXT}]))
        self.assertIsNone(reason)
        self.assertEqual(answer.text, AI_TEXT)

    def test_only_thinking_is_empty(self):
        self.assertEqual(ar.answer_from(self.message([{"type": "thinking", "thinking": "x"}]))[1], "empty")

    def test_cut_and_refused_answers_fail_with_their_tokens(self):
        answer, reason = ar.answer_from(self.message([{"type": "text", "text": AI_TEXT}], stop="max_tokens"))
        self.assertEqual((reason, answer.text, answer.input_tokens, answer.output_tokens), ("cut", "", 10, 5))
        self.assertEqual(ar.answer_from(self.message([], stop="refusal"))[1], "refusal")

    def test_file_blocks(self):
        self.assertEqual(ar.file_block("application/pdf", b"%PDF")["type"], "document")
        block = ar.file_block("image/png", b"png")
        self.assertEqual((block["type"], block["source"]["media_type"]), ("image", "image/png"))


class DecisionTest(ReaderCase):
    def propose(self, document_id=1):
        self.api.add(document_id, [TAGS["request"], OTHER_TAG])
        self.check()
        return self.api.notes(document_id)[0]

    def test_accept_replaces_the_content_with_an_origin_line_and_no_header(self):
        self.propose()
        self.api.modify_tags(1, add=[TAGS["accept"]])
        state = self.check(now=NOW + 86400)
        content = self.api.documents[1]["content"]
        self.assertEqual(content, "Leído por IA (model-under-test, 2027-01-15), revisado por el dueño "
                                  f"(2027-01-16)\n\n{AI_TEXT}")
        self.assertNotIn(ar.PROPOSAL_HEADER, content)
        self.assertEqual(set(self.api.documents[1]["tags"]), {TAGS["read"], OTHER_TAG})
        self.assertEqual(self.api.notes(1), [])
        self.assertEqual(state["pending"], {})
        self.assertEqual(state["states"]["1"], {"state": "read", "at": NOW + 86400})
        with open(ar.latest_evidence(1, "previous-content"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), LOCAL_TEXT)
        self.assertTrue(ar.latest_evidence(1, "accepted-proposal"))

    def test_accept_is_refused_when_the_note_changed(self):
        note = self.propose()
        self.api.notes_by_doc[1] = [{"id": note["id"], "note": note["note"] + " 99"}]
        self.api.modify_tags(1, add=[TAGS["accept"]])
        state = self.check()
        self.assertEqual(self.api.documents[1]["content"], LOCAL_TEXT)
        self.assertEqual(set(self.api.documents[1]["tags"]), {TAGS["failed"], OTHER_TAG})
        self.assertEqual(self.api.notes(1), [])
        self.assertEqual(state["pending"], {})
        self.assertIn("failed (note_changed)", self.logs())

    def test_only_the_readers_own_note_is_used(self):
        note = self.propose()
        self.api.notes_by_doc[1] = [{"id": note["id"] + 1, "note": note["note"]}]  # same text, other note
        self.api.modify_tags(1, add=[TAGS["accept"]])
        self.check()
        self.assertEqual(self.api.documents[1]["content"], LOCAL_TEXT)
        self.assertIn("failed (note_changed)", self.logs())

    def test_accept_is_refused_when_the_content_changed(self):
        self.propose()
        self.api.documents[1]["content"] = "edited by hand"
        self.api.modify_tags(1, add=[TAGS["accept"]])
        self.check()
        self.assertEqual(self.api.documents[1]["content"], "edited by hand")
        self.assertIn("failed (content_changed)", self.logs())
        self.assertEqual(self.api.notes(1), [])

    def test_accept_without_proposal_fails(self):
        self.api.add(1, [TAGS["accept"]])
        self.check()
        self.assertEqual(set(self.api.documents[1]["tags"]), {TAGS["failed"]})
        self.assertIn("failed (no_proposal)", self.logs())

    def test_reject_keeps_the_content_and_leaves_a_lasting_tag(self):
        self.propose()
        self.api.modify_tags(1, add=[TAGS["reject"]])
        state = self.check()
        self.assertEqual(self.api.documents[1]["content"], LOCAL_TEXT)
        self.assertEqual(set(self.api.documents[1]["tags"]), {TAGS["rejected"], OTHER_TAG})
        self.assertEqual(self.api.notes(1), [])
        self.assertTrue(ar.latest_evidence(1, "rejected-proposal"))
        self.assertEqual(state["states"]["1"]["state"], "rejected")
        self.check()
        self.assertEqual(self.reader.calls, 1)

    def test_reject_wins_over_accept(self):
        self.propose()
        self.api.modify_tags(1, add=[TAGS["accept"], TAGS["reject"]])
        self.check()
        self.assertEqual(self.api.documents[1]["content"], LOCAL_TEXT)
        self.assertIn(TAGS["rejected"], self.api.documents[1]["tags"])

    def test_restart_with_a_proposal_waiting(self):
        self.propose(1)
        self.propose(2)
        self.api.modify_tags(1, add=[TAGS["accept"]])
        self.api.modify_tags(2, add=[TAGS["reject"]])
        self.check(reader=FakeReader())  # a new process reads the state from disk
        self.assertIn(TAGS["read"], self.api.documents[1]["tags"])
        self.assertIn(TAGS["rejected"], self.api.documents[2]["tags"])

    def test_interrupted_acceptance_finishes_without_failing(self):
        self.propose()
        state = ar.read_state()
        state["pending"]["1"]["applied"] = True
        self.api.documents[1]["content"] = "applied text"
        ar.write_state(state)
        self.api.modify_tags(1, add=[TAGS["accept"]])
        self.check()
        self.assertEqual(self.api.documents[1]["content"], "applied text")
        self.assertIn(TAGS["read"], self.api.documents[1]["tags"])

    def test_withdrawn_proposal_note_is_deleted(self):
        self.propose()
        self.api.modify_tags(1, remove=[TAGS["proposed"]])
        state = self.check()
        self.assertEqual(self.api.notes(1), [])
        self.assertEqual(state["pending"], {})
        self.assertTrue(ar.latest_evidence(1, "withdrawn-proposal"))


class RestoreTest(ReaderCase):
    def test_restore_returns_the_previous_content(self):
        self.api.add(1, [TAGS["request"]])
        self.check()
        self.api.modify_tags(1, add=[TAGS["accept"]])
        self.check()
        os.environ.update({"PAPERLESS_AI_READER_TOKEN": "t"})
        self.addCleanup(os.environ.pop, "PAPERLESS_AI_READER_TOKEN", None)
        original_paperless, original_load = ar.Paperless, ar.load_config
        ar.Paperless = lambda *a, **k: self.api
        ar.load_config = lambda **k: self.config
        try:
            with redirect_stdout(self.output):
                self.assertEqual(ar.command_restore(["1"]), 0)
        finally:
            ar.Paperless, ar.load_config = original_paperless, original_load
        self.assertEqual(self.api.documents[1]["content"], LOCAL_TEXT)
        self.assertNotIn(TAGS["read"], self.api.documents[1]["tags"])
        self.assertTrue(ar.latest_evidence(1, "content-before-restore"))


class MetricsTest(ReaderCase):
    def test_metrics_hold_states_periods_and_numbers_only(self):
        self.api.add(1, [TAGS["request"]])
        self.api.add(2, [TAGS["request"]])
        self.check()
        self.api.modify_tags(2, add=[TAGS["reject"]])
        self.check(now=NOW + 60)
        with open(os.path.join(os.environ["AI_READER_METRICS"], ar.METRICS_FILE), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn('homelab07_paperless_ai_reader_readings{period="day"} 2', text)
        self.assertIn('homelab07_paperless_ai_reader_input_tokens{period="month"} 3400', text)
        self.assertIn('homelab07_paperless_ai_reader_estimated_cost_usd{period="day"} 0.000740', text)
        self.assertIn('document_state_since_timestamp_seconds{document_id="1",ai_state="proposed"} '
                      f'{NOW}', text)
        self.assertIn('document_state_since_timestamp_seconds{document_id="2",ai_state="rejected"} '
                      f'{NOW + 60}', text)
        self.assertNotIn("Glucosa", text)

    def test_unknown_labels_are_refused(self):
        for line in ('homelab07_paperless_ai_reader_documents{ai_state="accepted"} 1',
                     'homelab07_paperless_ai_reader_readings{title="x"} 1',
                     'homelab07_paperless_ai_reader_readings{document_id="1"} 1'):
            with self.assertRaises(ar.LabelError):
                ar.validate_metrics(line)

    def test_state_of_follows_the_order(self):
        self.assertEqual(ar.state_of(TAGS, [TAGS["read"], TAGS["request"]]), "requested")
        self.assertEqual(ar.state_of(TAGS, [TAGS["rejected"], TAGS["request"]]), "rejected")
        self.assertEqual(ar.state_of(TAGS, [TAGS["failed"], TAGS["proposed"]]), "failed")
        self.assertEqual(ar.state_of(TAGS, [TAGS["accept"]]), "none")


class ConfigTest(unittest.TestCase):
    ENV = {"AI_READER_TAGS": json.dumps(TAGS), "AI_READER_OWNER_ID": "3", "AI_READER_MODEL": "model-x",
           "AI_READER_PRICE_INPUT_PER_MTOK": "0.10", "AI_READER_PRICE_OUTPUT_PER_MTOK": "0.50"}

    def setUp(self):
        for name in list(self.ENV) + ["AI_READER_THINKING", "AI_READER_POLL_SECONDS"]:
            self.addCleanup(os.environ.pop, name, None)
        os.environ.update(self.ENV)

    def test_valid_configuration(self):
        cfg = ar.load_config(require_secrets=False)
        self.assertEqual((cfg.daily_limit, cfg.pending_limit, cfg.thinking), (5, 3, "disabled"))

    def test_invalid_values_are_refused(self):
        for name, value in (("AI_READER_TAGS", json.dumps({**TAGS, "read": TAGS["failed"]})),
                            ("AI_READER_TAGS", json.dumps({k: v for k, v in TAGS.items() if k != "read"})),
                            ("AI_READER_OWNER_ID", "owner"), ("AI_READER_MODEL", "Bad Model"),
                            ("AI_READER_THINKING", "adaptive"), ("AI_READER_POLL_SECONDS", "10"),
                            ("AI_READER_PRICE_INPUT_PER_MTOK", "free")):
            os.environ.update(self.ENV)
            os.environ[name] = value
            with self.assertRaises(ar.ConfigError, msg=name):
                ar.load_config(require_secrets=False)
            os.environ.pop("AI_READER_THINKING", None)
            os.environ.pop("AI_READER_POLL_SECONDS", None)


if __name__ == "__main__":
    unittest.main()
