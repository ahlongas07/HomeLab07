"""Tests for the AI reader account and tags in model-init (Sprint 024, AR-08, AR-09).

Run from the repository root:

    python3 -m unittest discover -s services/paperless-medical-sync/tests
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_model_init import OWNER, OWNER_ID, READER, READER_ID, AdminCommandCase, FakePaperless  # noqa: E402

import medical_sync as ms  # noqa: E402

AI = "lector-ia"
TAGS = {"request": "IA: pedir lectura", "proposed": "IA: por revisar", "accept": "IA: aceptar",
        "reject": "IA: rechazar", "rejected": "IA: rechazado", "read": "IA: leído", "failed": "IA: falló"}


class AiReaderTest(AdminCommandCase):
    def setUp(self):
        super().setUp()
        FakePaperless.reset(users=(OWNER, READER, AI))
        self.env["SYNC_AI_READER_USERNAME"] = AI
        self.env["SYNC_AI_TAGS"] = json.dumps(TAGS)
        for name in ("SYNC_AI_READER_USERNAME", "SYNC_AI_TAGS"):
            self.addCleanup(os.environ.pop, name, None)

    def ai_id(self):
        return next(u["id"] for u in FakePaperless.state["users"] if u["username"] == AI)

    def tag(self, name):
        return next(t for t in FakePaperless.state["tags"] if t["name"] == name)

    def test_account_rights_tags_and_workflow(self):
        self.assertEqual(self.run_model_init(f'["{READER}"]'), ms.EXIT_OK)
        ai_id = self.ai_id()
        patch = next(w[2] for w in self.writes if w[0] == "PATCH" and w[1] == f"/api/users/{ai_id}/")
        self.assertEqual(patch, {"is_staff": False, "is_superuser": False, "groups": [],
                                 "user_permissions": ms.AI_READER_PERMISSIONS})
        self.assertFalse(any(p.startswith(("add_document", "delete_document")) for p in ms.AI_READER_PERMISSIONS))

        for key, name in TAGS.items():
            tag = self.tag(name)
            self.assertEqual(tag["owner"], OWNER_ID)
            view = tag["permissions"]["view"]["users"]
            self.assertEqual(view, [ai_id, READER_ID] if key == "read" else [ai_id])
            self.assertEqual(tag["permissions"]["change"]["users"], [])

        action = self.workflow()["actions"][0]
        self.assertIn(ai_id, action["assign_view_users"])
        self.assertEqual(action["assign_change_users"], [ai_id])
        # The AI reader never views the contract tags and document types.
        for path in ("tags", "document_types"):
            for item in FakePaperless.state[path]:
                if item.get("name") not in TAGS.values() and item.get("permissions"):
                    self.assertNotIn(ai_id, item["permissions"]["view"]["users"], item["name"])
        self.assertTrue(any(m.startswith("AI tag ids: request ") for m in self.messages))

    def test_exams_get_view_and_change_for_the_ai_reader_only(self):
        self.run_model_init(f'["{READER}"]')
        medical_tag = self.tag(ms.TAG_MEDICAL)["id"]
        FakePaperless.state["documents"] = [{"id": 1, "tags": [medical_tag], "owner": OWNER_ID},
                                            {"id": 2, "tags": [medical_tag], "owner": 50},
                                            {"id": 3, "tags": [], "owner": OWNER_ID}]
        FakePaperless.state["writes"].clear()
        self.run_model_init()
        grants = [w[2] for w in self.writes if w[1] == "/api/documents/bulk_edit/"]
        ai_grant = next(g for g in grants if g["parameters"]["set_permissions"]["change"]["users"])
        self.assertEqual(ai_grant["documents"], [1])
        self.assertEqual(ai_grant["parameters"]["set_permissions"]["view"]["users"], [self.ai_id()])
        self.assertEqual(ai_grant["parameters"]["set_permissions"]["change"]["users"], [self.ai_id()])
        self.assertTrue(ai_grant["parameters"]["merge"])
        reader_grant = next(g for g in grants if not g["parameters"]["set_permissions"]["change"]["users"])
        self.assertEqual(reader_grant["parameters"]["set_permissions"]["view"]["users"], [READER_ID])

    def test_missing_account_is_created_without_privileges(self):
        FakePaperless.reset(users=(OWNER, READER))
        self.run_model_init(f'["{READER}"]')
        created = next(w[2] for w in self.writes if w[0] == "POST" and w[1] == "/api/users/"
                       and w[2]["username"] == AI)
        self.assertFalse(created["is_staff"] or created["is_superuser"])
        self.assertEqual(created["groups"], [])
        self.assertEqual(created["user_permissions"], ms.AI_READER_PERMISSIONS)

    def test_workflow_without_ai_reader_is_drift(self):
        self.env["SYNC_AI_READER_USERNAME"] = ""
        self.env["SYNC_AI_TAGS"] = ""
        self.run_model_init("[]")
        self.env["SYNC_AI_READER_USERNAME"] = AI
        self.env["SYNC_AI_TAGS"] = json.dumps(TAGS)
        with self.assertRaises(SystemExit) as raised:
            self.run_model_init()
        self.assertIn("differs from the Sprint 015 contract", str(raised.exception))

    def test_invalid_configuration_stops_before_any_change(self):
        cases = [
            (AI, json.dumps({k: v for k, v in TAGS.items() if k != "failed"})),
            (AI, json.dumps({**TAGS, "failed": TAGS["read"]})),
            (AI, json.dumps({**TAGS, "read": ms.TAG_MEDICAL})),
            (AI, json.dumps({**TAGS, "read": ""})),
            ("", json.dumps(TAGS)),
            (OWNER, json.dumps(TAGS)),
            (READER, json.dumps(TAGS)),
            (ms.SYNC_USERNAME, json.dumps(TAGS)),
        ]
        for username, tags in cases:
            FakePaperless.reset(users=(OWNER, READER, AI))
            self.env["SYNC_AI_READER_USERNAME"] = username
            self.env["SYNC_AI_TAGS"] = tags
            with self.assertRaises(SystemExit, msg=(username, tags)):
                self.run_model_init(f'["{READER}"]')
            self.assertEqual(self.writes, [], (username, tags))

    def test_reader_cleanup_keeps_the_read_tag(self):
        self.run_model_init(f'["{READER}"]')
        FakePaperless.state["writes"].clear()
        self.run_command(ms.command_reader_cleanup)
        read_tag = self.tag(TAGS["read"])["id"]
        self.assertFalse(any(w[1] == f"/api/tags/{read_tag}/" for w in self.writes))


if __name__ == "__main__":
    unittest.main()
