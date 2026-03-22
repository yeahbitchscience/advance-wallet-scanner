"""
Discord bot with slash commands for managing tracked wallets.
"""

import re
import logging
import discord
from discord import app_commands
from discord.ext import commands
from typing import Optional

from database import Database, TrackedWallet
from scanner import WalletScanner

logger = logging.getLogger(__name__)

# Regex for validating Ethereum addresses
ETH_ADDRESS_REGEX = re.compile(r"^0x[a-fA-F0-9]{40}$")


def validate_address(address: str) -> bool:
    """Validate an Ethereum address format."""
    return bool(ETH_ADDRESS_REGEX.match(address))


class TrackerBot(commands.Bot):
    """Discord bot for managing Polymarket wallet tracking."""
    
    def __init__(self, db: Database, scanner: WalletScanner):
        intents = discord.Intents.default()
        # No privileged intents needed - we only use slash commands
        
        super().__init__(
            command_prefix="!",  # Fallback prefix (not used)
            intents=intents,
            help_command=None
        )
        
        self.db = db
        self.scanner = scanner
    
    async def setup_hook(self) -> None:
        """Setup hook called when bot is ready."""
        # Add cog with commands
        await self.add_cog(TrackerCommands(self))
        
        # Sync commands globally
        await self.tree.sync()
        logger.info("Slash commands synced")
    
    async def on_ready(self) -> None:
        """Called when bot is connected and ready."""
        logger.info(f"Bot is ready! Logged in as {self.user}")
        
        # Start the scanner
        await self.scanner.start()
        
        # Set status
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="Polymarket wallets"
            )
        )


