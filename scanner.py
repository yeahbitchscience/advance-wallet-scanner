"""
Background scanner that polls tracked wallets for new trades.
"""

import asyncio
import logging
from datetime import datetime
from typing import Optional

from config import Config
from database import Database
from polymarket_api import PolymarketAPI, Trade
from notifications import NotificationRouter

logger = logging.getLogger(__name__)


class WalletScanner:
    """Scans tracked wallets for new trades and sends notifications."""
    
    def __init__(
        self,
        db: Database,
        api: PolymarketAPI,
        notifier: NotificationRouter
    ):
        self.db = db
        self.api = api
        self.notifier = notifier
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._stats = {
            "scans_completed": 0,
            "trades_found": 0,
            "notifications_sent": 0,
            "last_scan": None
        }
    
    @property
    def is_running(self) -> bool:
        return self._running
    
    @property
    def stats(self) -> dict:
        return self._stats.copy()
    
    async def start(self) -> None:
        """Start the background scanning loop."""
        if self._running:
            logger.warning("Scanner is already running")
            return
        
        self._running = True
        self._task = asyncio.create_task(self._scan_loop())
        logger.info(f"Scanner started with {Config.SCAN_INTERVAL}s interval")
    
    async def stop(self) -> None:
        """Stop the background scanning loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("Scanner stopped")
    
    async def _scan_loop(self) -> None:
        """Main scanning loop."""
        while self._running:
            try:
                await self._scan_all_wallets()
                self._stats["scans_completed"] += 1
                self._stats["last_scan"] = datetime.utcnow().isoformat()
            except Exception as e:
                logger.error(f"Error in scan loop: {e}")
            
            await asyncio.sleep(Config.SCAN_INTERVAL)
    
    async def _scan_all_wallets(self) -> None:
        """Scan all tracked wallets for new trades."""
        wallets = await self.db.get_all_wallets()
        
        if not wallets:
            logger.debug("No wallets to scan")
            return
        
        logger.debug(f"Scanning {len(wallets)} wallets...")
        
        for wallet in wallets:
            try:
                await self._scan_wallet(wallet.address, wallet.label, wallet.reason)
            except Exception as e:
                logger.error(f"Error scanning wallet {wallet.address}: {e}")
    
    async def _scan_wallet(self, address: str, label: str = None, reason: str = None) -> None:
        """Scan a single wallet for new trades."""
        trades = await self.api.get_trades(address)
        
        # Attach the user-assigned label and reason to each trade
        for trade in trades:
            trade.wallet_label = label
            trade.wallet_reason = reason
        
        new_trades: list[Trade] = []
        
        for trade in trades:
            # Check if already processed
            if await self.db.is_trade_processed(trade.transaction_hash):
                continue
            
            new_trades.append(trade)
            
            # Mark as processed immediately to avoid duplicates
            await self.db.mark_trade_processed(trade.transaction_hash)
        
        if not new_trades:
            return
        
        logger.info(f"Found {len(new_trades)} new trades for {address[:10]}...")
        self._stats["trades_found"] += len(new_trades)
        
        # Send notifications
        success, failed = await self.notifier.send_batch(new_trades)
        self._stats["notifications_sent"] += success
        
        if failed > 0:
            logger.warning(f"Failed to send {failed} notifications")
    
    async def scan_once(self) -> dict:
        """
        Perform a single scan of all wallets.
        Returns stats about the scan.
        """
        start = datetime.utcnow()
        trades_before = self._stats["trades_found"]
        
        await self._scan_all_wallets()
        
        elapsed = (datetime.utcnow() - start).total_seconds()
        new_trades = self._stats["trades_found"] - trades_before
        
        return {
            "duration": elapsed,
            "new_trades": new_trades,
            "wallets_scanned": len(await self.db.get_all_wallets())
        }
