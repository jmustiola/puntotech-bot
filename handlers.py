import asyncio
from collections import deque
import os
import time
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update, User
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import ContextTypes
from logger import logger
from utils import fetch_avatar, get_event_text, make_welcome_card

MAX_EVENT_BYTES = 64 * 1024
MAX_AVATAR_BYTES = 2 * 1024 * 1024
TELEGRAM_MAX_MESSAGE_LEN = 4096

GIST_URL = os.environ.get("EVENT_GIST_URL", "").strip()

BUTTON_LABEL = "Participar en el sorteo"
COOLDOWN_SECONDS = 300
_card_cooldowns: dict[int, float] = {}
_seen_updates: deque[int] = deque(maxlen=200)


def _is_duplicate_update(update_id: int) -> bool:
    if update_id in _seen_updates:
        return True
    _seen_updates.append(update_id)
    return False


def _prune_cooldowns(now: float) -> None:
    expired = [
        user_id
        for user_id, last_used in _card_cooldowns.items()
        if now - last_used >= COOLDOWN_SECONDS
    ]
    for user_id in expired:
        del _card_cooldowns[user_id]


def _user_alias(user: User) -> str:
    return f"@{user.username}" if user.username else (user.first_name or "Usuario")


def _build_sorteo_markup(bot_username: str | None) -> InlineKeyboardMarkup | None:
    if not bot_username:
        return None
    bot_url = f"https://t.me/{bot_username}?start=sorteo"
    return InlineKeyboardMarkup([[InlineKeyboardButton(BUTTON_LABEL, url=bot_url)]])


def _split_message(text: str, limit: int = TELEGRAM_MAX_MESSAGE_LEN) -> list[str]:
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        split_at = remaining.rfind("\n", 0, limit)
        if split_at <= 0:
            split_at = limit
        chunk = remaining[:split_at].rstrip()
        if chunk:
            chunks.append(chunk)
        remaining = remaining[split_at:].lstrip("\n")
    if remaining:
        chunks.append(remaining)
    return chunks


async def _send_sorteo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_chat:
        return

    text = await get_event_text(GIST_URL, MAX_EVENT_BYTES)
    if not text:
        await update.message.reply_text("No hay un sorteo activo por ahora.")
        return

    if update.effective_chat.type != ChatType.PRIVATE:
        markup = _build_sorteo_markup(context.bot.username)
        await update.message.reply_text(
            "Te muestro los detalles del sorteo por privado para no saturar el grupo.",
            reply_markup=markup,
        )
        return

    for chunk in _split_message(text):
        await update.message.reply_text(chunk)


async def _send_welcome_card(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    user: User,
    markup: InlineKeyboardMarkup | None,
) -> None:
    if not update.message:
        return

    alias = _user_alias(user)
    avatar_bytes = await fetch_avatar(context.bot, user.id, MAX_AVATAR_BYTES)
    card = await asyncio.to_thread(make_welcome_card, alias, avatar_bytes)
    await update.message.reply_photo(
        photo=card,
        caption=f"Bienvenido a PuntoTech, {alias}.",
        reply_markup=markup,
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user or not update.effective_chat:
        return

    if _is_duplicate_update(update.update_id):
        return

    if context.args and context.args[0] == "sorteo":
        await _send_sorteo(update, context)
        return

    user = update.effective_user
    now = time.monotonic()
    _prune_cooldowns(now)
    last_used = _card_cooldowns.get(user.id)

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

    _card_cooldowns[user.id] = now
    try:
        event_text = await get_event_text(GIST_URL, MAX_EVENT_BYTES)
        markup = _build_sorteo_markup(context.bot.username) if event_text else None
        await _send_welcome_card(update, context, user, markup)
    except TelegramError as e:
        _card_cooldowns.pop(user.id, None)
        logger.warning("No se pudo enviar tarjeta de /start a %s: %s", user.id, e)


async def sorteo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_chat:
        return

    if _is_duplicate_update(update.update_id):
        return

    await _send_sorteo(update, context)


async def welcome(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.new_chat_members:
        return

    if _is_duplicate_update(update.update_id):
        return

    event_text = await get_event_text(GIST_URL, MAX_EVENT_BYTES)
    markup = _build_sorteo_markup(context.bot.username) if event_text else None

    for member in update.message.new_chat_members:
        if member.is_bot:
            continue
        try:
            await _send_welcome_card(update, context, member, markup)
        except TelegramError as e:
            logger.warning("No se pudo dar bienvenida a %s: %s", member.id, e)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error(
        "Error no controlado procesando update %s",
        getattr(update, "update_id", update),
        exc_info=context.error,
    )
