import asyncio
import logging
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace

from src.cogs.chores import ChoresCog
from src.utils.strings import BotStrings

BOT_ID = 1


class FakeChannel:
    def __init__(self, messages):
        self.messages = messages

    async def history(self, limit):
        for message in self.messages[:limit]:
            yield message


def message(message_id, author_id, content):
    return SimpleNamespace(id=message_id, author=SimpleNamespace(id=author_id), content=content)


class MessageCacheRestoreTest(unittest.TestCase):
    def setUp(self):
        self.repo_root = os.getcwd()
        self.directory = tempfile.TemporaryDirectory()
        shutil.copy(os.path.join(self.repo_root, "config.example.json"),
                    os.path.join(self.directory.name, "config.json"))
        os.chdir(self.directory.name)
        logging.disable(logging.CRITICAL)

    def tearDown(self):
        logging.disable(logging.NOTSET)
        os.chdir(self.repo_root)
        self.directory.cleanup()

    def build_cog(self, channel):
        bot = SimpleNamespace(user=SimpleNamespace(id=BOT_ID), get_channel=lambda channel_id: channel)
        return ChoresCog(bot)

    def assignment_text(self, cog, chore, flatmate_name):
        flatmate = cog.config_manager.get_flatmate_by_name(flatmate_name)
        return BotStrings.TASK_ASSIGNMENT.format(mention=f"<@{flatmate['discord_id']}>", chore=chore)

    def test_restores_only_current_assignment_messages_from_the_bot(self):
        cog = self.build_cog(FakeChannel([]))
        flatmate_name = cog.config_manager.get_flatmates()[0]["name"]
        text = self.assignment_text(cog, "Záchod", flatmate_name)
        cog.schedule_manager.schedule_data["current_assignments"] = {"Záchod": flatmate_name}

        cog.bot.get_channel = lambda channel_id: FakeChannel([
            message(30, BOT_ID, "unrelated bot message"),
            message(20, 999, text),
            message(10, BOT_ID, text),
        ])
        asyncio.run(cog._restore_message_cache_from_history())

        self.assertEqual({10: ("Záchod", flatmate_name)}, cog.message_cache)

    def test_restored_cache_is_persisted_for_the_next_restart(self):
        cog = self.build_cog(FakeChannel([]))
        flatmate_name = cog.config_manager.get_flatmates()[0]["name"]
        text = self.assignment_text(cog, "Sklo", flatmate_name)
        cog.schedule_manager.schedule_data["current_assignments"] = {"Sklo": flatmate_name}
        cog.bot.get_channel = lambda channel_id: FakeChannel([message(55, BOT_ID, text)])

        asyncio.run(cog._restore_message_cache_from_history())

        self.assertEqual({55: ("Sklo", flatmate_name)}, cog.schedule_manager.get_message_cache())

    def test_newest_message_wins_when_a_chore_was_posted_twice(self):
        cog = self.build_cog(FakeChannel([]))
        flatmate_name = cog.config_manager.get_flatmates()[0]["name"]
        text = self.assignment_text(cog, "Sklo", flatmate_name)
        cog.schedule_manager.schedule_data["current_assignments"] = {"Sklo": flatmate_name}
        cog.bot.get_channel = lambda channel_id: FakeChannel([message(90, BOT_ID, text), message(80, BOT_ID, text)])

        asyncio.run(cog._restore_message_cache_from_history())

        self.assertEqual({90: ("Sklo", flatmate_name)}, cog.message_cache)

    def test_missing_channel_or_assignments_is_a_no_op(self):
        cog = self.build_cog(None)
        asyncio.run(cog._restore_message_cache_from_history())
        cog.schedule_manager.schedule_data["current_assignments"] = {"Sklo": "Nobody"}
        asyncio.run(cog._restore_message_cache_from_history())
        self.assertEqual({}, cog.message_cache)


if __name__ == "__main__":
    unittest.main()
