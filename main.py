"""
Entry point for the Polymarket Discord Wallet Tracker.
"""

import asyncio
import logging
import sys

from config import Config
from database import Database
from polymarket_api import PolymarketAPI
from scanner import WalletScanner
from notifications import NotificationRouter
from bot import TrackerBot

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("tracker.log", encoding="utf-8")
    ]
)

logger = logging.getLogger(__name__)


async def main() -> None:
    """Main entry point."""
    logger.info("Starting Polymarket Discord Wallet Tracker...")
    
    # Validate configuration
    errors = Config.validate()
    if errors:
        for error in errors:
            logger.error(f"Config error: {error}")
        sys.exit(1)
    
    logger.info(f"Loaded {len(Config.TIERS)} notification tiers")
    
    # Initialize components
    db = Database()
    await db.connect()
    logger.info("Database connected")
    
    api = PolymarketAPI()
    notifier = NotificationRouter()
    scanner = WalletScanner(db, api, notifier)
    
    # Create and run bot
    bot = TrackerBot(db, scanner)
    
    try:
        async with bot:
            await bot.start(Config.DISCORD_BOT_TOKEN)
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    finally:
        # Cleanup
        await scanner.stop()
        await api.close()
        await notifier.close()
        await db.close()
        logger.info("Cleanup complete")


if __name__ == "__main__":
    asyncio.run(main())
