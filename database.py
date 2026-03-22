"""
SQLite database layer for storing tracked wallets and processed trades.
Uses aiosqlite for async operations.
"""

import aiosqlite
from datetime import datetime
from dataclasses import dataclass
from typing import Optional

from config import Config


@dataclass
class TrackedWallet:
    """Represents a tracked wallet."""
    address: str
    added_by: int  # Discord user ID
    added_at: datetime
    label: Optional[str] = None
    reason: Optional[str] = None


class Database:
    """Async SQLite database manager."""
    
    def __init__(self, db_path: str = Config.DATABASE_PATH):
        self.db_path = db_path
        self._connection: Optional[aiosqlite.Connection] = None
    
    async def connect(self) -> None:
        """Initialize database connection and create tables."""
        self._connection = await aiosqlite.connect(self.db_path)
        self._connection.row_factory = aiosqlite.Row
        await self._create_tables()
    
    async def close(self) -> None:
        """Close database connection."""
        if self._connection:
            await self._connection.close()
            self._connection = None
    
    async def _create_tables(self) -> None:
        """Create database tables if they don't exist."""
        await self._connection.execute("""
            CREATE TABLE IF NOT EXISTS tracked_wallets (
                address TEXT PRIMARY KEY,
                added_by INTEGER NOT NULL,
                added_at TEXT NOT NULL,
                label TEXT,
                reason TEXT
            )
        """)
        
        # Migration: Add reason column if it doesn't exist
        try:
            await self._connection.execute("ALTER TABLE tracked_wallets ADD COLUMN reason TEXT")
        except aiosqlite.OperationalError:
            pass # Column already exists
        
        await self._connection.execute("""
            CREATE TABLE IF NOT EXISTS processed_trades (
                transaction_hash TEXT PRIMARY KEY,
                processed_at TEXT NOT NULL
            )
        """)
        
        # Index for faster lookups
        await self._connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_processed_at 
            ON processed_trades(processed_at)
        """)
        
        await self._connection.commit()
    
    # Wallet operations
    
    async def add_wallet(self, address: str, added_by: int, label: Optional[str] = None, reason: Optional[str] = None) -> bool:
        """
        Add a wallet to track.
        Returns True if added, False if already exists.
        """
        address = address.lower()  # Normalize to lowercase
        try:
            await self._connection.execute(
                "INSERT INTO tracked_wallets (address, added_by, added_at, label, reason) VALUES (?, ?, ?, ?, ?)",
                (address, added_by, datetime.utcnow().isoformat(), label, reason)
            )
            await self._connection.commit()
            return True
        except aiosqlite.IntegrityError:
            return False
    
    async def remove_wallet(self, address: str) -> bool:
        """
        Remove a wallet from tracking.
        Returns True if removed, False if not found.
        """
        address = address.lower()
        cursor = await self._connection.execute(
            "DELETE FROM tracked_wallets WHERE address = ?",
            (address,)
        )
        await self._connection.commit()
        return cursor.rowcount > 0
    
    async def get_all_wallets(self) -> list[TrackedWallet]:
        """Get all tracked wallets."""
        cursor = await self._connection.execute(
            "SELECT address, added_by, added_at, label, reason FROM tracked_wallets ORDER BY added_at DESC"
        )
        rows = await cursor.fetchall()
        return [
            TrackedWallet(
                address=row["address"],
                added_by=row["added_by"],
                added_at=datetime.fromisoformat(row["added_at"]),
                label=row["label"],
                reason=row["reason"] if "reason" in row.keys() else None
            )
            for row in rows
        ]
    
    async def wallet_exists(self, address: str) -> bool:
        """Check if a wallet is being tracked."""
        address = address.lower()
        cursor = await self._connection.execute(
            "SELECT 1 FROM tracked_wallets WHERE address = ?",
            (address,)
        )
        return await cursor.fetchone() is not None
    
    # Trade deduplication
    
    async def is_trade_processed(self, transaction_hash: str) -> bool:
        """Check if a trade has already been processed."""
        cursor = await self._connection.execute(
            "SELECT 1 FROM processed_trades WHERE transaction_hash = ?",
            (transaction_hash,)
        )
        return await cursor.fetchone() is not None
    
    async def mark_trade_processed(self, transaction_hash: str) -> None:
        """Mark a trade as processed."""
        await self._connection.execute(
            "INSERT OR IGNORE INTO processed_trades (transaction_hash, processed_at) VALUES (?, ?)",
            (transaction_hash, datetime.utcnow().isoformat())
        )
        await self._connection.commit()
    
    async def cleanup_old_trades(self, days: int = 7) -> int:
        """
        Remove processed trades older than specified days.
        Returns number of removed entries.
        """
        cutoff = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        cutoff = cutoff.isoformat()
        
        cursor = await self._connection.execute(
            "DELETE FROM processed_trades WHERE processed_at < datetime(?, '-' || ? || ' days')",
            (cutoff, days)
        )
        await self._connection.commit()
        return cursor.rowcount
