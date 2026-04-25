"""Entry point — ``python -m AudioConverterBot``."""

from __future__ import annotations

import logging

from .bot import BotApp

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)-28s | %(levelname)-7s | %(message)s",
)


def main() -> None:
    app = BotApp()
    app.run()


if __name__ == "__main__":
    main()
