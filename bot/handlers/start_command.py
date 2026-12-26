import time

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from bot import my_cache
from bot.handlers.common import build_sorteo_markup, send_sorteo, send_welcome_card
from bot.logger import logger
from bot.settings import COOLDOWN_SECONDS, GIST_URL, MAX_EVENT_BYTES
from bot.utils import get_event_text


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user or not update.effective_chat:
        return

    if my_cache.is_duplicate_update(update.update_id):
        return

    if context.args and context.args[0] == "sorteo":
        await send_sorteo(update, context)
        return

    user = update.effective_user
    now = time.monotonic()
    my_cache.prune_cooldowns(now)
    last_used = my_cache.get_last_used(user.id)

    if last_used is not None:
        remaining = COOLDOWN_SECONDS - (now - last_used)
        if remaining > 0:
            secs_left = int(remaining) + 1
            if secs_left >= 60:
                mins, secs = divmod(secs_left, 60)
                espera = f"{mins}m {secs}s" if secs else f"{mins}m"
            else:
                espera = f"{secs_left}s"

            await update.message.reply_text(
                f"Ya pediste tu tarjeta hace poco. Vuelve a intentar en {espera}."
            )
            return

    my_cache.set_cooldown(user.id, now)
    try:
        event_text = await get_event_text(GIST_URL, MAX_EVENT_BYTES)
        markup = build_sorteo_markup(context.bot.username) if event_text else None
        await send_welcome_card(update, context, user, markup)
    except TelegramError as e:
        my_cache.pop_cooldown(user.id)
        logger.warning("No se pudo enviar tarjeta de /start a %s: %s", user.id, e)
