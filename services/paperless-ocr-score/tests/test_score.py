"""Tests for the Paperless OCR reading score (Sprint 023, OS-02 to OS-06, OS-17 to OS-19, OS-23).

Synthetic texts only; no real document text enters the repository. Standard
library only. Run from the repository root:

    python3 -m unittest discover -s services/paperless-ocr-score/tests
"""

import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ocr_score as oc  # noqa: E402

LEXICON = oc.parse_lexicon(io.StringIO(
    "# synthetic term list\n"
    "analyte\talfa\nanalyte\tbeta\nanalyte\tgama\nanalyte\tdelta\nanalyte\tepsilon\n"
    "analyte\tzeta\nanalyte\teta\nanalyte\ttheta\nanalyte\tiota\nanalyte\tkappa\n"
    "analyte\tlambda\nanalyte\tmu sigma\nanalyte\tHbA1c\n"
    "unit\tmg/dl\nunit\tU/L\nother\tlaboratorio\n"
))
KNOWN = {oc.fold(w) for w in ("resultado", "muestra", "paciente", "valor", "normal", "clínica",
                              "fecha", "informe", "sangre", "total", "the", "results",
                              "luz", "mar", "sol", "pan")}
SHORT_KNOWN = ("luz", "mar", "sol", "pan")


def text_with(nonspace, lines=(), known=0, unknown=0, noise=0):
    """A synthetic text with exact counts: lines, known and unknown words,
    noise symbols, padded with digits to `nonspace` non-space characters."""
    parts = list(lines)
    parts.append(" ".join(SHORT_KNOWN[i % len(SHORT_KNOWN)] for i in range(known)))
    parts.append(" ".join("qzx" + "qwrtpsdfgh"[i % 10] for i in range(unknown)))
    parts.append("§" * noise)
    body = "\n".join(p for p in parts if p)
    missing = nonspace - oc.non_space(body)
    assert missing >= 0, f"text exceeds {nonspace} characters by {-missing}"
    return body + ("\n" + "7" * missing if missing else "")


class WorkedExamples(unittest.TestCase):
    """The three worked examples of SPRINT-023, from their signal values."""

    def test_lab_report_read_well(self):
        signals = oc.Signals(density=1, words=1, noise=0.15, structure=0.75)
        result = oc.combine(signals, "lab")
        self.assertAlmostEqual(100 - sum(result.points.values()), 90.75)
        self.assertEqual((result.score, result.colour, result.reason), (91, "green", "structure"))
        self.assertAlmostEqual(result.points["noise"], 3)
        self.assertAlmostEqual(result.points["structure"], 6.25)

    def test_poor_scan(self):
        signals = oc.Signals(density=0.60, words=0.55 / 0.85, noise=0.60, structure=0.25)
        result = oc.combine(signals, "lab")
        self.assertAlmostEqual(100 - sum(result.points.values()), 48.66, places=1)
        self.assertEqual((result.score, result.colour, result.reason), (49, "red", "structure"))

    def test_damaged_born_digital(self):
        signals = oc.Signals(density=1, words=1, noise=0.25, text_layer=0.70)
        result = oc.combine(signals, "imaging")
        self.assertEqual((result.score, result.colour, result.reason), (70, "yellow", "text_layer"))
        # Version 3: a born-digital PDF is scored by its text layer only.
        self.assertEqual(set(result.points), {"text_layer"})
        self.assertAlmostEqual(result.points["text_layer"], 30)

    def test_born_digital_ignores_the_other_signals(self):
        # A perfect lab PDF whose layout the structure rule cannot read.
        signals = oc.Signals(density=0.3, words=0.9, noise=0, structure=0, text_layer=0.98)
        result = oc.combine(signals, "lab", "born_digital")
        self.assertEqual((result.score, result.colour, result.reason), (98, "green", "text_layer"))

    def test_an_image_is_never_green(self):
        signals = oc.Signals(density=1, words=1, noise=0)
        result = oc.combine(signals, "imaging", "image")
        self.assertEqual((result.score, result.colour, result.reason), (79, "yellow", "image"))
        self.assertEqual(result.points["image"], 21)
        self.assertEqual(oc.combine(signals, "imaging", "scan").score, 100)
        low = oc.combine(oc.Signals(density=0.3, words=1, noise=0), "monitoring", "image")
        self.assertEqual((low.score, low.reason), (77, "density"))

    def test_mostly_image_documents_stay_yellow(self):
        red = oc.image_only_result(oc.Result(score=41, colour="red", reason="density"))
        green = oc.image_only_result(oc.Result(score=95, colour="green", reason=""))
        self.assertEqual((red.score, red.colour, red.reason), (60, "yellow", "image_only"))
        self.assertEqual((green.score, green.colour, green.reason), (79, "yellow", "image_only"))
        empty = oc.score_document("  ", 1, "imaging", "scan", KNOWN, None, None, image_only=True)
        self.assertEqual((empty.score, empty.colour, empty.reason), (60, "yellow", "image_only"))

    def test_weights_other_kinds_share_structure(self):
        self.assertAlmostEqual(sum(oc.WEIGHTS_OTHER.values()), 1)
        self.assertAlmostEqual(oc.WEIGHTS_OTHER["density"], 1 / 3)
        self.assertAlmostEqual(oc.WEIGHTS_OTHER["words"], 0.4)
        self.assertAlmostEqual(oc.WEIGHTS_OTHER["noise"], 0.2 / 0.75)
        result = oc.combine(oc.Signals(density=1, words=1, noise=0), "summary")
        self.assertEqual(result.score, 100)
        self.assertNotIn("structure", result.points)

    def test_monitoring_has_no_structure_rule(self):
        signals = oc.Signals(density=0.3, words=1, noise=0)
        result = oc.combine(signals, "monitoring")
        self.assertNotIn("structure", result.points)
        self.assertEqual((result.score, result.colour, result.reason), (77, "yellow", "density"))
        self.assertEqual(oc.combine(signals, "lab").score, 58)

    def test_a_full_score_has_no_reason(self):
        self.assertEqual(oc.combine(oc.Signals(density=1, words=1, noise=0, text_layer=1), "other").reason, "")
        # Less than half a point lost still rounds to 100.
        self.assertEqual(oc.combine(oc.Signals(density=1, words=1, noise=0, text_layer=0.996), "other").reason, "")
        self.assertEqual(oc.combine(oc.Signals(density=1, words=1, noise=0, text_layer=0.99), "other").reason,
                         "text_layer")


