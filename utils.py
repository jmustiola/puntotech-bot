import asyncio
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import time
from urllib.parse import urlparse
import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from telegram.error import TelegramError
from logger import logger

Image.MAX_IMAGE_PIXELS = 16_000_000

BASE_DIR = Path(__file__).resolve().parent
BG_PATH = BASE_DIR / "bg.png"
FONT_PATH = BASE_DIR / "JetBrainsMono-Bold.ttf"

CACHE_TTL_SECONDS = 120.0
ERROR_CACHE_TTL_SECONDS = 15.0

CARD_WIDTH = 1024
CARD_HEIGHT = 1024
CARD_CX = CARD_WIDTH // 2
AVATAR_SIZE = 186
AVATAR_Y = 602
AVATAR_X = CARD_CX - (AVATAR_SIZE // 2)
BOX_W = 480
BOX_H = 108
BOX_X1, BOX_X2 = CARD_CX - BOX_W // 2, CARD_CX + BOX_W // 2
BOX_Y1, BOX_Y2 = AVATAR_Y + AVATAR_SIZE + 30, AVATAR_Y + AVATAR_SIZE + 30 + BOX_H

_event_cache: dict[str, tuple[str, float]] = {}
_event_cache_lock = asyncio.Lock()


async def fetch_avatar(
    bot, user_id: int, max_avatar_bytes: int = 2 * 1024 * 1024
) -> bytes | None:
    try:
        photos = await bot.get_user_profile_photos(user_id, limit=1)
        if photos.total_count == 0 or not photos.photos or not photos.photos[0]:
            return None
        file_id = photos.photos[0][-1].file_id
        tg_file = await bot.get_file(file_id)
        if tg_file.file_size is not None and tg_file.file_size > max_avatar_bytes:
            return None
        data = await tg_file.download_as_bytearray()
        if len(data) > max_avatar_bytes:
            logger.warning("Avatar de %s excede %d bytes", user_id, max_avatar_bytes)
            return None
        return bytes(data)
    except TelegramError as e:
        logger.warning("No se pudo bajar el avatar de %s: %s", user_id, e)
        return None


async def get_event_text(
    url: str | None, max_event_bytes: int = 64 * 1024
) -> str:
    if not url:
        return ""

    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return ""

    now = time.monotonic()
    cached = _event_cache.get(url)
    if cached is not None and now < cached[1]:
        return cached[0]

    async with _event_cache_lock:
        now = time.monotonic()
        cached = _event_cache.get(url)
        if cached is not None and now < cached[1]:
            return cached[0]

        prev_text = cached[0] if cached is not None else ""
        try:
            async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
                async with client.stream("GET", url) as resp:
                    resp.raise_for_status()
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in resp.aiter_bytes():
                        total += len(chunk)
                        if total > max_event_bytes:
                            logger.warning(
                                "Gist excede el limite de %d bytes", max_event_bytes
                            )
                            _event_cache[url] = (
                                prev_text,
                                time.monotonic() + ERROR_CACHE_TTL_SECONDS,
                            )
                            return prev_text
                        chunks.append(chunk)
            text = b"".join(chunks).decode("utf-8", errors="replace").strip()
        except httpx.HTTPError as e:
            logger.warning("Error consultando el Gist: %s", e)
            _event_cache[url] = (
                prev_text,
                time.monotonic() + ERROR_CACHE_TTL_SECONDS,
            )
            return prev_text

        _event_cache[url] = (text, time.monotonic() + CACHE_TTL_SECONDS)
        return text


def short_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text

    suffix = "..."
    while text and draw.textlength(text + suffix, font=font) > max_width:
        text = text[:-1]
    return text + suffix


@lru_cache(maxsize=8)
def load_font(size: int):
    if FONT_PATH.exists():
        return ImageFont.truetype(str(FONT_PATH), size=size)
    return ImageFont.load_default(size=size)


@lru_cache(maxsize=1)
def _get_base_with_glow() -> Image.Image:
    base = None
    if BG_PATH.exists():
        try:
            with Image.open(BG_PATH) as bg_img:
                base = bg_img.convert("RGBA").resize(
                    (CARD_WIDTH, CARD_HEIGHT), Image.Resampling.LANCZOS
                )
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as e:
            logger.warning("No se pudo abrir bg.png, usando fondo liso: %s", e)

    if base is None:
        base = Image.new("RGBA", (CARD_WIDTH, CARD_HEIGHT), (5, 10, 25, 255))

    glow = Image.new("RGBA", (CARD_WIDTH, CARD_HEIGHT), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse(
        (
            AVATAR_X - 6,
            AVATAR_Y - 6,
            AVATAR_X + AVATAR_SIZE + 6,
            AVATAR_Y + AVATAR_SIZE + 6,
        ),
        outline=(0, 217, 255, 220),
        width=12,
    )
    gdraw.rounded_rectangle(
        (BOX_X1, BOX_Y1, BOX_X2, BOX_Y2),
        radius=18,
        outline=(0, 217, 255, 140),
        width=6,
    )
    return Image.alpha_composite(base, glow.filter(ImageFilter.GaussianBlur(14)))


@lru_cache(maxsize=1)
def _get_static_overlay() -> Image.Image:
    overlay = Image.new("RGBA", (CARD_WIDTH, CARD_HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    draw.ellipse(
        (
            AVATAR_X - 4,
            AVATAR_Y - 4,
            AVATAR_X + AVATAR_SIZE + 4,
            AVATAR_Y + AVATAR_SIZE + 4,
        ),
        outline="#00d9ff",
        width=4,
    )

    arc_box = (
        AVATAR_X - 13,
        AVATAR_Y - 13,
        AVATAR_X + AVATAR_SIZE + 13,
        AVATAR_Y + AVATAR_SIZE + 13,
    )
    draw.arc(arc_box, start=20, end=70, fill="#2de04e", width=3)
    draw.arc(arc_box, start=200, end=250, fill="#2de04e", width=3)
    draw.arc(arc_box, start=110, end=160, fill=(0, 217, 255, 200), width=3)
    draw.arc(arc_box, start=290, end=340, fill=(0, 217, 255, 200), width=3)

    draw.rounded_rectangle(
        (BOX_X1, BOX_Y1, BOX_X2, BOX_Y2),
        radius=18,
        fill=(6, 16, 38, 205),
        outline=(0, 217, 255, 180),
        width=2,
    )

    welcome_font = load_font(24)
    slash, label = "// ", "BIENVENIDO"
    w_slash = draw.textlength(slash, font=welcome_font)
    w_label = draw.textlength(label, font=welcome_font)
    start_x = CARD_CX - (w_slash + w_label) / 2
    draw.text(
        (start_x, BOX_Y1 + 30), slash, fill="#2de04e", font=welcome_font, anchor="lm"
    )
    draw.text(
        (start_x + w_slash, BOX_Y1 + 30),
        label,
        fill="#9eeeff",
        font=welcome_font,
        anchor="lm",
    )
    return overlay


@lru_cache(maxsize=1)
def _get_avatar_mask() -> Image.Image:
    mask = Image.new("L", (AVATAR_SIZE, AVATAR_SIZE), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, AVATAR_SIZE, AVATAR_SIZE), fill=255)
    return mask


def make_welcome_card(alias: str, avatar_bytes: bytes | None) -> BytesIO:
    base = _get_base_with_glow().copy()

    avatar = None
    if avatar_bytes:
        try:
            with Image.open(BytesIO(avatar_bytes)) as img:
                avatar = ImageOps.fit(img.convert("RGBA"), (AVATAR_SIZE, AVATAR_SIZE))
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as e:
            logger.warning("Avatar no valido, usando inicial: %s", e)

    if avatar is None:
        avatar = Image.new("RGBA", (AVATAR_SIZE, AVATAR_SIZE), (14, 28, 56, 255))
        draw_av = ImageDraw.Draw(avatar)
        inicial = alias.lstrip("@")[:1].upper() or "?"
        draw_av.text(
            (AVATAR_SIZE // 2, AVATAR_SIZE // 2),
            inicial,
            fill="#00d9ff",
            font=load_font(82),
            anchor="mm",
        )

    base.paste(avatar, (AVATAR_X, AVATAR_Y), _get_avatar_mask())

    overlay = _get_static_overlay().copy()
    draw = ImageDraw.Draw(overlay)
    user_font = load_font(36)
    alias_final = short_text(draw, alias, user_font, max_width=BOX_W - 60)
    draw.text(
        (CARD_CX, BOX_Y1 + 74), alias_final, fill="#ffffff", font=user_font, anchor="mm"
    )

    base = Image.alpha_composite(base, overlay)

    output = BytesIO()
    base.convert("RGB").save(output, format="PNG")
    output.seek(0)
    return output
