"""
Discord notification system with tiered webhook routing.
Routes trades to different channels based on price thresholds.
"""

import aiohttp
import logging
from datetime import datetime
from typing import Optional

from config import Config, TierConfig
from polymarket_api import Trade

logger = logging.getLogger(__name__)


class NotificationRouter:
    """Routes trade notifications to appropriate Discord webhooks based on price tiers."""
    
    def __init__(self):
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session
    
    async def close(self) -> None:
        """Close the HTTP session."""
        if self._session and not self._session.closed:
            await self._session.close()
    
    def get_tier_for_trade(self, trade: Trade) -> Optional[TierConfig]:
        """
        Determine which tier a trade belongs to based on its price.
        Returns the first tier where trade.price < tier.max_price.
        """
        for tier in Config.TIERS:
            if trade.price < tier.max_price:
                return tier
        return None
    
    def build_embed(self, trade: Trade, tier: TierConfig) -> dict:
        """Build a Discord embed for a trade notification."""
        
        # Color based on side: green for BUY, red for SELL
        color = 0x00FF00 if trade.side == "BUY" else 0xFF0000
        
        # Format price as cents (e.g., 8.5¢ or $0.85)
        if trade.price < 1.0:
            price_display = f"{trade.price * 100:.1f}¢"
        else:
            price_display = f"${trade.price:.2f}"
        
        # Format USDC value
        usdc_value = f"${trade.usdc_value:,.2f}"
        
        # Wallet display name (label or shortened address)
        wallet_display = trade.wallet_label or f"{trade.wallet[:8]}..."
        
        # Action word
        action = "bought" if trade.side == "BUY" else "sold"
        
        # Title: "WhaleTrader bought Yes - Will Bitcoin hit $150k?"
        title = f"{wallet_display} {action} {trade.outcome} - {trade.title}"
        
        # Description: Market name as clickable link
        description = f"📈 [{trade.title}]({trade.market_url})"
        
        embed = {
            "title": title,
            "url": f"https://polymarket.com/profile/{trade.wallet}",
            "description": description,
            "color": color,
            "thumbnail": {"url": trade.icon} if trade.icon else None,
            "fields": [
                {
                    "name": "💰 Price",
                    "value": price_display,
                    "inline": True
                },
                {
                    "name": "💵 Value",
                    "value": usdc_value,
                    "inline": True
                },
                {
                    "name": "🎯 Outcome",
                    "value": trade.outcome or "N/A",
                    "inline": True
                }
            ],
            "footer": {
                "text": f"TX: {trade.transaction_hash[:16]}..."
            },
            "timestamp": trade.timestamp_dt.isoformat()
        }
        
        if trade.wallet_reason:
            embed["fields"].append({
                "name": "📝 Reason",
                "value": trade.wallet_reason,
                "inline": False
            })
        
        # Remove None thumbnail
        if embed["thumbnail"] is None:
            del embed["thumbnail"]
        
        return embed
    
    async def send_notification(self, trade: Trade) -> bool:
        """
        Send a trade notification to the appropriate webhook.
        SELL trades go to dedicated sells channel.
        BUY trades are routed by price tier.
        Returns True if sent successfully, False otherwise.
        """
        session = await self._get_session()
        
        # Route SELL trades to dedicated channel if configured
        if trade.side == "SELL" and Config.WEBHOOK_SELLS:
            webhook_url = Config.WEBHOOK_SELLS
            tier_name = "sells"
            # Create a dummy tier for the embed
            tier = TierConfig(name="sells", max_price=1.0, webhook_url=webhook_url)
        else:
            # Route BUY trades by price tier
            tier = self.get_tier_for_trade(trade)
            if not tier:
                logger.warning(f"No tier found for trade at price {trade.price}")
                return False
            webhook_url = tier.webhook_url
        
        embed = self.build_embed(trade, tier)
        
        payload = {
            "embeds": [embed],
            "username": "Polymarket Tracker",
            "avatar_url": "https://polymarket.com/favicon.ico"
        }
        
        try:
            async with session.post(webhook_url, json=payload) as response:
                if response.status == 204:
                    logger.info(
                        f"Sent notification to {tier.name}: "
                        f"{trade.display_name} {trade.side} @ {trade.price}"
                    )
                    return True
                else:
                    text = await response.text()
                    logger.error(
                        f"Webhook returned {response.status}: {text[:200]}"
                    )
                    return False
                    
        except aiohttp.ClientError as e:
            logger.error(f"HTTP error sending notification: {e}")
            return False
        except Exception as e:
            logger.error(f"Error sending notification: {e}")
            return False
    
    async def send_batch(self, trades: list[Trade]) -> tuple[int, int]:
        """
        Send notifications for multiple trades.
        Includes rate limiting to avoid Discord webhook limits.
        Returns tuple of (successful_count, failed_count).
        """
        import asyncio
        
        success = 0
        failed = 0
        
        for i, trade in enumerate(trades):
            if await self.send_notification(trade):
                success += 1
            else:
                failed += 1
            
            # Rate limit: wait 0.5s between notifications to avoid Discord limits
            # Discord allows ~30 requests/minute per webhook
            if i < len(trades) - 1:
                await asyncio.sleep(0.5)
        
        return success, failed