class SyntheticTexts(unittest.TestCase):
    """The same examples rebuilt as synthetic texts with matching raw measures."""

    def lab_lines(self, complete, incomplete):
        names = ["alfa", "beta", "gama", "delta", "epsilon", "zeta", "eta", "theta",
                 "iota", "kappa", "lambda", "mu sigma"]
        lines = [f"{names[i]} 5 mg/dl 1-9" for i in range(complete)]
        lines += [f"{names[complete + i]} 5" for i in range(incomplete)]
        return lines

    def test_lab_report_read_well(self):
        # 12 analyte lines, 9 complete; 12 analyte words of 3 or more letters
        # ("mu" is too short) + 150 known words = 162 of 180.
        text = text_with(1100, self.lab_lines(9, 3), known=150, unknown=18, noise=33)
        result = oc.score_document(text, 2, "lab", "scan", KNOWN, LEXICON)
        s = result.signals
        self.assertEqual(s.raw["density"], 550)
        self.assertAlmostEqual(s.raw["words"], 162 / 180)
        self.assertAlmostEqual(s.noise, 0.15)
        self.assertEqual(s.raw["structure"], (9, 12))
        self.assertEqual((result.score, result.colour, result.reason), (91, "green", "structure"))

    def test_poor_scan(self):
        text = text_with(120, self.lab_lines(1, 3), known=7, unknown=9, noise=14)
        result = oc.score_document(text, 1, "lab", "scan", KNOWN, LEXICON)
        s = result.signals
        self.assertEqual(s.raw["density"], 120)
        self.assertAlmostEqual(s.raw["words"], 11 / 20)
        self.assertEqual(s.raw["structure"], (1, 4))
        self.assertEqual((result.score, result.colour, result.reason), (49, "red", "structure"))

    def test_text_layer_mismatch_caps_born_digital(self):
        # Every word is still recognizable: only the text layer shows the damage.
        layer = "informe resultado sangre " * 40
        damaged = "paciente muestra valor " * 40
        healthy = oc.score_document(layer, 1, "imaging", "born_digital", KNOWN, None, layer)
        self.assertEqual(healthy.signals.text_layer, 1.0)
        self.assertEqual((healthy.score, healthy.reason), (100, ""))
        result = oc.score_document(damaged, 1, "imaging", "born_digital", KNOWN, None, layer)
        self.assertLess(result.signals.text_layer, 0.6)
        self.assertEqual(result.score, oc.round_half_up(100 * result.signals.text_layer))
        self.assertEqual((result.colour, result.reason), ("red", "text_layer"))

    def test_scan_is_not_capped(self):
        text = "informe de resultado " * 40
        result = oc.score_document(text, 1, "imaging", "scan", KNOWN, None, "otro texto")
        self.assertIsNone(result.signals.text_layer)