class TrackerCommands(commands.Cog):
    """Slash commands for wallet tracking."""
    
    def __init__(self, bot: TrackerBot):
        self.bot = bot
    
    @app_commands.command(name="add", description="Add a wallet to track")
    @app_commands.describe(
        wallet="The wallet address (0x...)",
        label="Optional label for the wallet",
        reason="Reason for tracking this wallet"
    )
    async def add_wallet(
        self,
        interaction: discord.Interaction,
        wallet: str,
        label: Optional[str] = None,
        reason: Optional[str] = None
    ) -> None:
        """Add a wallet to the tracking list."""
        # Validate address
        if not validate_address(wallet):
            await interaction.response.send_message(
                "❌ Invalid wallet address. Must be a valid Ethereum address (0x...)",
                ephemeral=True
            )
            return
        
        # Add to database
        added = await self.bot.db.add_wallet(
            address=wallet,
            added_by=interaction.user.id,
            label=label,
            reason=reason
        )
        
        if added:
            label_text = f" ({label})" if label else ""
            reason_text = f"\n📝 **Reason:** {reason}" if reason else ""
            await interaction.response.send_message(
                f"✅ Now tracking wallet `{wallet[:10]}...{wallet[-6:]}`{label_text}{reason_text}",
                ephemeral=False
            )
            logger.info(f"Wallet {wallet} added by {interaction.user}")
        else:
            await interaction.response.send_message(
                f"⚠️ Wallet `{wallet[:10]}...` is already being tracked.",
                ephemeral=True
            )
    
    @app_commands.command(name="remove", description="Remove a wallet from tracking")
    @app_commands.describe(wallet="The wallet address to remove")
    async def remove_wallet(
        self,
        interaction: discord.Interaction,
        wallet: str
    ) -> None:
        """Remove a wallet from the tracking list."""
        removed = await self.bot.db.remove_wallet(wallet)
        
        if removed:
            await interaction.response.send_message(
                f"✅ Stopped tracking wallet `{wallet[:10]}...{wallet[-6:]}`",
                ephemeral=False
            )
            logger.info(f"Wallet {wallet} removed by {interaction.user}")
        else:
            await interaction.response.send_message(
                f"❌ Wallet `{wallet[:10]}...` was not being tracked.",
                ephemeral=True
            )
    
    @app_commands.command(name="list", description="List all tracked wallets")
    async def list_wallets(self, interaction: discord.Interaction) -> None:
        """List all tracked wallets."""
        wallets = await self.bot.db.get_all_wallets()
        
        if not wallets:
            await interaction.response.send_message(
                "📭 No wallets are currently being tracked.\nUse `/add` to start tracking a wallet.",
                ephemeral=True
            )
            return
        
        # Build embed
        embed = discord.Embed(
            title="📋 Tracked Wallets",
            description=f"Currently tracking **{len(wallets)}** wallet(s)",
            color=discord.Color.blue()
        )
        
        for i, wallet in enumerate(wallets[:25], 1):  # Discord limit: 25 fields
            short_addr = f"{wallet.address[:10]}...{wallet.address[-6:]}"
            label = wallet.label or "No label"
            profile_url = f"https://polymarket.com/profile/{wallet.address}"
            reason_text = f"\n*Reason: {wallet.reason}*" if wallet.reason else ""
            
            embed.add_field(
                name=f"{i}. {label}",
                value=f"[`{short_addr}`]({profile_url}){reason_text}",
                inline=True
            )
        
        if len(wallets) > 25:
            embed.set_footer(text=f"Showing 25 of {len(wallets)} wallets")
        
        await interaction.response.send_message(embed=embed)
    
    @app_commands.command(name="status", description="Show scanner status")
    async def status(self, interaction: discord.Interaction) -> None:
        """Show the current scanner status."""
        stats = self.bot.scanner.stats
        wallets = await self.bot.db.get_all_wallets()
        
        embed = discord.Embed(
            title="📊 Scanner Status",
            color=discord.Color.green() if self.bot.scanner.is_running else discord.Color.red()
        )
        
        embed.add_field(
            name="Status",
            value="🟢 Running" if self.bot.scanner.is_running else "🔴 Stopped",
            inline=True
        )
        embed.add_field(
            name="Tracked Wallets",
            value=str(len(wallets)),
            inline=True
        )
        embed.add_field(
            name="Scan Interval",
            value=f"{self.bot.scanner.db and 30}s",  # From config
            inline=True
        )
        embed.add_field(
            name="Scans Completed",
            value=str(stats.get("scans_completed", 0)),
            inline=True
        )
        embed.add_field(
            name="Trades Found",
            value=str(stats.get("trades_found", 0)),
            inline=True
        )
        embed.add_field(
            name="Notifications Sent",
            value=str(stats.get("notifications_sent", 0)),
            inline=True
        )
        
        last_scan = stats.get("last_scan")
        if last_scan:
            embed.set_footer(text=f"Last scan: {last_scan}")
        
        await interaction.response.send_message(embed=embed)
    
    @app_commands.command(name="scan", description="Trigger an immediate scan")
    async def scan_now(self, interaction: discord.Interaction) -> None:
        """Trigger an immediate scan of all wallets."""
        await interaction.response.defer(thinking=True)
        
        result = await self.bot.scanner.scan_once()
        
        await interaction.followup.send(
            f"✅ Scan completed in **{result['duration']:.2f}s**\n"
            f"• Wallets scanned: **{result['wallets_scanned']}**\n"
            f"• New trades found: **{result['new_trades']}**"
        )
    
    @app_commands.command(name="help", description="Show help information")
    async def help_command(self, interaction: discord.Interaction) -> None:
        """Show help information."""
        embed = discord.Embed(
            title="🔍 Polymarket Wallet Tracker",
            description="Track Polymarket wallets and get notifications when they trade.",
            color=discord.Color.blurple()
        )
        
        embed.add_field(
            name="/add <wallet> [label]",
            value="Add a wallet to track. Optionally provide a label.",
            inline=False
        )
        embed.add_field(
            name="/remove <wallet>",
            value="Stop tracking a wallet.",
            inline=False
        )
        embed.add_field(
            name="/list",
            value="Show all tracked wallets.",
            inline=False
        )
        embed.add_field(
            name="/status",
            value="Show scanner status and statistics.",
            inline=False
        )
        embed.add_field(
            name="/scan",
            value="Trigger an immediate scan of all wallets.",
            inline=False
        )
        
        embed.set_footer(text="Notifications are sent to configured webhook channels")
        
        await interaction.response.send_message(embed=embed)
