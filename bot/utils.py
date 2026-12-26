from functools import lru_cache
from io import BytesIO
import json
import time
from typing import Any
from urllib.parse import urlparse

import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from telegram import Bot
from telegram.error import TelegramError

from bot import my_cache
from bot.logger import logger
from bot.settings import (
    AVATAR_SIZE,
    AVATAR_X,
    AVATAR_Y,
    BG_PATH,
    BOX_W,
    BOX_X1,
    BOX_X2,
    BOX_Y1,
    BOX_Y2,
    CACHE_TTL_SECONDS,
    CARD_CX,
    CARD_HEIGHT,
    CARD_WIDTH,
    ERROR_CACHE_TTL_SECONDS,
    FONT_PATH,
    MAX_AVATAR_BYTES,
    MAX_EVENT_BYTES,
    MAX_IMAGE_PIXELS,
)

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


async def fetch_avatar(
    bot: Bot, user_id: int, max_avatar_bytes: int = MAX_AVATAR_BYTES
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


def _is_valid_https_url(url: object) -> bool:
    if not isinstance(url, str):
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme == "https" and bool(parsed.netloc)


async def get_repos(url: str | None) -> list[dict[str, Any]]:
    data = await fetch_json_cache("repos", url, expected_type=list)
    if not data:
        return []

    repos: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        repo_url = item.get("url")
        if not isinstance(name, str) or not name.strip():
            continue
        if not _is_valid_https_url(repo_url):
            logger.warning("Repo %r omitido por URL invalida: %r", name, repo_url)
            continue

        repo_url = str(repo_url)
        raw_desc = item.get("description")
        description = raw_desc.strip() if isinstance(raw_desc, str) else ""

        raw_tags = item.get("tags")
        tags = (
            [t.strip() for t in raw_tags if isinstance(t, str) and t.strip()]
            if isinstance(raw_tags, list)
            else []
        )

        repos.append(
            {
                "name": name.strip(),
                "url": repo_url.strip(),
                "description": description,
                "tags": tags,
            }
        )
    return repos
    
 
async def fetch_text_cache(
    topic: str,
    url: str | None,
    ttl: float = CACHE_TTL_SECONDS,
    max_bytes: int = MAX_EVENT_BYTES,
    error_ttl: float = ERROR_CACHE_TTL_SECONDS,
) -> str:
    if not url:
        return ""

    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return ""

    cache_key = f"{topic}:{url}"
    now = time.monotonic()
    cached = my_cache.get_text_cache(cache_key)
    if cached is not None and now < cached[1]:
        return cached[0]

    async with my_cache.get_text_cache_lock(cache_key):
        now = time.monotonic()
        cached = my_cache.get_text_cache(cache_key)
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
                        if total > max_bytes:
                            logger.warning(
                                "Recurso %s excede el limite de %d bytes",
                                topic,
                                max_bytes,
                            )
                            my_cache.set_text_cache(
                                cache_key,
                                prev_text,
                                time.monotonic() + error_ttl,
                            )
                            return prev_text
                        chunks.append(chunk)
            text = b"".join(chunks).decode("utf-8", errors="replace").strip()
        except httpx.HTTPError as e:
            logger.warning("Error consultando recurso %s: %s", topic, e)
            my_cache.set_text_cache(
                cache_key,
                prev_text,
                time.monotonic() + error_ttl,
            )
            return prev_text

        my_cache.set_text_cache(cache_key, text, time.monotonic() + ttl)
        return text


def parse_json_text(text: str, *, source: str = "json") -> Any | None:
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        logger.warning("JSON invalido en %s: %s", source, e)
        return None


async def fetch_json_cache(
    topic: str,
    url: str | None,
    ttl: float = CACHE_TTL_SECONDS,
    max_bytes: int = MAX_EVENT_BYTES,
    error_ttl: float = ERROR_CACHE_TTL_SECONDS,
    expected_type: type | tuple[type, ...] | None = None,
) -> Any | None:
    raw = await fetch_text_cache(
        topic=topic,
        url=url,
        ttl=ttl,
        max_bytes=max_bytes,
        error_ttl=error_ttl,
    )
    data = parse_json_text(raw, source=topic)
    if data is None:
        return None
    if expected_type is not None and not isinstance(data, expected_type):
        logger.warning(
            "JSON de %s no coincide con el tipo esperado (%s, recibido %s)",
            topic,
            expected_type,
            type(data).__name__,
        )
        return None
    return data


async def get_event_text(
    url: str | None, max_event_bytes: int = MAX_EVENT_BYTES
) -> str:
    return await fetch_text_cache(
        topic="event",
        url=url,
        ttl=CACHE_TTL_SECONDS,
        max_bytes=max_event_bytes,
        error_ttl=ERROR_CACHE_TTL_SECONDS,
    )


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
