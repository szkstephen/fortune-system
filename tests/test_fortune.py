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
            self.assertIn("text", result["areas"][area])
            self.assertGreaterEqual(result["areas"][area]["score"], 1)
            self.assertLessEqual(result["areas"][area]["score"], 5)
        self.assertIn("debug", result)
        self.assertEqual(result["debug"]["birth_pillars"],
                         ["庚午", "壬午", "辛亥", "壬辰"])

    def test_aspects_have_valid_shape(self):
        result = fortune._astrology_result(EXAMPLE_PROFILE, date(2026, 8, 13))
        self.assertIn("太阳", result["natal"])
        self.assertIn("月亮", result["transit"])
        for aspect in result["aspects"]:
            self.assertIn(aspect["aspect"],
                          {"合相", "六合", "刑相", "拱相", "对冲"})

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
