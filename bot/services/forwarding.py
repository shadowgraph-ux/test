import secrets

from aiogram import Bot
from aiogram.types import Message
from bot.services.repository import add_log


SUPPORTED = (
    "text",
    "photo",
    "video",
    "document",
    "audio",
    "voice",
    "sticker",
    "animation",
    "video_note",
    "contact",
    "location",
)

CAPTION_TYPES = {"photo", "video", "document", "audio", "voice", "animation"}

ANNOUNCEMENT_HEADERS = (
    "📣✨💌 Новое анонимное сообщение 💌✨📣\n🤫🎭🔒📨🕵️‍♂️🌟💫🎉",
    "🚨💬🖤 Новое анонимное сообщение 🖤💬🚨\n🎭🤐🔐💌📩✨🔥🌙",
    "🌟📨🎀 Новое анонимное сообщение 🎀📨🌟\n🤫🕊️💌🔒✨🎉💫",
    "👀🎭💌 Новое анонимное сообщение 💌🎭👀\n🔐🤫📬🌈⭐️💥🎊",
)


def content_type(message: Message) -> str:
    for kind in SUPPORTED:
        if getattr(message, kind, None) is not None:
            return kind
    return "unsupported"


def _utf16_units(value: str) -> int:
    """Telegram entity offsets and message limits use UTF-16 code units."""
    return len(value.encode("utf-16-le")) // 2


def _shift_entities(entities, prefix: str):
    if not entities:
        return None
    shift = _utf16_units(prefix)
    return [
        entity.model_copy(update={"offset": entity.offset + shift})
        for entity in entities
    ]


def _announcement_header() -> str:
    return secrets.choice(ANNOUNCEMENT_HEADERS)


async def forward_anonymously(bot: Bot, db, message: Message, recipient_id: int, reply_to_log_id=None):
    kind = content_type(message)
    if kind == "unsupported":
        return None

    from bot.services.v4 import silent

    await bot.copy_message(
        chat_id=recipient_id,
        from_chat_id=message.chat.id,
        message_id=message.message_id,
        disable_notification=await silent(db, recipient_id),
    )
    return await add_log(
        db,
        message.from_user.id,
        recipient_id,
        message.message_id,
        kind,
        reply_to=reply_to_log_id,
        sender_username=message.from_user.username,
        sender_first_name=message.from_user.first_name,
        sender_last_name=message.from_user.last_name,
        sender_language_code=message.from_user.language_code,
        text=message.text,
        caption=message.caption,
        message_thread_id=message.message_thread_id,
        reply_to_message_id=message.reply_to_message.message_id if message.reply_to_message else None,
    )


async def copy_to_moderation_channel(bot: Bot, message: Message, channel_id: int) -> bool:
    """Publish approved anonymous content with an emoji-heavy heading."""
    import logging

    logger = logging.getLogger(__name__)
    if not channel_id:
        return False

    try:
        chat = await bot.get_chat(channel_id)
        if chat.type != "channel" or getattr(chat, "linked_chat_id", None):
            logger.warning(
                "Moderation copy skipped: destination must be a channel without a linked discussion group"
            )
            return False

        header = _announcement_header()
        kind = content_type(message)

        if kind == "text" and message.text is not None:
            prefix = header + "\n\n"
            combined_text = prefix + message.text
            if _utf16_units(combined_text) <= 4096:
                await bot.send_message(
                    chat_id=channel_id,
                    text=combined_text,
                    entities=_shift_entities(message.entities, prefix),
                    parse_mode=None,
                    protect_content=True,
                )
            else:
                await bot.send_message(chat_id=channel_id, text=header, protect_content=True)
                await bot.copy_message(
                    chat_id=channel_id,
                    from_chat_id=message.chat.id,
                    message_id=message.message_id,
                    protect_content=True,
                )
            return True

        if kind in CAPTION_TYPES:
            prefix = header + ("\n\n" if message.caption else "")
            combined_caption = prefix + (message.caption or "")
            if _utf16_units(combined_caption) <= 1024:
                await bot.copy_message(
                    chat_id=channel_id,
                    from_chat_id=message.chat.id,
                    message_id=message.message_id,
                    caption=combined_caption,
                    caption_entities=_shift_entities(message.caption_entities, prefix),
                    parse_mode=None,
                    protect_content=True,
                )
            else:
                await bot.send_message(chat_id=channel_id, text=header, protect_content=True)
                await bot.copy_message(
                    chat_id=channel_id,
                    from_chat_id=message.chat.id,
                    message_id=message.message_id,
                    protect_content=True,
                )
            return True

        # Stickers, video notes, contacts and locations cannot carry a caption.
        # Publish the heading immediately before the copied content.
        await bot.send_message(chat_id=channel_id, text=header, protect_content=True)
        await bot.copy_message(
            chat_id=channel_id,
            from_chat_id=message.chat.id,
            message_id=message.message_id,
            protect_content=True,
        )
        return True
    except Exception as exc:
        logger.warning("Moderation channel copy failed (%s)", type(exc).__name__)
        return False
