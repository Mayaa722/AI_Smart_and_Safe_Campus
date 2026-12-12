import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

import schedule_tools
from server import SAFE_RISK_FALLBACK_REPLY, app

TZ_PLUS_2 = timezone(timedelta(hours=2))
# Fixed fake "now": Saturday 2026-12-12 at 01:10 +02:00
FAKE_NOW = datetime(2026, 12, 12, 1, 10, tzinfo=TZ_PLUS_2)


class TestParseValidation(unittest.TestCase):
    def test_valid_and_invalid_items(self):
        raw_json = """```json
        [
          {"title": "Deep Learning", "code": "AIS412", "kind": "class", "day": "Mon", "date": "", "start": "10:30", "end": "12:30"},
          {"title": "Deep Learning quiz", "code": "", "kind": "quiz", "day": "Wed", "date": "", "start": "10:30", "end": ""},
          {"title": "Bad time", "code": "", "kind": "class", "day": "Tue", "date": "", "start": "25:00", "end": "26:00"},
          {"title": "Start after end", "code": "", "kind": "class", "day": "Tue", "date": "", "start": "14:00", "end": "13:00"},
          {"title": "Bad day", "code": "", "kind": "class", "day": "Funday", "date": "", "start": "09:00", "end": "10:00"},
          {"title": "Missing day and date", "code": "", "kind": "assignment", "day": "", "date": "", "start": "", "end": ""},
          {"title": "", "code": "CS101", "kind": "class", "day": "Mon", "date": "", "start": "", "end": ""}
        ]
        ```"""
        items, dropped = schedule_tools.parse_llm_schedule_response(raw_json)
        self.assertEqual(len(items), 2)
        self.assertEqual(dropped, 5)
        self.assertEqual(items[0]["code"], "AIS412")
        self.assertEqual(items[0]["title"], "Deep Learning")
        self.assertTrue(items[0]["id"].startswith("item-"))
        self.assertEqual(items[1]["kind"], "quiz")

    def test_cap_at_60_items(self):
        raw_list = [
            {"title": f"Class {i}", "code": "", "kind": "class", "day": "Mon", "date": "", "start": "09:00", "end": "10:00"}
            for i in range(75)
        ]
        items, dropped = schedule_tools.validate_schedule_items_list(raw_list)
        self.assertEqual(len(items), 60)
        self.assertEqual(dropped, 15)

    def test_invalid_json_raises(self):
        with self.assertRaises(ValueError):
            schedule_tools.parse_llm_schedule_response("not valid json")


class TestTimeHelpers(unittest.TestCase):
    def test_occurrences_and_next_items(self):
        items = [
            {"id": "1", "title": "Deep Learning", "code": "AIS412", "kind": "class", "day": "Sun", "date": "", "start": "10:30", "end": "12:30"},
            {"id": "2", "title": "Deep Learning", "code": "AIS412", "kind": "quiz", "day": "Wed", "date": "", "start": "10:30", "end": ""},
        ]
        nc = schedule_tools.next_class(items, FAKE_NOW)
        self.assertIsNotNone(nc)
        self.assertEqual(nc["start_dt"], datetime(2026, 12, 13, 10, 30, tzinfo=TZ_PLUS_2))

        nd = schedule_tools.next_deadline(items, FAKE_NOW)
        self.assertIsNotNone(nd)
        self.assertEqual(nd["start_dt"], datetime(2026, 12, 16, 10, 30, tzinfo=TZ_PLUS_2))

        line = schedule_tools.build_now_line(items, FAKE_NOW)
        self.assertIn("Today is Saturday 2026-12-12, 01:10.", line)
        self.assertIn("Next class: Sunday 10:30, AIS412 Deep Learning", line)
        self.assertIn("Next deadline: Wednesday 10:30, AIS412 Deep Learning (in 4 days).", line)

    def test_past_class_today_moves_to_next_week(self):
        later_saturday = datetime(2026, 12, 12, 14, 0, tzinfo=TZ_PLUS_2)
        items = [
            {"id": "1", "title": "Saturday Lab", "code": "", "kind": "class", "day": "Sat", "date": "", "start": "10:00", "end": "12:00"},
        ]
        nc = schedule_tools.next_class(items, later_saturday)
        self.assertIsNotNone(nc)
        self.assertEqual(nc["start_dt"].date().isoformat(), "2026-12-19")

    def test_week_wrap_sunday_to_monday(self):
        sunday_evening = datetime(2026, 12, 13, 20, 0, tzinfo=TZ_PLUS_2)
        items = [
            {"id": "1", "title": "Algorithms", "code": "CS301", "kind": "class", "day": "Mon", "date": "", "start": "09:00", "end": "10:30"},
        ]
        nc = schedule_tools.next_class(items, sunday_evening)
        self.assertIsNotNone(nc)
        self.assertEqual(nc["start_dt"].date().isoformat(), "2026-12-14")

    def test_past_deadline_ignored_and_all_day_item(self):
        items = [
            {"id": "1", "title": "Old Homework", "code": "", "kind": "assignment", "day": "", "date": "2026-12-10", "start": "23:59", "end": ""},
            {"id": "2", "title": "Project Proposal", "code": "", "kind": "assignment", "day": "", "date": "2026-12-15", "start": "", "end": ""},
        ]
        nd = schedule_tools.next_deadline(items, FAKE_NOW)
        self.assertIsNotNone(nd)
        self.assertEqual(nd["item"]["title"], "Project Proposal")
        self.assertTrue(nd["all_day"])
        self.assertEqual(schedule_tools.days_until(nd["start_dt"], FAKE_NOW), 3)

    def test_empty_items_now_line(self):
        self.assertEqual(
            schedule_tools.build_now_line([], FAKE_NOW),
            "Today is Saturday 2026-12-12, 01:10.",
        )


