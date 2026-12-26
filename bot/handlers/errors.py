from telegram.ext import ContextTypes

from bot.logger import logger


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error(
        "Error no controlado procesando update %s",
        getattr(update, "update_id", update),
        exc_info=context.error,
    )
