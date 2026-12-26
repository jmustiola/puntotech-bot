import time
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from bot import my_cache
from bot.handlers.common import split_message
from bot.logger import logger
from bot.settings import CONTRIBUTE_COOLDOWN_SECONDS, REPOS_URL
from bot.utils import get_repos

MAX_INLINE_BUTTONS = 100


def _format_repos_message(repos: list[dict[str, Any]]) -> str:
    lines = ["Repos disponibles para contribuir:"]
    for repo in repos:
        lines.append(f"\n• {repo['name']}")
        if repo["description"]:
            lines.append(f"  {repo['description']}")
        if repo["tags"]:
            tags_str = " ".join(f"#{tag}" for tag in repo["tags"])
            lines.append(f"  Tags: {tags_str}")
    return "\n".join(lines)


def _build_repos_markup(repos: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(repo["name"], url=repo["url"])]
        for repo in repos[:MAX_INLINE_BUTTONS]
    ]
    return InlineKeyboardMarkup(rows)


def _format_wait(seconds_remaining: float) -> str:
    secs_left = int(seconds_remaining) + 1
    if secs_left >= 60:
        mins, secs = divmod(secs_left, 60)
        return f"{mins}m {secs}s" if secs else f"{mins}m"
    return f"{secs_left}s"


async def contribute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_chat:
        return

    if my_cache.is_duplicate_update(update.update_id):
        return

    chat_id = update.effective_chat.id
    now = time.monotonic()
    my_cache.prune_contribute_cooldowns(now, CONTRIBUTE_COOLDOWN_SECONDS)
    last_used = my_cache.get_contribute_last_used(chat_id)

    if last_used is not None:
        remaining = CONTRIBUTE_COOLDOWN_SECONDS - (now - last_used)
        if remaining > 0:
            espera = _format_wait(remaining)
            await update.message.reply_text(
                f"Ya mostré la lista de repos hace poco. Vuelve a intentar en {espera}."
            )
            return

    my_cache.set_contribute_cooldown(chat_id, now)
    try:
        repos = await get_repos(REPOS_URL)
        if not repos:
            my_cache.pop_contribute_cooldown(chat_id)
            await update.message.reply_text(
                "No hay repositorios disponibles para contribuir por ahora."
            )
            return

        text = _format_repos_message(repos)
        markup = _build_repos_markup(repos)
        chunks = split_message(text)
        for chunk in chunks[:-1]:
            await update.message.reply_text(chunk)
        await update.message.reply_text(chunks[-1], reply_markup=markup)
    except TelegramError as e:
        my_cache.pop_contribute_cooldown(chat_id)
        logger.warning("No se pudo enviar /contribute en %s: %s", chat_id, e)
