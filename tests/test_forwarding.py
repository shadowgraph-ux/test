import unittest
from types import SimpleNamespace

from bot.services.forwarding import copy_to_moderation_channel, content_type


def make_message(**overrides):
    values = {
        "text": None,
        "photo": None,
        "video": None,
        "document": None,
        "audio": None,
        "voice": None,
        "sticker": None,
        "animation": None,
        "video_note": None,
        "contact": None,
        "location": None,
        "caption": None,
        "caption_entities": None,
        "entities": None,
        "chat": SimpleNamespace(id=123),
        "message_id": 456,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class FakeBot:
    def __init__(self):
        self.calls = []

    async def get_chat(self, chat_id):
        return SimpleNamespace(type="channel", linked_chat_id=None)

    async def send_message(self, **kwargs):
        self.calls.append(("send_message", kwargs))

    async def copy_message(self, **kwargs):
        self.calls.append(("copy_message", kwargs))


class Forwarding(unittest.IsolatedAsyncioTestCase):
    async def test_photo_is_supported_and_gets_announcement_caption(self):
        bot = FakeBot()
        message = make_message(photo=[object()], caption="Подпись к фото")

        self.assertEqual(content_type(message), "photo")
        self.assertTrue(await copy_to_moderation_channel(bot, message, -1005943478668))

        copied = [kwargs for method, kwargs in bot.calls if method == "copy_message"]
        self.assertEqual(len(copied), 1)
        self.assertIn("Новое анонимное сообщение", copied[0]["caption"])
        self.assertIn("Подпись к фото", copied[0]["caption"])
        self.assertTrue(copied[0]["protect_content"])

    async def test_photo_without_caption_gets_announcement_caption(self):
        bot = FakeBot()
        message = make_message(photo=[object()])

        self.assertTrue(await copy_to_moderation_channel(bot, message, -1005943478668))

        copied = [kwargs for method, kwargs in bot.calls if method == "copy_message"]
        self.assertEqual(len(copied), 1)
        self.assertIn("Новое анонимное сообщение", copied[0]["caption"])

    async def test_text_gets_heading_and_body_in_one_post(self):
        bot = FakeBot()
        message = make_message(text="Текст анонимного сообщения")

        self.assertTrue(await copy_to_moderation_channel(bot, message, -1005943478668))

        sent = [kwargs for method, kwargs in bot.calls if method == "send_message"]
        self.assertEqual(len(sent), 1)
        self.assertIn("Новое анонимное сообщение", sent[0]["text"])
        self.assertIn("Текст анонимного сообщения", sent[0]["text"])
        self.assertTrue(sent[0]["protect_content"])


if __name__ == "__main__":
    unittest.main()
