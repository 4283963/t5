#!/usr/bin/env python3
import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import app as app_module


class GameLogicTests(unittest.TestCase):
    def setUp(self):
        self.state = app_module.new_game_state()
        self.state["visited"].add(self.state["current_room"])

    def test_start_in_entrance(self):
        self.assertEqual(self.state["current_room"], "entrance_hall")
        self.assertIn("torch", self.state["items_in_rooms"]["entrance_hall"])

    def test_move_to_corridor(self):
        res = app_module.process_command(self.state, "往北走")
        self.assertTrue(res["ok"])
        self.assertEqual(self.state["current_room"], "corridor")

    def test_take_and_drop(self):
        res = app_module.process_command(self.state, "拿 火把")
        self.assertTrue(res["ok"])
        self.assertIn("torch", self.state["inventory"])
        self.assertNotIn("torch", self.state["items_in_rooms"]["entrance_hall"])

        res = app_module.process_command(self.state, "丢 火把")
        self.assertTrue(res["ok"])
        self.assertNotIn("torch", self.state["inventory"])
        self.assertIn("torch", self.state["items_in_rooms"]["entrance_hall"])

    def test_locked_basement(self):
        self.state["current_room"] = "corridor"
        res = app_module.process_command(self.state, "往西")
        self.assertTrue(res["ok"])
        self.assertEqual(self.state["current_room"], "basement_door")

        res = app_module.process_command(self.state, "向下")
        self.assertFalse(res["ok"])
        self.assertEqual(self.state["current_room"], "basement_door")

        self.state["inventory"].append("key")
        res = app_module.process_command(self.state, "往下")
        self.assertTrue(res["ok"])
        self.assertEqual(self.state["current_room"], "basement")
        self.assertNotIn("key", self.state["inventory"])

    def test_unknown_command(self):
        res = app_module.process_command(self.state, "跳舞")
        self.assertFalse(res["ok"])

    def test_help(self):
        res = app_module.process_command(self.state, "help")
        self.assertTrue(res["ok"])
        self.assertIn("可用指令", res["message"])

    def test_ending(self):
        res = app_module.process_command(self.state, "往南")
        self.assertTrue(res["ok"])
        self.assertEqual(self.state["current_room"], "outside")
        self.assertTrue(self.state["ended"])


class FlaskApiTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

    def test_index(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)

    def test_new_game_and_command(self):
        r = self.client.post("/api/new")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn("game_id", data)
        self.assertIn("入口", data["scene"])

        r = self.client.post(
            "/api/command",
            json={"game_id": data["game_id"], "command": "往北走"},
        )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["ok"])


if __name__ == "__main__":
    unittest.main()
