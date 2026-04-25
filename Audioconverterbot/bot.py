"""BotApp — main application class wrapping the Pyrofork ``Client``."""

from __future__ import annotations

import logging
import os

from pyrogram import Client, idle

from .config import BotConfig
from .handlers import MessageHandler
from .processor import MediaProcessor
from .progress import ProgressTracker
from .session import UserSession

logger = logging.getLogger(__name__)


class BotApp:
    """Top-level entry point that owns every subsystem.

    Usage::

        app = BotApp()
        app.run()            # blocking
        # or:
        await app.start()    # non-blocking (inside an existing loop)
        ...
        await app.stop()
    """

    def __init__(self) -> None:
        os.makedirs(BotConfig.DOWNLOAD_PATH, exist_ok=True)

        self.client: Client = Client(
            name="AudioConverterBot",
            bot_token=BotConfig.BOT_TOKEN,
            api_id=BotConfig.API_ID,
            api_hash=BotConfig.API_HASH,
            workers=BotConfig.WORKERS,
            max_concurrent_transmissions=BotConfig.MAX_CONCURRENT_TRANSMISSIONS,
        )

        self.sessions = UserSession()
        self.tracker = ProgressTracker()
        self.processor = MediaProcessor(BotConfig.DOWNLOAD_PATH)

        self._handler = MessageHandler(self)
        self._handler.register()

    # ── lifecycle ─────────────────────────────────────────────────────

    def run(self) -> None:
        """Start the bot (blocking — wraps ``asyncio.run``)."""
        logger.info("Starting %s …", BotConfig.BOT_NAME)
        self.client.run(self._main())

    async def _main(self) -> None:
        async with self.client:
            me = await self.client.get_me()
            logger.info(
                "Bot online as @%s (id=%s)", me.username, me.id,
            )
            await idle()

    async def start(self) -> None:
        """Non-blocking start (for embedding inside another loop)."""
        await self.client.start()
        me = await self.client.get_me()
        logger.info("Bot online as @%s (id=%s)", me.username, me.id)

    async def stop(self) -> None:
        await self.client.stop()
        logger.info("Bot stopped.")
