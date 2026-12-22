from collections import deque
from io import BytesIO
import os
import time
import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatType
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

TOKEN = os.environ["BOT_TOKEN"]
PORT = int(os.environ.get("PORT", "8080"))
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()

GIST_URL = os.environ.get("EVENT_GIST_URL", "")
_event_cache = {"text": "", "ts": 0.0}

BUTTON_LABEL = "Participar en el sorteo"
COOLDOWN_SECONDS = 300
_card_cooldowns: dict[int, float] = {}
_seen_updates: deque[int] = deque(maxlen=200)


async def get_event_text() -> str:
    if not GIST_URL:
        return ""

    now = time.monotonic()
    if now - _event_cache["ts"] < 120:
        return _event_cache["text"]

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(GIST_URL)
            resp.raise_for_status()
            resp.encoding = "utf-8"
            text = resp.text.strip()
    except httpx.HTTPError:
        return _event_cache["text"]

    _event_cache["text"] = text
    _event_cache["ts"] = now
    return text


def short_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int):
    if draw.textlength(text, font=font) <= max_width:
        return text

    suffix = "..."
    while text and draw.textlength(text + suffix, font=font) > max_width:
        text = text[:-1]
    return text + suffix


def load_font(size: int):
    font_path = "JetBrainsMono-Bold.ttf"
    if os.path.exists(font_path):
        return ImageFont.truetype(font_path, size=size)
    return ImageFont.load_default(size=size)


