import asyncio
import logging
import os
import shutil
import tempfile
import unittest

EXPECTED_COMMAND_GROUPS = {"chores", "choresadmin", "choreshelp"}
EXPECTED_COGS = {"ChoresCog", "AdminCog", "HelpCog"}


class BotSmokeTest(unittest.TestCase):
    """Loads every cog against the installed discord.py without connecting to Discord."""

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

    def test_cogs_load_and_register_slash_commands(self):
        import json

        from src.main import ChoresBot

        async def load_everything():
            with open("config.json", encoding="utf-8") as f:
                bot = ChoresBot(json.load(f), "test-token")
            for extension in ("src.cogs.chores", "src.cogs.admin", "src.cogs.help"):
                await bot.load_extension(extension)
            registered_groups = {command.name for command in bot.tree.get_commands()}
            registered_cogs = set(bot.cogs)
            await bot.close()
            return registered_groups, registered_cogs

        registered_groups, registered_cogs = asyncio.run(load_everything())
        self.assertEqual(EXPECTED_COMMAND_GROUPS, registered_groups)
        self.assertEqual(EXPECTED_COGS, registered_cogs)


if __name__ == "__main__":
    unittest.main()
