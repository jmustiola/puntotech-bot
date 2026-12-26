from bot.settings import GIST_URL, MAX_EVENT_BYTES, BUTTON_LABEL, TELEGRAM_MAX_MESSAGE_LEN, MAX_AVATAR_BYTES
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update, User
from telegram.constants import ChatType
from telegram.ext import ContextTypes
from bot.utils import fetch_avatar, make_welcome_card, get_event_text
import asyncio

def user_alias(user: User) -> str:
    return f"@{user.username}" if user.username else (user.first_name or "Usuario")


def build_sorteo_markup(bot_username: str | None) -> InlineKeyboardMarkup | None:
    if not bot_username:
        return None
    bot_url = f"https://t.me/{bot_username}?start=sorteo"
    return InlineKeyboardMarkup([[InlineKeyboardButton(BUTTON_LABEL, url=bot_url)]])


def split_message(text: str, limit: int = TELEGRAM_MAX_MESSAGE_LEN) -> list[str]:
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

async def send_welcome_card(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    user: User,
    markup: InlineKeyboardMarkup | None,
) -> None:
    if not update.message:
        return

    alias = user_alias(user)
    avatar_bytes = await fetch_avatar(context.bot, user.id, MAX_AVATAR_BYTES)
    card = await asyncio.to_thread(make_welcome_card, alias, avatar_bytes)
    await update.message.reply_photo(
        photo=card,
        caption=f"Bienvenido a PuntoTech, {alias}.",
        reply_markup=markup,
    )

async def send_sorteo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_chat:
        return

    text = await get_event_text(GIST_URL, MAX_EVENT_BYTES)
    if not text:
        await update.message.reply_text("No hay un sorteo activo por ahora.")
        return

    if update.effective_chat.type != ChatType.PRIVATE:
        markup = build_sorteo_markup(context.bot.username)
        await update.message.reply_text(
            "Te muestro los detalles del sorteo por privado para no saturar el grupo.",
            reply_markup=markup,
        )
        return

    for chunk in split_message(text):
        await update.message.reply_text(chunk)