def make_welcome_card(alias: str, avatar_bytes: bytes | None) -> BytesIO:
    width, height = 1024, 1024
    if os.path.exists("bg.png"):
        base = (
            Image.open("bg.png")
            .convert("RGBA")
            .resize((width, height), Image.Resampling.LANCZOS)
        )
    else:
        base = Image.new("RGBA", (width, height), (5, 10, 25, 255))

    cx = width // 2

    size = 186
    avatar_y = 602
    avatar_x = cx - (size // 2)

    box_w, box_h = 480, 108
    box_x1, box_x2 = cx - box_w // 2, cx + box_w // 2
    box_y1, box_y2 = avatar_y + size + 30, avatar_y + size + 30 + box_h

    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse(
        (avatar_x - 6, avatar_y - 6, avatar_x + size + 6, avatar_y + size + 6),
        outline=(0, 217, 255, 220),
        width=12,
    )
    gdraw.rounded_rectangle(
        (box_x1, box_y1, box_x2, box_y2),
        radius=18,
        outline=(0, 217, 255, 140),
        width=6,
    )
    base = Image.alpha_composite(base, glow.filter(ImageFilter.GaussianBlur(14)))

    if avatar_bytes:
        img = Image.open(BytesIO(avatar_bytes)).convert("RGBA")
        avatar = ImageOps.fit(img, (size, size))
    else:
        avatar = Image.new("RGBA", (size, size), (14, 28, 56, 255))
        draw_av = ImageDraw.Draw(avatar)
        inicial = alias.lstrip("@")[:1].upper() or "?"
        draw_av.text(
            (size // 2, size // 2),
            inicial,
            fill="#00d9ff",
            font=load_font(82),
            anchor="mm",
        )

    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
    base.paste(avatar, (avatar_x, avatar_y), mask)

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    draw.ellipse(
        (avatar_x - 4, avatar_y - 4, avatar_x + size + 4, avatar_y + size + 4),
        outline="#00d9ff",
        width=4,
    )

    arc_box = (avatar_x - 13, avatar_y - 13, avatar_x + size + 13, avatar_y + size + 13)
    draw.arc(arc_box, start=20, end=70, fill="#2de04e", width=3)
    draw.arc(arc_box, start=200, end=250, fill="#2de04e", width=3)
    draw.arc(arc_box, start=110, end=160, fill=(0, 217, 255, 200), width=3)
    draw.arc(arc_box, start=290, end=340, fill=(0, 217, 255, 200), width=3)

    draw.rounded_rectangle(
        (box_x1, box_y1, box_x2, box_y2),
        radius=18,
        fill=(6, 16, 38, 205),
        outline=(0, 217, 255, 180),
        width=2,
    )

    welcome_font = load_font(24)
    slash, label = "// ", "BIENVENIDO"
    w_slash = draw.textlength(slash, font=welcome_font)
    w_label = draw.textlength(label, font=welcome_font)
    start_x = cx - (w_slash + w_label) / 2
    draw.text((start_x, box_y1 + 30), slash, fill="#2de04e", font=welcome_font, anchor="lm")
    draw.text(
        (start_x + w_slash, box_y1 + 30),
        label,
        fill="#9eeeff",
        font=welcome_font,
        anchor="lm",
    )

    user_font = load_font(36)
    alias_final = short_text(draw, alias, user_font, max_width=box_w - 60)
    draw.text((cx, box_y1 + 74), alias_final, fill="#ffffff", font=user_font, anchor="mm")

    base = Image.alpha_composite(base, overlay)

    output = BytesIO()
    base.convert("RGB").save(output, format="PNG")
    output.seek(0)
    return output


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user or not update.effective_chat:
        return

    if update.update_id in _seen_updates:
        return
    _seen_updates.append(update.update_id)

    if context.args and context.args[0] == "sorteo":
        text = await get_event_text()
        if not text:
            await update.message.reply_text("No hay un sorteo activo por ahora.")
            return

        if update.effective_chat.type == ChatType.PRIVATE:
            await update.message.reply_text(text)
        else:
            bot_url = f"https://t.me/{context.bot.username}?start=sorteo"
            markup = InlineKeyboardMarkup(
                [[InlineKeyboardButton(BUTTON_LABEL, url=bot_url)]]
            )
            await update.message.reply_text(
                "Te muestro los detalles del sorteo por privado para no saturar el grupo.",
                reply_markup=markup,
            )
        return

    user = update.effective_user
    now = time.monotonic()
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

    event_text = await get_event_text()
    bot_url = f"https://t.me/{context.bot.username}?start=sorteo"
    markup = (
        InlineKeyboardMarkup(
            [[InlineKeyboardButton(BUTTON_LABEL, url=bot_url)]]
        )
        if event_text
        else None
    )

    alias = f"@{user.username}" if user.username else user.first_name

    photos = await context.bot.get_user_profile_photos(user.id, limit=1)
    avatar_bytes = None
    if photos.total_count > 0:
        file_id = photos.photos[0][-1].file_id
        tg_file = await context.bot.get_file(file_id)
        avatar_bytes = bytes(await tg_file.download_as_bytearray())

    card = make_welcome_card(alias, avatar_bytes)
    await update.message.reply_photo(
        photo=card,
        caption=f"Bienvenido a PuntoTech, {alias}.",
        reply_markup=markup,
    )


async def sorteo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_chat:
        return

    if update.update_id in _seen_updates:
        return
    _seen_updates.append(update.update_id)

    text = await get_event_text()
    if not text:
        await update.message.reply_text("No hay un sorteo activo por ahora.")
        return

    if update.effective_chat.type != ChatType.PRIVATE:
        bot_url = f"https://t.me/{context.bot.username}?start=sorteo"
        markup = InlineKeyboardMarkup(
            [[InlineKeyboardButton(BUTTON_LABEL, url=bot_url)]]
        )
        await update.message.reply_text(
            "Te muestro los detalles del sorteo por privado para no saturar el grupo.",
            reply_markup=markup,
        )
        return

    await update.message.reply_text(text)


async def welcome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return

    if update.update_id in _seen_updates:
        return
    _seen_updates.append(update.update_id)

    event_text = await get_event_text()
    markup = None
    if event_text:
        bot_url = f"https://t.me/{context.bot.username}?start=sorteo"
        markup = InlineKeyboardMarkup(
            [[InlineKeyboardButton(BUTTON_LABEL, url=bot_url)]]
        )

    for member in update.message.new_chat_members:
        if member.is_bot:
            continue

        alias = f"@{member.username}" if member.username else member.first_name

        photos = await context.bot.get_user_profile_photos(member.id, limit=1)
        avatar_bytes = None
        if photos.total_count > 0:
            file_id = photos.photos[0][-1].file_id
            tg_file = await context.bot.get_file(file_id)
            avatar_bytes = bytes(await tg_file.download_as_bytearray())

        card = make_welcome_card(alias, avatar_bytes)
        await update.message.reply_photo(
            photo=card,
            caption=f"Bienvenido a PuntoTech, {alias}.",
            reply_markup=markup,
        )


async def show_event(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query:
        return

    if update.update_id in _seen_updates:
        await query.answer()
        return
    _seen_updates.append(update.update_id)

    bot_url = f"https://t.me/{context.bot.username}?start=sorteo"
    await query.answer(url=bot_url)


def main():
    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("sorteo", sorteo))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, welcome))
    app.add_handler(CallbackQueryHandler(show_event, pattern="^show_event$"))

    if WEBHOOK_URL:
        endpoint = f"{WEBHOOK_URL.rstrip('/')}/webhook"
        print(f"Bot corriendo en webhook: {endpoint}", flush=True)
        app.run_webhook(
            listen="0.0.0.0",
            port=PORT,
            url_path="webhook",
            webhook_url=endpoint,
            secret_token=WEBHOOK_SECRET or None,
        )
    else:
        print("Bot corriendo en polling...", flush=True)
        app.run_polling()


if __name__ == "__main__":
    main()
