"""Tests for the read-only exam date review (Sprint 022, MQ-05).

Standard library only. Run from the repository root:

    python3 -m unittest discover -s services/paperless-medical-sync/tests
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import medical_sync as ms  # noqa: E402


class FakeApi:
    def __init__(self, documents):
        self.documents, self.writes = documents, []

    def find_by_name(self, path, name):
        return {"id": 9} if name == ms.TYPE_SUMMARY else None

    def all_results(self, path, **query):
        return self.documents

    def post(self, *args):
        self.writes.append(args)


def review(documents, accepted=()):
    sync = ms.Sync.__new__(ms.Sync)
    sync.api, sync.tags = FakeApi(documents), {ms.TAG_MEDICAL: 1}
    messages = []
    original, ms.log = ms.log, messages.append
    try:
        return sync.date_review(set(accepted)), messages, sync.api.writes
    finally:
        ms.log = original


def exam(ident, created, content, document_type=1):
    return {"id": ident, "created": created, "document_type": document_type, "content": content}


class DateReviewTest(unittest.TestCase):
    def test_labels(self):
        cases = {
            "Fecha Ingreso / Toma: 01-08-2026": {(2026, 8)},
            "Fecha toma de la muestra: 2026-08-03": {(2026, 8)},
            "Fecha del examen: 7 de abril de 2025": {(2025, 4)},
            "Fecha Servicio: 29/11/2025 Fecha Impresión: 02/12/2025": {(2025, 11)},
            "Fecha de nacimiento: 01/01/1980": set(),
            "Fecha Validación: 02-08-2026": set(),
            "Fecha Recepción: 07-08-2026": set(),
            "Peso 70.5 kg 12/10/2026": set(),
        }
        for text, expected in cases.items():
            self.assertEqual(ms.sample_months(text), expected, text)

    def test_only_another_month_or_year_is_flagged(self):
        count, messages, writes = review([
            exam(1, "2026-08-07", "Fecha Ingreso / Toma: 01-08-2026"),        # same month: accepted
            exam(2, "2025-11-01", "Fecha Servicio: 29/11/2025"),             # same month
            exam(3, "2025-10-01", "Fecha del examen: 06/11/2025"),           # another month
            exam(4, "2020-11-15", "Fecha del examen: 15/11/2019"),           # another year
            exam(5, "2026-01-01", "Sin fechas etiquetadas 03/05/2024"),      # nothing to compare
            exam(6, "2026-01-01", "Fecha del examen: 06/11/2025", document_type=9),  # summary
        ])
        self.assertEqual(count, 2)
        self.assertIn("ids 3, 4", messages[-1])
        self.assertEqual(writes, [])

    def test_accepted_ids_are_not_counted(self):
        count, messages, _ = review([exam(3, "2025-10-01", "Fecha del examen: 06/11/2025")], accepted=[3])
        self.assertEqual((count, messages), (0, []))

    def test_metric_is_written_only_when_reviewed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            original, ms.METRICS_DIR = ms.METRICS_DIR, directory
            try:
                ms.publish_metrics(1, 0, {}, 2)
                with open(os.path.join(directory, ms.METRICS_FILE), encoding="utf-8") as handle:
                    self.assertIn(f"{ms.METRICS_PREFIX}_date_review 2\n", handle.read())
                ms.publish_metrics(1, 0, {}, None)
                with open(os.path.join(directory, ms.METRICS_FILE), encoding="utf-8") as handle:
                    self.assertNotIn("date_review", handle.read())
            finally:
                ms.METRICS_DIR = original


if __name__ == "__main__":
    unittest.main()
