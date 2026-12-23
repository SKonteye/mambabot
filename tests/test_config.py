import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from telegram_claude_bot.bot import Bot, COMMANDS


class Configuration(unittest.TestCase):
    def test_missing_identity(self):
        for owner in [None, "", "7", False, -1, 0]:
            with self.assertRaises(ValueError):
                Bot({"owner":owner,"token":"dummy"}, "dummy")

    def test_no_host_control(self):
        for cmd in ("screenshot", "exec", "terminal", "shell"):
            self.assertNotIn(cmd, COMMANDS)


if __name__ == "__main__":
    unittest.main()
