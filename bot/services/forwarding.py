from aiogram import Bot
from aiogram.types import Message
from bot.services.repository import add_log

SUPPORTED = {"text", "photo", "video", "document", "audio", "voice", "sticker", "animation", "video_note", "contact", "location"}
def content_type(message: Message) -> str:
    for kind in SUPPORTED:
        if getattr(message, kind, None) is not None: return kind
    return "unsupported"
async def forward_anonymously(bot: Bot, db, message: Message, recipient_id: int, reply_to_log_id=None):
    kind=content_type(message)
    if kind == "unsupported": return None
    from bot.services.features import preferences
    from bot.services.v4 import silent
    copied=await bot.copy_message(chat_id=recipient_id, from_chat_id=message.chat.id, message_id=message.message_id, disable_notification=await silent(db,recipient_id))
    return await add_log(
        db, message.from_user.id, recipient_id, message.message_id, kind,
        reply_to=reply_to_log_id, sender_username=message.from_user.username,
        sender_first_name=message.from_user.first_name, sender_last_name=message.from_user.last_name,
        sender_language_code=message.from_user.language_code, text=message.text,
        caption=message.caption, message_thread_id=message.message_thread_id,
        reply_to_message_id=message.reply_to_message.message_id if message.reply_to_message else None,
    )


async def copy_to_moderation_channel(bot: Bot, message: Message, channel_id: int) -> bool:
    """Copy only explicitly approved content, without forwarding attribution."""
    import logging
    logger = logging.getLogger(__name__)
    if not channel_id:
        return False
    try:
        chat = await bot.get_chat(channel_id)
        if chat.type != 'channel' or chat.username or getattr(chat, 'active_usernames', None) or getattr(chat, 'linked_chat_id', None):
            logger.warning('Moderation copy skipped: destination must be a private channel without a linked discussion group')
            return False
        await bot.copy_message(chat_id=channel_id, from_chat_id=message.chat.id,
                               message_id=message.message_id, protect_content=True)
        return True
    except Exception as exc:
        logger.warning('Moderation channel copy failed (%s)', type(exc).__name__)
        return False
