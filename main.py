import os
import sys
from urllib.parse import urlparse
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
)
import handlers
from logger import configure_logging, logger


def main() -> None:
    configure_logging()

    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        logger.critical("Falta la variable de entorno BOT_TOKEN.")
        sys.exit(1)

    if handlers.GIST_URL:
        parsed = urlparse(handlers.GIST_URL)
        if parsed.scheme != "https" or not parsed.netloc:
            logger.warning(
                "EVENT_GIST_URL no es una URL https:// valida; el sorteo estara deshabilitado."
            )

    app = (
        Application.builder()
        .token(token)
        .connect_timeout(15.0)
        .read_timeout(30.0)
        .get_updates_connect_timeout(15.0)
        .build()
    )

    app.add_handler(CommandHandler("start", handlers.start))
    app.add_handler(CommandHandler("sorteo", handlers.sorteo))
    app.add_handler(
        MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, handlers.welcome)
    )
    app.add_error_handler(handlers.error_handler)

    logger.info("Bot corriendo en polling...")
    app.run_polling(bootstrap_retries=-1)


if __name__ == "__main__":
    main()
