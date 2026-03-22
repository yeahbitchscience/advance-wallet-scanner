"""
Configuration management for the Polymarket Discord Wallet Tracker.
Uses environment variables for sensitive data.
"""

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass
class TierConfig:
    """Configuration for a notification tier."""
    name: str
    max_price: float  # Trades with price < max_price go to this tier
    webhook_url: str


class Config:
    """Application configuration loaded from environment variables."""
    
    # Discord Bot Token
    DISCORD_BOT_TOKEN: str = os.getenv("DISCORD_BOT_TOKEN", "")
    
    # Dedicated webhook for SELL trades (optional)
    WEBHOOK_SELLS: str = os.getenv("WEBHOOK_SELLS", "")
    
    # Polymarket Data API
    POLYMARKET_DATA_API: str = "https://data-api.polymarket.com"
    
    # Scanning configuration
    SCAN_INTERVAL: int = int(os.getenv("SCAN_INTERVAL", "30"))  # seconds
    TRADES_LIMIT: int = int(os.getenv("TRADES_LIMIT", "50"))  # per wallet per scan
    
    # Database
    DATABASE_PATH: str = os.getenv("DATABASE_PATH", "tracker.db")
    
    # Notification tiers (webhooks) - ordered from lowest to highest price threshold
    # Trades are routed to the FIRST tier where trade_price < tier.max_price
    TIERS: list[TierConfig] = []
    
    @classmethod
    def load_tiers(cls) -> list[TierConfig]:
        """Load tier configurations from environment variables."""
        tiers = []
        
        # Tier 1: Under 10 cents
        webhook_10c = os.getenv("WEBHOOK_UNDER_10C", "")
        if webhook_10c:
            tiers.append(TierConfig(
                name="under-10c",
                max_price=0.10,
                webhook_url=webhook_10c
            ))
        
        # Tier 2: Under 20 cents
        webhook_20c = os.getenv("WEBHOOK_UNDER_20C", "")
        if webhook_20c:
            tiers.append(TierConfig(
                name="under-20c",
                max_price=0.20,
                webhook_url=webhook_20c
            ))
        
        # Tier 3: Under 50 cents
        webhook_50c = os.getenv("WEBHOOK_UNDER_50C", "")
        if webhook_50c:
            tiers.append(TierConfig(
                name="under-50c",
                max_price=0.50,
                webhook_url=webhook_50c
            ))
        
        # Tier 4: All trades (catch-all)
        webhook_all = os.getenv("WEBHOOK_ALL", "")
        if webhook_all:
            tiers.append(TierConfig(
                name="all-trades",
                max_price=1.0,  # Covers everything
                webhook_url=webhook_all
            ))
        
        cls.TIERS = tiers
        return tiers
    
    @classmethod
    def validate(cls) -> list[str]:
        """Validate configuration and return list of errors."""
        errors = []
        
        if not cls.DISCORD_BOT_TOKEN:
            errors.append("DISCORD_BOT_TOKEN is required")
        
        cls.load_tiers()
        if not cls.TIERS:
            errors.append("At least one webhook tier must be configured")
        
        return errors


# Load tiers on import
Config.load_tiers()
