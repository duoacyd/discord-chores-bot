import json
import os
import tempfile
import unittest

from src.utils.schedule_manager import ScheduleManager


class StubConfigManager:
    def __init__(self, data_file):
        self.data_file = data_file

    def get_schedule_data_file(self):
        return self.data_file


class MessageCachePersistenceTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.data_file = os.path.join(self.directory.name, "schedule_data.json")

    def tearDown(self):
        self.directory.cleanup()

    def test_cache_survives_restart(self):
        manager = ScheduleManager(StubConfigManager(self.data_file))
        manager.save_message_cache({1234567890123456789: ("Záchod", "Roman")})

        restarted = ScheduleManager(StubConfigManager(self.data_file))
        self.assertEqual({1234567890123456789: ("Záchod", "Roman")}, restarted.get_message_cache())

    def test_legacy_data_file_without_cache_loads_empty(self):
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump({"current_assignments": {"Záchod": "Roman"}, "rotation_indices": {"Záchod": 2}}, f)

        manager = ScheduleManager(StubConfigManager(self.data_file))
        self.assertEqual({}, manager.get_message_cache())
        self.assertEqual({"Záchod": "Roman"}, manager.get_current_assignments())

    def test_save_leaves_no_temp_file_and_valid_json(self):
        manager = ScheduleManager(StubConfigManager(self.data_file))
        manager.save_message_cache({1: ("Sklo", "Denis")})

        self.assertEqual(["schedule_data.json"], os.listdir(self.directory.name))
        with open(self.data_file, encoding="utf-8") as f:
            self.assertEqual({"1": ["Sklo", "Denis"]}, json.load(f)["message_cache"])

    def test_reset_clears_cache(self):
        manager = ScheduleManager(StubConfigManager(self.data_file))
        manager.save_message_cache({1: ("Sklo", "Denis")})
        manager.reset_schedule()

        self.assertEqual({}, ScheduleManager(StubConfigManager(self.data_file)).get_message_cache())


if __name__ == "__main__":
    unittest.main()
