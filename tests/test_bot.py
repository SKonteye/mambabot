import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from telegram_claude_bot import bot


def message(text, user=17, chat=17, kind="private"):
    return {"message": {"text": text, "date": int(time.time()), "from": {"id": user, "is_bot": False},
                        "chat": {"id": chat, "type": kind}}}


class Tests(unittest.TestCase):
    def setUp(self):
        self.b = bot.Bot(dict(owner=17, name="ExampleBot", token="dummy", since=0), "header")
        self.b.api = Mock(return_value={"message_id": 12})

    def callback(self, key, user=17, mid=12, action="yes:"):
        m = message("prompt")["message"]
        m["message_id"] = mid
        return {"callback_query": {"message": m, "from": {"id": user, "is_bot": False},
                                   "data": action+key, "id": "query"}}

    @patch.object(bot, "post")
    def test_unauthorized(self, post):
        for cmd in list(bot.COMMANDS)+["screenshot","start"]:
            for args in [(22,22,"private"), (17,-1,"group"), (22,17,"private"), (17,18,"private")]:
                self.b.handle(message("/"+cmd+" test", *args))
        self.b.api.assert_not_called()
        post.assert_not_called()
        self.assertIsNone(self.b.pending)

    @patch.object(bot, "request_backup", return_value="ok")
    def test_approval(self, run):
        self.b.handle(message("/backup"))
        key = self.b.pending[0]
        for cb in [self.callback(key, 88), self.callback("wrong"), self.callback(key, mid=22)]:
            self.b.handle(cb)
        run.assert_not_called()
        self.b.handle(self.callback(key))
        self.b.handle(self.callback(key))
        run.assert_called_once()

    @patch.object(bot, "request_backup")
    def test_cancel_timeout(self, run):
        self.b.handle(message("/backup"))
        key = self.b.pending[0]
        with patch.object(time,"monotonic",return_value=self.b.pending[2]+1):
            self.b.handle(self.callback(key))
        self.b.handle(self.callback(key,action="no:"))
        self.b.handle(self.callback(key))
        run.assert_not_called()

    @patch.object(bot, "post")
    def test_no_implicit_transfer(self, post):
        for s in ["hello", "/screenshot", "/claude sample", "/coding@OtherBot sample", "/coding"]:
            self.b.handle(message(s))
        m=message("/coding secret")
        m["message"]["forward_origin"]={"type":"user"}
        self.b.handle(m)
        m=message("/coding old")
        m["message"]["date"]=1
        self.b.handle(m)
        post.assert_not_called()

    @patch.object(bot,"post",return_value={"answer":"sample"})
    def test_default(self, post):
        self.b.handle(message("/coding@ExampleBot Explain print()"))
        post.assert_called_once_with("http://127.0.0.1:15678/webhook/mambabot-coding-v2",
                                     {"task":"Explain print()"}, {"X-Mamba-Key":"header"},215)
        self.assertEqual(self.b.api.call_args.kwargs["text"],"sample")

    @patch.object(bot,"post",return_value={"content":[{"type":"text","text":"ok"}]})
    def test_optional_claude(self, post):
        self.b.claude = {"key":"fake","model":"sample"}
        self.b.handle(message("/claude sample"))
        self.assertEqual(post.call_args.args[0],"https://api.anthropic.com/v1/messages")
        self.assertNotIn("tools",post.call_args.args[1])

    def test_private_chat_only(self):
        self.b.handle(message("/start"))
        self.assertEqual(self.b.api.call_args.kwargs["chat_id"],17)
        self.assertIn("/coding", self.b.api.call_args.kwargs["text"])


if __name__=="__main__":
    unittest.main()
