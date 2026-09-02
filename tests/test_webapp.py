import unittest
from unittest.mock import patch

import webapp


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.client = webapp.create_app().test_client()

    def test_index_renders(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("我的运程".encode(), response.data)
        self.assertIn("自定义测算".encode(), response.data)

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.get_json(), {"status": "ok"})
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    @patch("webapp.fortune.generate")
    def test_default_fortune_hides_debug(self, generate):
        generate.return_value = {
            "date": "2026-08-27",
            "areas": {},
            "debug": {"private": True},
        }
        response = self.client.get("/api/fortune?date=2026-08-27")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("debug", response.get_json())

    @patch("webapp.fortune.generate")
    def test_area_order_is_preserved(self, generate):
        generate.return_value = {
            "areas": {"工作": {}, "人际": {}, "财运": {}},
        }
        response = self.client.get("/api/fortune")
        self.assertEqual(list(response.get_json()["areas"]), ["工作", "人际", "财运"])

    def test_custom_fortune_does_not_persist_profile_or_run(self):
        payload = {
            "birth_date": "1990-06-15",
            "birth_time": "08:30",
            "gender": "male",
            "target_date": "2026-08-27",
        }
        with (patch("webapp.fortune.save_profile") as save_profile,
              patch("webapp.fortune.generate") as generate):
            response = self.client.post("/api/fortune/custom", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("debug", response.get_json())
        save_profile.assert_not_called()
        generate.assert_not_called()

    def test_custom_rejects_invalid_input(self):
        response = self.client.post("/api/fortune/custom", json={
            "birth_date": "not-a-date",
            "birth_time": "25:00",
            "gender": "unknown",
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())


if __name__ == "__main__":
    unittest.main()