class TestButtons(unittest.TestCase):
    def test_no_items_returns_empty(self):
        self.assertEqual(schedule_tools.build_buttons([], FAKE_NOW, chat_is_empty=True), [])

    def test_non_empty_chat_returns_empty(self):
        items = [
            {"id": "1", "title": "DL", "code": "", "kind": "quiz", "day": "Wed", "date": "", "start": "10:30", "end": ""}
        ]
        self.assertEqual(schedule_tools.build_buttons(items, FAKE_NOW, chat_is_empty=False), [])

    def test_only_classes_returns_plan_my_week_only(self):
        items = [
            {"id": "1", "title": "Deep Learning", "code": "AIS412", "kind": "class", "day": "Mon", "date": "", "start": "10:30", "end": "12:30"}
        ]
        btns = schedule_tools.build_buttons(items, FAKE_NOW, chat_is_empty=True)
        self.assertEqual(len(btns), 1)
        self.assertEqual(btns[0]["label"], "Plan my week")
        self.assertEqual(btns[0]["message"], "Help me plan my week.")

    def test_deadline_inside_and_outside_7_days(self):
        # Inside 7 days (Wed 2026-12-16 is 4 days away)
        items_near = [
            {"id": "1", "title": "Deep Learning", "code": "", "kind": "quiz", "day": "Wed", "date": "", "start": "10:30", "end": ""},
            {"id": "2", "title": "DL", "code": "", "kind": "assignment", "day": "Thu", "date": "", "start": "23:59", "end": ""},
        ]
        btns_near = schedule_tools.build_buttons(items_near, FAKE_NOW, chat_is_empty=True)
        self.assertEqual(len(btns_near), 2)
        self.assertEqual(
            btns_near[1]["message"],
            "Help me prepare for my Deep Learning quiz on Wednesday at 10:30.",
        )

        # Outside 7 days (2026-12-25 is 13 days away)
        items_far = [
            {"id": "1", "title": "Final Essay", "code": "", "kind": "assignment", "day": "", "date": "2026-12-25", "start": "", "end": ""},
        ]
        btns_far = schedule_tools.build_buttons(items_far, FAKE_NOW, chat_is_empty=True)
        self.assertEqual(len(btns_far), 1)


class TestEndpoints(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    @patch("server.CloudflareClient")
    def test_parse_endpoint_mocked(self, mock_client_cls):
        mock_instance = mock_client_cls.return_value
        mock_instance.reply.return_value = (
            '[{"title": "Deep Learning", "code": "AIS412", "kind": "class", "day": "Mon", "date": "", "start": "10:30", "end": "12:30"}]'
        )
        res = self.client.post("/api/schedule/parse", json={"text": "Mon 10:30-12:30 AIS412 Deep Learning"})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(len(body["items"]), 1)
        self.assertEqual(body["dropped_count"], 0)

    @patch("server.check_risk", return_value=True)
    def test_parse_endpoint_risk_blocked(self, _mock_risk):
        res = self.client.post("/api/schedule/parse", json={"text": "flagged text"})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["blocked"])
        self.assertEqual(body["reply"], SAFE_RISK_FALLBACK_REPLY)
        self.assertEqual(body["items"], [])

    def test_context_endpoint(self):
        res = self.client.post(
            "/api/context",
            json={
                "items": [
                    {"id": "1", "title": "DL", "code": "", "kind": "assignment", "day": "", "date": "2026-12-15", "start": "", "end": ""}
                ],
                "client_now": "2026-12-12T01:10:00+02:00",
                "chat_is_empty": True,
            },
        )
        self.assertEqual(res.status_code, 200)
        buttons = res.json()["buttons"]
        self.assertEqual(len(buttons), 2)
        self.assertEqual(buttons[1]["message"], "Help me plan my DL assignment due Tuesday.")


if __name__ == "__main__":
    unittest.main()