class Signals(unittest.TestCase):

    def test_clean_text(self):
        text = "Informe clínica: resultado normal de la muestra, paciente, valor total."
        density, _ = oc.density_signal(text, 1)
        words, raw = oc.words_signal(text, KNOWN)
        noise, parts = oc.noise_signal(text)
        self.assertLess(density, 1)
        self.assertEqual(raw, 1.0)
        self.assertEqual(noise, 0)
        self.assertEqual(sum(parts.values()), 0)

    def test_case_and_accents_are_ignored(self):
        _, raw = oc.words_signal("CLINICA Clínica clinica", KNOWN)
        self.assertEqual(raw, 1.0)

    def test_missing_page_count_counts_as_one_page(self):
        for pages in (None, 0):
            self.assertEqual(oc.density_signal("abcd", pages)[1], 4)

    def test_no_words_gives_zero(self):
        self.assertEqual(oc.words_signal("12 34 ab", KNOWN), (0.0, 0.0))

    def test_split_letters(self):
        noise, parts = oc.noise_signal("G l u c o s a 95 mg/dl")
        self.assertEqual(parts["split"], 7 / oc.non_space("G l u c o s a 95 mg/dl"))
        self.assertEqual(parts["symbols"], 0)
        self.assertGreater(noise, 0)

    def test_two_single_letters_are_not_split(self):
        _, parts = oc.noise_signal("sangre y o normal")
        self.assertEqual(parts["split"], 0)

    def test_symbols(self):
        _, parts = oc.noise_signal("valor ¤¤ normal ■")
        self.assertEqual(parts["symbols"], 3 / oc.non_space("valor ¤¤ normal ■"))

    def test_ordinary_punctuation_is_not_noise(self):
        _, parts = oc.noise_signal("Glucosa (ayunas): 95,0 mg/dL; rango 70 – 100 %, ≤ 5 °C.")
        self.assertEqual(sum(parts.values()), 0)

    def test_confusion_next_to_legitimate_codes(self):
        _, parts = oc.noise_signal("1O0 creatin1na HbA1c 5,7 % vitamina B12 25 m2", LEXICON)
        self.assertEqual(parts["confusion"] * oc.non_space(
            "1O0 creatin1na HbA1c 5,7 % vitamina B12 25 m2"), len("1O0") + len("creatin1na"))

    def test_code_from_term_list_is_legitimate(self):
        _, without = oc.noise_signal("HbA1c 5,7")
        _, with_list = oc.noise_signal("HbA1c 5,7", LEXICON)
        self.assertGreater(without["confusion"], 0)
        self.assertEqual(with_list["confusion"], 0)

    def test_noise_parts_sum_to_raw(self):
        text = "G l u c o s a ¤ 1O0"
        noise, parts = oc.noise_signal(text)
        self.assertAlmostEqual(noise, min(1, sum(parts.values()) / oc.NOISE_FULL))

    def test_lab_line_with_and_without_unit_or_range(self):
        cases = {
            "alfa 5,2 mg/dl 1 - 9": (1, 1),
            "alfa 5,2 mg/dl < 9": (1, 1),
            "ALFA 5,2 MG/DL hasta 9": (1, 1),
            "alfa 5,2 1 - 9": (0, 1),          # no unit
            "alfa 5,2 mg/dl": (0, 1),          # no range
            "alfa mg/dl 1 - 9": (0, 1),        # only the range numbers
            "resultado normal": (0, 0),        # no analyte line
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                self.assertEqual(oc.structure_signal(line, LEXICON)[1], expected)

    def test_multi_word_analyte(self):
        self.assertEqual(oc.structure_signal("Mu Sigma 3 U/L 1-5", LEXICON)[1], (1, 1))

    def test_lab_without_analyte_lines_scores_structure_zero(self):
        result = oc.score_document("resultado normal " * 30, 1, "lab", "scan", KNOWN, LEXICON)
        self.assertEqual(result.signals.structure, 0.0)

    def test_text_layer_similarity_ignores_case_and_whitespace(self):
        self.assertEqual(oc.text_layer_similarity("Informe  DE\nresultado", "informe de resultado"), 1.0)

    def test_ocr_text_added_to_a_small_text_layer_is_not_penalized(self):
        layer = "informe de resultado"
        content = layer + " " + "paciente muestra valor normal " * 50
        self.assertEqual(oc.text_layer_similarity(content, layer), 1.0)
        self.assertLess(oc.text_layer_similarity(layer, content), 0.2)

    def test_lost_part_of_the_text_layer_lowers_similarity(self):
        layer = "informe resultado sangre " * 10 + "paciente muestra valor " * 10
        content = "informe resultado sangre " * 10
        self.assertLess(oc.text_layer_similarity(content, layer), 0.6)


class EmptyContent(unittest.TestCase):

    def test_empty_content_scores_zero_for_every_kind_and_source(self):
        for kind in oc.KINDS:
            for source in oc.SOURCES:
                for content in ("", "   \n\t "):
                    with self.subTest(kind=kind, source=source, content=repr(content)):
                        result = oc.score_document(content, 3, kind, source, KNOWN, LEXICON, "layer text")
                        self.assertEqual((result.score, result.colour, result.reason), (0, "red", "density"))


class TrafficLightAndReason(unittest.TestCase):

    def test_cut_offs_use_the_rounded_score(self):
        self.assertEqual(oc.colour_for(80), "green")
        self.assertEqual(oc.colour_for(79), "yellow")
        self.assertEqual(oc.colour_for(60), "yellow")
        self.assertEqual(oc.colour_for(59), "red")
        self.assertEqual(oc.colour_for(None), "unscored")
        self.assertEqual(oc.round_half_up(79.5), 80)
        self.assertEqual(oc.round_half_up(59.49), 59)

    def test_tie_order(self):
        tie = {"density": 10, "words": 10, "noise": 10, "structure": 10, "text_layer": 10}
        self.assertEqual(oc.pick_reason(tie, {}), "text_layer")
        del tie["text_layer"]
        self.assertEqual(oc.pick_reason(tie, {}), "structure")
        del tie["structure"]
        self.assertEqual(oc.pick_reason(tie, {}), "words")
        del tie["words"]
        self.assertEqual(oc.pick_reason(tie, {}), "density")

    def test_noise_reason_names_the_largest_part(self):
        points = {"density": 0, "words": 0, "noise": 12}
        self.assertEqual(oc.pick_reason(points, {"symbols": 0.01, "split": 0.05, "confusion": 0.02}),
                         "noise_split")
        self.assertEqual(oc.pick_reason(points, {"symbols": 0.03, "split": 0.03, "confusion": 0.0}),
                         "noise_symbols")


class Maps(unittest.TestCase):

    def test_owner_missing_from_map_is_other_and_none_is_unowned(self):
        scope_map = {3: "medical", 7: "quotations"}
        self.assertEqual(oc.scope_for(3, scope_map), "medical")
        self.assertEqual(oc.scope_for(99, scope_map), "other")
        self.assertEqual(oc.scope_for(None, scope_map), "unowned")

    def test_maps_require_numeric_ids_and_known_values(self):
        os.environ["OCR_SCORE_KIND_MAP"] = '{"4": "lab", "9": "summary"}'
        self.assertEqual(oc.json_map("OCR_SCORE_KIND_MAP", oc.KINDS), {4: "lab", 9: "summary"})
        for bad in ('{"Exam": "lab"}', '{"4": "blood"}', "[]", "not json", ""):
            os.environ["OCR_SCORE_KIND_MAP"] = bad
            with self.subTest(bad=bad), self.assertRaises(oc.ConfigError):
                oc.json_map("OCR_SCORE_KIND_MAP", oc.KINDS)
        del os.environ["OCR_SCORE_KIND_MAP"]

    def test_kind_from_category_tag_before_type(self):
        kind_map, tag_map = {1: "lab", 3: "summary"}, {6: "lab", 5: "imaging"}
        self.assertEqual(oc.kind_for({"document_type": 1, "tags": [5, 99]}, kind_map, tag_map), "imaging")
        self.assertEqual(oc.kind_for({"document_type": 1, "tags": [6, 5]}, kind_map, tag_map), "lab")
        self.assertEqual(oc.kind_for({"document_type": 3, "tags": [99]}, kind_map, tag_map), "summary")
        self.assertEqual(oc.kind_for({"document_type": 42, "tags": []}, kind_map, tag_map), "other")
        self.assertEqual(oc.kind_for({"document_type": None}, kind_map, {}), "other")

    def test_optional_tag_map(self):
        os.environ.pop("OCR_SCORE_KIND_TAG_MAP", None)
        self.assertEqual(oc.json_map("OCR_SCORE_KIND_TAG_MAP", oc.KINDS, required=False), {})

    def test_source(self):
        self.assertEqual(oc.source_for("application/pdf", "text layer of the report"), "born_digital")
        self.assertEqual(oc.source_for("application/pdf", ""), "scan")
        self.assertEqual(oc.source_for("application/pdf", None), "scan")
        self.assertEqual(oc.source_for("image/jpeg", None), "image")
        self.assertEqual(oc.source_for("message/rfc822", None), "other_format")


class TermLists(unittest.TestCase):

    def test_image_only_list(self):
        with tempfile.TemporaryDirectory() as root:
            os.environ["OCR_SCORE_CONFIG"] = root
            try:
                self.assertEqual(oc.load_image_only(), set())
                with open(os.path.join(root, "image-only.txt"), "w") as handle:
                    handle.write("# mostly image\n12\n34  # pictures only\n\n")
                self.assertEqual(oc.load_image_only(), {12, 34})
                with open(os.path.join(root, "image-only.txt"), "w") as handle:
                    handle.write("12\nreport\n")
                with self.assertRaises(oc.ConfigError):
                    oc.load_image_only()
            finally:
                del os.environ["OCR_SCORE_CONFIG"]

    def test_missing_or_empty_required_term_list_fails(self):
        with tempfile.TemporaryDirectory() as root:
            os.environ["OCR_SCORE_CONFIG"] = root
            try:
                with self.assertRaises(oc.ConfigError):
                    oc.load_lexicons()
                for scope in ("medical", "quotations"):
                    with open(os.path.join(root, f"lexicon-{scope}.tsv"), "w") as handle:
                        handle.write("# only a comment\n")
                with self.assertRaises(oc.ConfigError):
                    oc.load_lexicons()
                for scope in ("medical", "quotations"):
                    with open(os.path.join(root, f"lexicon-{scope}.tsv"), "w") as handle:
                        handle.write("other\tflete\n")
                self.assertEqual(set(oc.load_lexicons()), {"medical", "quotations"})
            finally:
                del os.environ["OCR_SCORE_CONFIG"]

    def test_malformed_line_fails(self):
        with self.assertRaises(oc.ConfigError):
            oc.parse_lexicon(io.StringIO("glucosa\n"))
        with self.assertRaises(oc.ConfigError):
            oc.parse_lexicon(io.StringIO("enzyme\tglucosa\n"))


class BaselineAndChange(unittest.TestCase):

    def result(self, score):
        return oc.Result(score=score, colour=oc.colour_for(score))

    def test_first_score_becomes_the_baseline_and_is_never_overwritten(self):
        baselines = {}
        self.assertEqual(oc.update_baselines(baselines, {5: self.result(40)}, "t1"), 1)
        self.assertEqual(oc.update_baselines(baselines, {5: self.result(95)}, "t2"), 0)
        self.assertEqual(baselines["5"]["score"], 40)
        self.assertEqual(baselines["5"]["at"], "t1")

    def test_unscored_document_gets_no_baseline(self):
        baselines = {}
        oc.update_baselines(baselines, {5: oc.Result()}, "t1")
        self.assertEqual(baselines, {})

    def test_document_read_again_by_ai_counts_as_improved_or_worse(self):
        baseline = {"score": 40, "colour": "red", "version": oc.SCORE_VERSION}
        self.assertEqual(oc.change_for(baseline, "green"), "improved")
        self.assertEqual(oc.change_for(baseline, "red"), "same")
        self.assertEqual(oc.change_for({**baseline, "colour": "green"}, "yellow"), "worse")

    def test_other_score_version_is_not_comparable(self):
        baseline = {"score": 40, "colour": "red", "version": oc.SCORE_VERSION - 1}
        self.assertEqual(oc.change_for(baseline, "green"), "not_comparable")
        self.assertEqual(oc.change_for(None, "green"), "not_comparable")
        self.assertEqual(oc.change_for({**baseline, "version": oc.SCORE_VERSION}, "unscored"), "not_comparable")

    def test_baseline_reset_records_who_and_when(self):
        with tempfile.TemporaryDirectory() as root:
            os.environ["OCR_SCORE_REPORTS"] = root
            try:
                os.makedirs(os.path.join(root, "reports"))
                with open(os.path.join(root, "baselines.json"), "w") as handle:
                    json.dump({"5": {"score": 40, "colour": "red", "version": oc.SCORE_VERSION,
                                     "at": "t1", "set_by": "first run"}}, handle)
                with open(os.path.join(root, "reports", "ocr-score-20261211T000000Z.csv"), "w") as handle:
                    handle.write("document_id,current_score,current_colour\n5,88,green\n")
                self.assertEqual(oc.command_baseline_reset(["owner", "5"]), 0)
                with open(os.path.join(root, "baselines.json")) as handle:
                    baseline = json.load(handle)["5"]
                self.assertEqual((baseline["score"], baseline["colour"], baseline["set_by"]),
                                 (88, "green", "reset by owner"))
                with self.assertRaises(oc.ConfigError):
                    oc.command_baseline_reset(["owner", "6"])
            finally:
                del os.environ["OCR_SCORE_REPORTS"]


class Metrics(unittest.TestCase):

    def render(self):
        documents = {1: ("medical", "lab", "born_digital"), 2: ("quotations", "other", "scan"),
                     3: ("unowned", "other", "image"), 4: ("other", "imaging", "image"),
                     5: ("medical", "monitoring", "image")}
        signals = oc.Signals(density=0.5, words=1, noise=0.1, structure=0.0, text_layer=0.95)
        results = {1: oc.Result(score=41, colour="red", reason="structure", signals=signals),
                   2: oc.Result(score=95, colour="green", reason="words"),
                   3: oc.Result(),
                   4: oc.Result(score=90, colour="green", reason="density"),
                   5: oc.Result(score=100, colour="green")}
        baselines = {"1": {"score": 38, "colour": "red", "version": 1},
                     "2": {"score": 95, "colour": "green", "version": 1},
                     "4": {"score": 50, "colour": "red", "version": 1}}
        changes = {1: "same", 2: "same", 3: "not_comparable", 4: "improved", 5: "not_comparable"}
        return oc.render_metrics(documents, results, baselines, changes)

    def test_only_allowed_labels_and_document_numbers(self):
        text = self.render()
        oc.validate_metrics(text)
        self.assertIn('homelab07_paperless_ocr_score_document_score{document_id="1",scope="medical",'
                      'kind="lab",series="current"} 41', text)
        self.assertIn('document_id="4"', text)       # green but improved
        self.assertNotIn('document_id="2"', text)    # green and unchanged
        self.assertNotIn('document_id="3"', text)    # unscored
        self.assertIn('homelab07_paperless_ocr_score_documents{scope="unowned",series="current",'
                      'colour="unscored"} 1', text)

    def test_ai_state_publishes_a_green_document_and_labels_it(self):
        """Sprint 024, AR-10: a document read by AI stays visible even when green."""
        documents = {2: ("medical", "lab", "born_digital"), 6: ("medical", "lab", "scan")}
        results = {2: oc.Result(score=95, colour="green"), 6: oc.Result(score=70, colour="yellow", reason="words")}
        text = oc.render_metrics(documents, results, {}, {2: "same", 6: "same"}, {2: "read", 6: "none"})
        oc.validate_metrics(text)
        self.assertIn('document_info{document_id="2",scope="medical",kind="lab",colour="green",change="same",'
                      'ai_state="read"} 1', text)
        self.assertIn('document_info{document_id="6",scope="medical",kind="lab",colour="yellow",change="same",'
                      'reason="words"} 1', text)

    def test_ai_state_from_tags(self):
        ai_map = {101: "requested", 102: "proposed", 105: "rejected", 106: "read", 107: "failed"}
        self.assertEqual(oc.ai_state_for([7, 106], ai_map), "read")
        self.assertEqual(oc.ai_state_for([106, 101], ai_map), "requested")
        self.assertEqual(oc.ai_state_for([105, 101], ai_map), "rejected")
        self.assertEqual(oc.ai_state_for([107, 102], ai_map), "failed")
        self.assertEqual(oc.ai_state_for([7], ai_map), "none")
        self.assertEqual(oc.ai_state_for(None, {}), "none")
        with self.assertRaises(oc.LabelError):
            oc.validate_metrics('homelab07_paperless_ocr_score_document_info{document_id="1",ai_state="accepted"} 1')

    def test_signals_of_a_document_to_act_on(self):
        text = self.render()
        prefix = 'homelab07_paperless_ocr_score_document_signal{document_id="1",scope="medical",kind="lab",'
        for signal, value in (("density", 50), ("words", 100), ("noise", 90), ("structure", 0),
                              ("text_layer", 95)):
            self.assertIn(f'{prefix}signal="{signal}"}} {value}', text)
        self.assertNotIn('document_signal{document_id="4"', text)   # no signals kept

    def test_format_and_score_bands(self):
        text = self.render()
        name = "homelab07_paperless_ocr_score_"
        self.assertIn(f'{name}format_documents{{scope="medical",format="monitoring",colour="green"}} 1', text)
        self.assertIn(f'{name}format_documents{{scope="medical",format="image",colour="green"}} 0', text)
        self.assertIn(f'{name}format_documents{{scope="unowned",format="image",colour="unscored"}} 1', text)
        self.assertIn(f'{name}score_band_documents{{scope="medical",band="40"}} 1', text)
        self.assertIn(f'{name}score_band_documents{{scope="medical",band="100"}} 1', text)
        self.assertIn(f'{name}score_band_documents{{scope="other",band="90"}} 1', text)
        self.assertEqual(sum(int(line.rsplit(" ", 1)[1]) for line in text.splitlines()
                             if line.startswith(f"{name}score_band_documents{{")), 4)   # unscored left out

    def test_label_check_rejects_other_labels_and_values(self):
        bad = [
            'homelab07_paperless_ocr_score_documents{title="x"} 1',
            'homelab07_paperless_ocr_score_documents{scope="clinic"} 1',
            'homelab07_paperless_ocr_score_format_documents{format="pdf"} 1',
            'homelab07_paperless_ocr_score_score_band_documents{band="57"} 1',
            'homelab07_paperless_ocr_score_document_signal{signal="title"} 1',
            'homelab07_paperless_ocr_score_document_score{document_id="12a"} 1',
            'homelab07_paperless_ocr_score_documents{document_id="12"} 1',
            'homelab07_other_metric 1',
        ]
        for line in bad:
            with self.subTest(line=line), self.assertRaises(oc.LabelError):
                oc.validate_metrics(line + "\n")


class FakeClock:
    """Replaces time.monotonic and pause: waiting only moves the clock."""

    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now


class Stop(Exception):
    pass


class Watcher(unittest.TestCase):
    """The schedule of OS-14, without waiting and without Paperless."""

    def watch(self, states, results=(), until=3):
        """states: (from second, state or ApiError). Returns the seconds of each run."""
        clock, runs, results = FakeClock(), [], list(results)
        start = clock.now

        def state(_api):
            value = [v for at, v in states if clock.now - start >= at][-1]
            if isinstance(value, Exception):
                raise value
            return value

        def score():
            runs.append(round(clock.now - start))
            if len(runs) >= until:
                raise Stop
            return results.pop(0) if results else 0

        def pause(duration):
            clock.now += duration

        saved = {n: getattr(oc, n) for n in ("documents_state", "command_score", "pause", "heartbeat", "log", "time")}
        oc.documents_state, oc.command_score, oc.pause = state, score, pause
        oc.heartbeat, oc.log, oc.time = lambda: None, lambda _m: None, clock
        try:
            with self.assertRaises(Stop):
                oc.command_watch()
        finally:
            for name, value in saved.items():
                setattr(oc, name, value)
        return runs

    def test_without_changes_it_runs_at_start_and_once_a_day(self):
        self.assertEqual(self.watch([(0, "a")]), [0, 86400, 172800])

    def test_a_change_is_scored_after_the_hourly_check_and_the_settle_time(self):
        self.assertEqual(self.watch([(0, "a"), (4000, "b")], until=2), [0, 7200 + 120])

    def test_it_waits_while_documents_keep_changing(self):
        self.assertEqual(self.watch([(0, "a"), (3600, "b"), (3700, "c"), (3800, "d")], until=2), [0, 3600 + 360])

    def test_an_outage_during_a_check_is_not_a_failed_run(self):
        down = oc.ApiError("down")
        self.assertEqual(self.watch([(0, "a"), (3600, down), (7300, "b")], until=2), [0, 10800 + 120])

    def test_a_failed_run_is_retried(self):
        self.assertEqual(self.watch([(0, "a")], results=[75, 0]), [0, 600, 600 + 86400])

    def test_it_waits_for_paperless_after_a_start(self):
        self.assertEqual(self.watch([(0, oc.ApiError("down")), (45, "a")], until=1), [50])
        # It gives up after the startup wait, and then the run reports the failure.
        self.assertEqual(self.watch([(0, oc.ApiError("down"))], until=1), [600])
        self.assertEqual(self.watch([(0, oc.ApiError("refused", 401))], until=1), [0])


class RunStatus(unittest.TestCase):

    def run_score(self, outcome):
        def score():
            if outcome:
                raise outcome
        saved, oc.score_documents = oc.score_documents, score
        saved_log, oc.log = oc.log, lambda _m: None
        try:
            return oc.command_score()
        finally:
            oc.score_documents, oc.log = saved, saved_log

    def test_status_is_published_and_a_failure_keeps_the_last_success(self):
        with tempfile.TemporaryDirectory() as root:
            os.environ["OCR_SCORE_REPORTS"] = os.environ["OCR_SCORE_METRICS"] = root
            try:
                def metrics():
                    with open(os.path.join(root, oc.STATUS_FILE)) as handle:
                        return dict(line.split() for line in handle if not line.startswith("#"))
                name = "homelab07_paperless_ocr_score_last_"
                self.assertEqual(self.run_score(oc.ApiError("down")), 75)
                self.assertEqual((metrics()[name + "status"], metrics()[name + "success_timestamp_seconds"]), ("0", "0"))
                self.assertEqual(self.run_score(None), 0)
                success = metrics()[name + "success_timestamp_seconds"]
                self.assertEqual(metrics()[name + "status"], "1")
                for error, status in ((oc.ConfigError("x"), 3), (oc.LabelError("x"), 4), (ValueError("x"), 1)):
                    self.assertEqual(self.run_score(error), status)
                    self.assertEqual(metrics()[name + "status"], "0")
                    self.assertEqual(metrics()[name + "success_timestamp_seconds"], success)
            finally:
                del os.environ["OCR_SCORE_REPORTS"], os.environ["OCR_SCORE_METRICS"]

    def test_losing_paperless_halfway_fails_the_run(self):
        class Api:
            def __init__(self, status):
                self.status = status

            def all_results(self, *_args, **_query):
                return [{"id": 1, "content": "texto", "mime_type": "application/pdf"}]

            def download_original(self, *_args):
                raise oc.ApiError("x", self.status)

        saved, oc.load_known_words = oc.load_known_words, lambda _c: set()
        try:
            with tempfile.TemporaryDirectory() as work:
                for status in (None, 502):
                    with self.assertRaises(oc.ApiError):
                        oc.score_all(Api(status), {}, {}, {}, {}, work, 100)
                for status in (404, 413):
                    rows = oc.score_all(Api(status), {}, {}, {}, {}, work, 100)
                    self.assertEqual(rows[1].result.colour, "unscored")
        finally:
            oc.load_known_words = saved


class Workflow(unittest.TestCase):

    def test_contract(self):
        good = {"enabled": True,
                "triggers": [{"type": 2, "sources": [1, 2, 3, 4], "filter_has_tags": []}],
                "actions": [{"type": 1, "assign_view_users": [7], "assign_owner": None}]}
        self.assertTrue(oc.workflow_ok(good, 7))
        self.assertFalse(oc.workflow_ok({**good, "enabled": False}, 7))
        self.assertFalse(oc.workflow_ok(good, 8))
        widened = {**good, "actions": [{"type": 1, "assign_view_users": [7], "assign_change_users": [7]}]}
        self.assertFalse(oc.workflow_ok(widened, 7))
        narrowed = {**good, "triggers": [{"type": 2, "sources": [2]}]}
        self.assertFalse(oc.workflow_ok(narrowed, 7))


if __name__ == "__main__":
    unittest.main()
