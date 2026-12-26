from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from bot import my_cache
from bot.handlers.common import build_sorteo_markup, send_welcome_card
from bot.logger import logger
from bot.settings import GIST_URL, MAX_EVENT_BYTES
from bot.utils import get_event_text


async def welcome(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.new_chat_members:
        return

    if my_cache.is_duplicate_update(update.update_id):
        return

    event_text = await get_event_text(GIST_URL, MAX_EVENT_BYTES)
    markup = build_sorteo_markup(context.bot.username) if event_text else None

    for member in update.message.new_chat_members:
        if member.is_bot:
            continue
        try:
            await send_welcome_card(update, context, member, markup)
        except TelegramError as e:
            logger.warning("No se pudo dar bienvenida a %s: %s", member.id, e)
