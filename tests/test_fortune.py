import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fortune


EXAMPLE_PROFILE = {
    "birth_local": "1990-06-15T08:30:00",
    "birth_timezone": "Asia/Shanghai",
    "birth_city": "上海",
    "latitude": 31.2304,
    "longitude": 121.4737,
    "gender": "female",
    "time_precision": "08:30",
}


class FortuneTests(unittest.TestCase):
    def test_full_analysis_has_all_life_areas(self):
        result = fortune._full_analysis(EXAMPLE_PROFILE, date(2026, 8, 13))
        self.assertIn("areas", result)
        self.assertIn("yi", result)
        self.assertIn("ji", result)
        for area in ("工作", "人际", "财运", "情感", "情绪", "健康"):
            self.assertIn(area, result["areas"])
            self.assertIn("score", result["areas"][area])
            self.assertIn("score_breakdown", result["areas"][area])
            self.assertIn("text", result["areas"][area])
            self.assertGreaterEqual(result["areas"][area]["score"], 1)
            self.assertLessEqual(result["areas"][area]["score"], 5)
        self.assertIn("debug", result)
        self.assertEqual(result["debug"]["birth_pillars"],
                         ["庚午", "壬午", "辛亥", "壬辰"])

    def test_overall_score_calibrates_breadth_adjusted_evidence(self):
        result = fortune._full_analysis(EXAMPLE_PROFILE, date(2026, 8, 13))
        area_mean = (
            sum(area["score"] for area in result["areas"].values()) /
            len(result["areas"])
        )
        breakdown = result["debug"]["overall_breakdown"]
        self.assertEqual(breakdown["area_mean"], fortune._round_to(area_mean, 2))
        evidence = area_mean + breakdown["breadth_adjustment"]
        expected, percentile = fortune._reference_calibration(
            evidence,
            fortune.REFERENCE_CALIBRATION["overall"],
        )
        self.assertEqual(breakdown["evidence_score"],
                         fortune._round_to(evidence, 4))
        self.assertEqual(
            result["overall_score"],
            expected,
        )
        self.assertEqual(breakdown["reference_percentile"], percentile)

    def test_reference_anchor_scores_are_reachable(self):
        anchors = fortune.REFERENCE_CALIBRATION["areas"]["工作"]
        self.assertEqual(fortune._reference_calibration(anchors[2], anchors)[0], 2.0)
        self.assertEqual(fortune._reference_calibration(anchors[3], anchors)[0], 3.0)
        self.assertEqual(fortune._reference_calibration(anchors[4], anchors)[0], 4.0)
        self.assertEqual(fortune._reference_calibration(anchors[5], anchors)[0], 5.0)

    def test_each_area_uses_its_own_reference_anchors(self):
        for area_name, anchors in fortune.REFERENCE_CALIBRATION["areas"].items():
            score, percentile = fortune._reference_calibration(anchors[3], anchors)
            with self.subTest(area=area_name):
                self.assertEqual(score, 3.0)
                self.assertEqual(percentile, 50.0)

    def test_scoring_model_is_independent_of_personal_history(self):
        target = date(2026, 8, 13)
        with_history = dict(EXAMPLE_PROFILE, historical_scores=[1.0, 5.0, 2.0])
        without_history = fortune._full_analysis(EXAMPLE_PROFILE, target)
        ignored_history = fortune._full_analysis(with_history, target)
        self.assertEqual(without_history["overall_score"],
                         ignored_history["overall_score"])
        self.assertEqual(without_history["areas"], ignored_history["areas"])
        self.assertFalse(without_history["scoring_model"]["uses_personal_history"])
        self.assertFalse(
            without_history["scoring_model"]["reference_cohort"]["real_user_data"]
        )

    def test_rounding_contract_is_decimal_half_even(self):
        self.assertEqual(fortune._round_to(0.015, 2), 0.02)
        self.assertEqual(fortune._round_to(0.025, 2), 0.02)
        self.assertEqual(fortune._round_to(-0.015, 2), -0.02)

    def test_gender_selects_traditional_relationship_star(self):
        target = date(2026, 8, 11)
        male = dict(EXAMPLE_PROFILE, gender="male")
        female = dict(EXAMPLE_PROFILE, gender="female")
        male_result = fortune._full_analysis(male, target)
        female_result = fortune._full_analysis(female, target)
        self.assertNotEqual(
            male_result["areas"]["情感"]["score_breakdown"]["bazi"],
            female_result["areas"]["情感"]["score_breakdown"]["bazi"],
        )
        for area in ("工作", "人际", "财运", "情绪", "健康"):
            self.assertEqual(
                male_result["areas"][area]["score"],
                female_result["areas"][area]["score"],
            )

    def test_aspects_have_valid_shape(self):
        result = fortune._astrology_result(EXAMPLE_PROFILE, date(2026, 8, 13))
        self.assertIn("太阳", result["natal"])
        self.assertIn("月亮", result["transit"])
        for aspect in result["aspects"]:
            self.assertIn(aspect["aspect"],
                          {"合相", "六合", "刑相", "拱相", "对冲"})

    def test_branch_element_mapping_uses_standard_dominant_elements(self):
        self.assertEqual(fortune.WUXING_ZHI["辰"], "土")
        self.assertEqual(fortune.WUXING_ZHI["午"], "火")
        self.assertEqual(fortune.WUXING_ZHI["戌"], "土")

    def test_pillar_relations_preserve_duplicate_birth_branches(self):
        relations = fortune._pillar_relations(["子", "子", "午", "卯"], "午")
        self.assertEqual(len(relations), 4)
        self.assertEqual([item["pillar"] for item in relations],
                         ["year", "month", "day", "hour"])
        self.assertIn("冲", relations[0]["relations"])
        self.assertIn("冲", relations[1]["relations"])

    def test_repeated_aspects_are_aggregated_per_transiting_planet(self):
        aspect = {
            "transit": "水星", "natal": "太阳", "aspect": "拱相", "orb": 0,
        }
        single = fortune._astrology_delta({"aspects": [aspect]}, "工作")
        repeated = fortune._astrology_delta({"aspects": [aspect] * 10}, "工作")
        self.assertEqual(single, repeated)
        self.assertEqual(single, 0.2)

    def test_profile_is_encrypted_at_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with (patch.object(fortune, "ROOT", root),
                  patch.object(fortune, "PRIVATE_DIR", root / ".fortune-private"),
                  patch.object(fortune, "PROFILE_PATH",
                               root / ".fortune-private/profile.enc"),
                  patch.object(fortune, "KEY_PATH", root / "key")):
                profile = {"birth_local": EXAMPLE_PROFILE["birth_local"],
                           "gender": "female"}
                fortune.save_profile(profile)
                raw = fortune.PROFILE_PATH.read_bytes()
                self.assertNotIn(b"1990", raw)
                self.assertEqual(fortune.load_profile(), profile)

    def test_render_is_readable(self):
        result = fortune._full_analysis(EXAMPLE_PROFILE, date(2026, 8, 13))
        result["text"] = fortune._render(result)
        self.assertIn("综合运势", result["text"])
        self.assertIn("💼", result["text"])
        self.assertIn("💰", result["text"])
        self.assertIn("宜", result["text"])
        self.assertIn("忌", result["text"])
        self.assertNotIn("十神", result["text"])
        self.assertNotIn("星盘行运", result["text"])
        self.assertNotIn("相位", result["text"])
        self.assertIn("今天", result["text"])
        self.assertGreaterEqual(len(result["areas"]["工作"]["text"]), 45)
        self.assertGreaterEqual(len(result["areas"]["财运"]["text"]), 45)

    def test_area_copy_is_deterministic_and_varies_with_daily_signals(self):
        dates = [date(2026, 8, 1) + fortune.timedelta(days=index)
                 for index in range(14)]
        results = [fortune._full_analysis(EXAMPLE_PROFILE, target)
                   for target in dates]
        repeated = fortune._full_analysis(EXAMPLE_PROFILE, dates[0])
        self.assertEqual(results[0]["areas"], repeated["areas"])
        for area_name in ("工作", "人际", "财运", "情感", "情绪", "健康"):
            texts = [result["areas"][area_name]["text"] for result in results]
            self.assertGreater(
                len(set(texts)),
                1,
                msg=f"{area_name} should reflect different daily signals",
            )
            for result in results:
                area = result["areas"][area_name]
                self.assertTrue(area["evidence"])
                self.assertIn(area["evidence"][0]["text"], area["text"])

    def test_copy_evidence_tracks_score_direction_and_source(self):
        result = fortune._full_analysis(EXAMPLE_PROFILE, date(2026, 8, 31))
        self.assertTrue(result["overall_summary"])
        for area_name, area in result["areas"].items():
            with self.subTest(area=area_name):
                self.assertTrue(area["evidence"])
                for evidence in area["evidence"]:
                    self.assertIn(
                        evidence["source"],
                        {"八字", "关系", "星象", "五行", "综合"},
                    )
                    self.assertIn(
                        evidence["polarity"],
                        {"positive", "negative", "neutral"},
                    )
                breakdown = area["score_breakdown"]
                if area["score"] <= 2.5 and any(
                    breakdown[key] <= -0.08
                    for key in ("bazi", "relations", "astrology")
                ):
                    self.assertIn(
                        "negative",
                        {item["polarity"] for item in area["evidence"]},
                    )

    def test_generate_from_example_json(self):
        example = Path(__file__).resolve().parents[1] / "profile.example.json"
        profile = json.loads(example.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "runs"
            with patch.object(fortune, "RUN_DIR", run_dir):
                result = fortune.generate(date(2026, 8, 13), profile=profile)
            self.assertIn("综合运势", result["text"])
            self.assertTrue((run_dir / "2026-08-13.json").exists())

    def test_init_requires_birth_info(self):
        from argparse import Namespace
        with self.assertRaises(SystemExit):
            fortune.cmd_init(Namespace(
                from_json=None, birth=None, gender=None, city=None,
                lat=None, lon=None, timezone="Asia/Shanghai",
                time_precision=None,
            ))


if __name__ == "__main__":
    unittest.main()
