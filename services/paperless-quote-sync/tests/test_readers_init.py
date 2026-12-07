"""Tests for readers-init (Sprint 022, MQ-12 to MQ-14).

Standard library only; Paperless is replaced by an in-memory fake. Run from the
repository root:

    python3 -m unittest discover -s services/paperless-quote-sync/tests
"""

import copy
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import quote_sync as qs  # noqa: E402

QUOTES, MEDICAL, GROUP = 8, 3, 1
TYPE, TAG, FINAL = 2, 14, 15


def shared(users=(), groups=(), change=()):
    return {"view": {"users": list(users), "groups": list(groups)}, "change": {"users": [], "groups": list(change)}}


class FakePaperless(qs.Paperless):
    state = None

    def __init__(self, base_url, token):
        super().__init__(base_url, token)
        self.last_api_version = "10"

    def request(self, method, path, query=None, body=None, headers=None, timeout=60):
        state = type(self).state
        parts = path.strip("/").split("/")
        items = state["objects"][parts[1]]
        if method == "GET":
            return {"results": copy.deepcopy(items), "next": None}
        state["writes"].append((method, path))
        body = copy.deepcopy(body)
        if "set_permissions" in body:
            body["permissions"] = body.pop("set_permissions")
        if method == "POST":
            items.append({"id": 500 + len(items), **body})
            return items[-1]
        item = next(i for i in items if str(i["id"]) == parts[2])
        item.update(body)
        return item


class ReadersInitTest(unittest.TestCase):
    def setUp(self):
        FakePaperless.state = {"writes": [], "objects": {
            "users": [{"id": QUOTES, "username": "juanchoai"}, {"id": MEDICAL, "username": "owner"}],
            "groups": [{"id": GROUP, "name": qs.READERS_GROUP, "permissions": ["view_document", "delete_document"]}],
            "document_types": [{"id": TYPE, "name": qs.DOCUMENT_TYPE, "owner": QUOTES, "permissions": shared()},
                               {"id": 1, "name": "Examen", "owner": MEDICAL, "permissions": shared([6], [GROUP])}],
            "tags": [{"id": TAG, "name": qs.TAG_JUANCHOAI, "owner": QUOTES, "permissions": shared()},
                     {"id": FINAL, "name": qs.TAG_FINAL, "owner": QUOTES, "permissions": shared([5], [9])},
                     {"id": 1, "name": "medico", "owner": MEDICAL, "permissions": shared([6])}],
            "correspondents": [{"id": 1, "name": "Lab", "owner": MEDICAL, "permissions": shared([7])}],
            "storage_paths": [],
            "documents": [self.document(269), self.document(270, permissions=shared([], [GROUP], [GROUP])),
                          self.document(210, owner=MEDICAL, document_type=1, tags=[1],
                                        permissions=shared([6, 7], [GROUP]))],
            "workflows": [],
        }}
        self.addCleanup(setattr, qs, "Paperless", qs.Paperless)
        self.addCleanup(setattr, qs, "log", qs.log)
        qs.Paperless, qs.log = FakePaperless, lambda message: None

    @staticmethod
    def document(ident, **extra):
        return {"id": ident, "owner": QUOTES, "document_type": TYPE, "tags": [TAG, FINAL], "permissions": shared(), **extra}

    def run_init(self):
        FakePaperless.state["writes"].clear()
        original, sys.stdin = sys.stdin, io.StringIO("admin-token\n")
        try:
            return qs.command_readers_init()
        finally:
            sys.stdin = original

    def get(self, collection, ident):
        return next(i for i in FakePaperless.state["objects"][collection] if i["id"] == ident)

    @property
    def writes(self):
        return FakePaperless.state["writes"]

    def test_group_rights_are_exact(self):
        self.assertEqual(self.run_init(), qs.EXIT_OK)
        self.assertEqual(self.get("groups", GROUP)["permissions"], qs.READERS_PERMISSIONS)
        self.assertFalse(any(p.startswith(("add_", "delete_")) for p in qs.READERS_PERMISSIONS))

    def test_only_quotation_objects_are_shared(self):
        self.run_init()
        for collection, ident in (("tags", TAG), ("document_types", TYPE), ("documents", 269), ("documents", 270)):
            item = self.get(collection, ident)
            self.assertIn(GROUP, item["permissions"]["view"]["groups"])
            self.assertEqual(item["permissions"]["change"]["groups"], [])
            self.assertEqual(item["owner"], QUOTES)
        self.assertEqual(self.get("tags", FINAL)["permissions"]["view"], {"users": [5], "groups": [GROUP, 9]})

    def test_medical_objects_lose_only_the_group(self):
        self.run_init()
        self.assertEqual(self.get("document_types", 1)["permissions"], shared([6]))
        self.assertEqual(self.get("documents", 210)["permissions"], shared([6, 7]))
        self.assertEqual(self.get("documents", 210)["owner"], MEDICAL)
        self.assertNotIn(("PATCH", "/api/tags/1/"), self.writes)
        self.assertNotIn(("PATCH", "/api/correspondents/1/"), self.writes)

    def test_second_run_changes_only_group_rights(self):
        self.run_init()
        self.assertEqual(self.run_init(), qs.EXIT_OK)
        self.assertEqual(self.writes, [("PATCH", f"/api/groups/{GROUP}/")])
        self.assertEqual(len(FakePaperless.state["objects"]["workflows"]), 1)

    def test_workflow_drift_stops_before_any_write(self):
        self.run_init()
        workflow = FakePaperless.state["objects"]["workflows"][0]
        good = copy.deepcopy(workflow)
        for change in (lambda w: w.update(enabled=False),
                       lambda w: w["actions"][0].update(assign_owner=MEDICAL),
                       lambda w: w["actions"][0].update(assign_view_groups=[GROUP, 9]),
                       lambda w: w["triggers"].pop(),
                       lambda w: w["triggers"][0].update(filter_has_tags=[1]),
                       lambda w: w["triggers"][0].update(filter_filename="*.pdf")):
            workflow.clear()
            workflow.update(copy.deepcopy(good))
            change(workflow)
            with self.assertRaises(SystemExit):
                self.run_init()
            self.assertEqual(self.writes, [])

    def test_workflow_created_by_hand_is_accepted(self):
        defaults = {"is_insensitive": True, "schedule_recurring_interval_days": 1, "schedule_date_field": "added"}
        FakePaperless.state["objects"]["workflows"].append({
            "id": 4, "name": qs.READERS_WORKFLOW, "enabled": True,
            "triggers": [{"id": 1, "type": 2, "sources": [], "filter_has_tags": [FINAL], **defaults},
                         {"id": 2, "type": 3, "sources": [], "filter_has_tags": [FINAL],
                          "filter_has_document_type": TYPE, **defaults}],
            "actions": [{"id": 1, "type": 1, "assign_view_groups": [GROUP], "assign_owner": None}]})
        self.assertEqual(self.run_init(), qs.EXIT_OK)

    def test_missing_quotation_object_stops_before_any_write(self):
        self.get("tags", FINAL)["owner"] = MEDICAL
        with self.assertRaises(SystemExit):
            self.run_init()
        self.assertEqual(self.writes, [])

    def test_missing_group_is_created(self):
        FakePaperless.state["objects"]["groups"].clear()
        self.run_init()
        group = FakePaperless.state["objects"]["groups"][0]
        self.assertEqual(group["permissions"], qs.READERS_PERMISSIONS)
        self.assertIn(group["id"], self.get("documents", 269)["permissions"]["view"]["groups"])


if __name__ == "__main__":
    unittest.main()
