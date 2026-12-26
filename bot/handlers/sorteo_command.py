from telegram import Update
from telegram.ext import ContextTypes

from bot import my_cache
from bot.handlers.common import send_sorteo


async def sorteo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_chat:
        return

    if my_cache.is_duplicate_update(update.update_id):
        return

    await send_sorteo(update, context)
