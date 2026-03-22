"""
Polymarket Data API client for fetching trades.
Uses the public Data API which requires no authentication.
"""

import aiohttp
import logging
from dataclasses import dataclass
from typing import Optional
from datetime import datetime

from config import Config

logger = logging.getLogger(__name__)


@dataclass
class Trade:
    """Represents a Polymarket trade."""
    transaction_hash: str
    wallet: str
    proxy_wallet: str
    side: str  # BUY or SELL
    price: float
    size: float
    timestamp: int
    title: str
    slug: str
    outcome: str
    outcome_index: int
    icon: Optional[str] = None
    event_slug: Optional[str] = None
    username: Optional[str] = None
    pseudonym: Optional[str] = None
    wallet_label: Optional[str] = None  # User-assigned label from /add command
    wallet_reason: Optional[str] = None  # Reason for tracking
    
    @property
    def usdc_value(self) -> float:
        """Calculate USDC value of the trade."""
        return self.price * self.size
    
    @property
    def market_url(self) -> str:
        """Get the Polymarket URL for this market."""
        return f"https://polymarket.com/event/{self.event_slug or self.slug}"
    
    @property
    def display_name(self) -> str:
        """Get display name for the trader."""
        return self.username or self.pseudonym or self.wallet[:10] + "..."
    
    @property
    def timestamp_dt(self) -> datetime:
        """Get timestamp as datetime in IST (UTC+5:30)."""
        from datetime import timezone, timedelta
        # Create IST timezone (UTC+5:30)
        ist = timezone(timedelta(hours=5, minutes=30))
        # Convert from UTC timestamp to IST
        utc_dt = datetime.fromtimestamp(self.timestamp, tz=timezone.utc)
        return utc_dt.astimezone(ist)


class PolymarketAPI:
    """Client for Polymarket Data API."""
    
    def __init__(self, base_url: str = Config.POLYMARKET_DATA_API):
        self.base_url = base_url
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                headers={"Accept": "application/json"}
            )
        return self._session
    
    async def close(self) -> None:
        """Close the HTTP session."""
        if self._session and not self._session.closed:
            await self._session.close()
    
    async def get_trades(
        self,
        wallet: str,
        limit: int = Config.TRADES_LIMIT,
        since_timestamp: Optional[int] = None
    ) -> list[Trade]:
        """
        Fetch recent trades for a wallet address using the /activity endpoint.
        
        The /activity endpoint with 'user' parameter correctly filters by wallet.
        
        Args:
            wallet: The wallet address to query
            limit: Maximum number of trades to return
            since_timestamp: Only return trades after this timestamp
        
        Returns:
            List of Trade objects
        """
        session = await self._get_session()
        trades: list[Trade] = []
        
        params = {
            "user": wallet.lower(),
            "limit": limit
        }
        
        try:
            url = f"{self.base_url}/activity"
            async with session.get(url, params=params) as response:
                if response.status != 200:
                    logger.warning(
                        f"API returned {response.status} for user={wallet}"
                    )
                    return []
                
                data = await response.json()
                
                for item in data:
                    # Filter by timestamp if specified
                    if since_timestamp and item.get("timestamp", 0) <= since_timestamp:
                        continue
                    
                    # Only process TRADE type activities (skip REDEEM, MERGE, etc.)
                    activity_type = item.get("type", "")
                    if activity_type != "TRADE":
                        continue
                    
                    # Filter for BUY/SELL sides
                    side = item.get("side", "")
                    if side not in ("BUY", "SELL"):
                        continue
                    
                    tx_hash = item.get("transactionHash", "")
                    if not tx_hash:
                        continue
                    
                    trade = Trade(
                        transaction_hash=tx_hash,
                        wallet=wallet.lower(),
                        proxy_wallet=item.get("proxyWallet", ""),
                        side=side,
                        price=float(item.get("price", 0)),
                        size=float(item.get("size", 0)),
                        timestamp=int(item.get("timestamp", 0)),
                        title=item.get("title", "Unknown Market"),
                        slug=item.get("slug", ""),
                        outcome=item.get("outcome", ""),
                        outcome_index=int(item.get("outcomeIndex", 0)),
                        icon=item.get("icon"),
                        event_slug=item.get("eventSlug"),
                        username=item.get("name"),
                        pseudonym=item.get("pseudonym")
                    )
                    
                    trades.append(trade)
                    
        except aiohttp.ClientError as e:
            logger.error(f"HTTP error fetching trades for {wallet}: {e}")
        except Exception as e:
            logger.error(f"Error parsing trades for {wallet}: {e}")
        
        # Sort by timestamp descending (most recent first)
        trades.sort(key=lambda t: t.timestamp, reverse=True)
        
        return trades
    
    async def get_user_stats(self, wallet: str) -> dict:
        """
        Get user profile stats from Data API.
        Returns dict with name, pseudonym, and bio.
        """
        session = await self._get_session()
        
        try:
            # The trades endpoint includes user info, so we can use that
            params = {"maker": wallet.lower(), "limit": 1}
            url = f"{self.base_url}/trades"
            
            async with session.get(url, params=params) as response:
                if response.status == 200:
                    data = await response.json()
                    if data:
                        return {
                            "name": data[0].get("name", ""),
                            "pseudonym": data[0].get("pseudonym", ""),
                            "bio": data[0].get("bio", ""),
                            "profileImage": data[0].get("profileImage", "")
                        }
        except Exception as e:
            logger.error(f"Error fetching user stats: {e}")
        
        return {}
