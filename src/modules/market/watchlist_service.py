"""Service managing persistent user watchlists for CEX & on-chain Meme coins."""
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, Any, List, Optional
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import Watchlist, WatchlistItem
from src.modules.market.meme_price_aggregator import MemePriceAggregator

logger = get_logger("watchlist_service")


class WatchlistService:
    """Manages custom coins and on-chain meme tokens in watchlist with real-time pricing."""

    def __init__(self, session: Optional[AsyncSession] = None):
        self._session = session
        self.aggregator = MemePriceAggregator()

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("Database session not bound to WatchlistService")
        return self._session

    async def get_or_create_default_watchlist(self) -> Watchlist:
        """Retrieve default watchlist or create one if empty."""
        stmt = select(Watchlist).where(Watchlist.is_default.is_(True)).limit(1)
        res = await self.session.execute(stmt)
        wl = res.scalar_one_or_none()
        if not wl:
            wl = Watchlist(name="Danh Mục Theo Dõi Chính", is_default=True)
            self.session.add(wl)
            await self.session.commit()
            await self.session.refresh(wl)
        return wl

    async def seed_initial_watchlist_if_empty(self) -> None:
        """Seed initial popular coins and memes if watchlist is brand new."""
        wl = await self.get_or_create_default_watchlist()
        stmt = select(WatchlistItem).where(WatchlistItem.watchlist_id == wl.id).limit(1)
        res = await self.session.execute(stmt)
        if res.scalar_one_or_none() is None:
            # Seed default core pairs & trending meme tokens
            initial_coins = [
                {"symbol": "BTC/USDT", "token_name": "Bitcoin", "network": "CORE", "exchange": "BINANCE / OKX"},
                {"symbol": "SOL/USDT", "token_name": "Solana", "network": "CORE", "exchange": "BINANCE / OKX"},
                {"symbol": "DOGE/USDT", "token_name": "Dogecoin (OKX Spot)", "network": "OKX SPOT", "exchange": "OKX"},
                {"symbol": "PEPE/USDT", "token_name": "Pepe (OKX Spot)", "network": "OKX SPOT", "exchange": "OKX"},
                {
                    "symbol": "$CHILLGUY",
                    "token_name": "Just a chill guy",
                    "network": "SOLANA",
                    "ca": "7xKXtg2CW87d97TXJSDPBD5jBkheTqA83TZRuJosgAsU",
                    "exchange": "DEX (Raydium)",
                },
                {
                    "symbol": "$FWOG",
                    "token_name": "Fwog on Solana",
                    "network": "SOLANA",
                    "ca": "A8C3xuqscfmyLrte3VMsqE4KzkTwGuy2S5mqdf26pump",
                    "exchange": "DEX (Pump.fun)",
                }
            ]
            for c in initial_coins:
                item = WatchlistItem(
                    watchlist_id=wl.id,
                    symbol=c["symbol"],
                    token_name=c.get("token_name"),
                    network=c.get("network"),
                    contract_address=c.get("ca"),
                    source_exchange=c.get("exchange"),
                    is_active=True,
                )
                self.session.add(item)
            await self.session.commit()

    async def list_watchlist(self) -> List[Dict[str, Any]]:
        """List all items in default watchlist with live quotes from OKX and DexScreener."""
        await self.seed_initial_watchlist_if_empty()
        wl = await self.get_or_create_default_watchlist()
        stmt = select(WatchlistItem).where(WatchlistItem.watchlist_id == wl.id).order_by(WatchlistItem.id.asc())
        res = await self.session.execute(stmt)
        items = res.scalars().all()

        import asyncio

        async def _fetch_item_data(i: WatchlistItem) -> Dict[str, Any]:
            query_target = i.contract_address or i.symbol
            try:
                quote = await self.aggregator.fetch_token_quote(query_target)
            except Exception:
                quote = None

            price = quote["price_usd"] if quote else float(i.cached_price_usd or 0.0)
            change = quote["change_24h_pct"] if quote else float(i.cached_change_24h_pct or 0.0)
            vol = quote["volume_24h_usd"] if quote else float(i.volume_24h_usd or 0.0)
            liq = quote["liquidity_usd"] if quote else float(i.liquidity_usd or 0.0)
            source = quote["source_exchange"] if quote else (i.source_exchange or "OKX / DEX")

            return {
                "id": i.id,
                "symbol": i.symbol,
                "token_name": i.token_name or (quote.get("token_name") if quote else i.symbol),
                "network": i.network or (quote.get("network") if quote else "CRYPTO"),
                "contract_address": i.contract_address,
                "source_exchange": source,
                "price_usd": price,
                "change_24h_pct": change,
                "volume_24h_usd": vol,
                "liquidity_usd": liq,
                "dex_url": quote.get("dex_url") if quote else None,
                "added_at": i.added_at.isoformat() if i.added_at else None,
            }

        output = await asyncio.gather(*[_fetch_item_data(item) for item in items])
        return list(output)

    async def add_item(self, query_or_symbol: str) -> Dict[str, Any]:
        """Add a token or meme coin to watchlist by searching OKX / DexScreener."""
        wl = await self.get_or_create_default_watchlist()
        clean = query_or_symbol.strip()

        # Fetch live quote
        quote = await self.aggregator.fetch_token_quote(clean)
        if quote and quote.get("symbol"):
            sym = quote["symbol"]
        elif len(clean) >= 32:
            sym = f"${clean[:5]}...{clean[-4:]}"
        else:
            sym = clean.upper()

        # Check if already exists in watchlist
        stmt = select(WatchlistItem).where(
            WatchlistItem.watchlist_id == wl.id,
            (WatchlistItem.symbol == sym) | (WatchlistItem.contract_address == clean)
        )
        res = await self.session.execute(stmt)
        existing = res.scalar_one_or_none()

        if existing:
            # Update cached fields
            if quote:
                existing.cached_price_usd = Decimal(str(quote["price_usd"]))
                existing.cached_change_24h_pct = Decimal(str(quote["change_24h_pct"]))
                existing.source_exchange = quote.get("source_exchange")
            await self.session.commit()
            return {
                "message": f"Token {sym} đã có sẵn trong danh sách theo dõi",
                "item": {
                    "id": existing.id,
                    "symbol": existing.symbol,
                    "token_name": existing.token_name,
                    "contract_address": existing.contract_address,
                    "price_usd": quote["price_usd"] if quote else None,
                }
            }

        # Create new watchlist item
        new_item = WatchlistItem(
            watchlist_id=wl.id,
            symbol=sym,
            token_name=quote.get("token_name") if quote else sym,
            network=quote.get("network") if quote else ("SOLANA" if len(clean) >= 32 else "CORE"),
            contract_address=quote.get("contract_address") if quote else (clean if len(clean) >= 32 else None),
            source_exchange=quote.get("source_exchange") if quote else "OKX / DEX",
            cached_price_usd=Decimal(str(quote["price_usd"])) if quote else None,
            cached_change_24h_pct=Decimal(str(quote["change_24h_pct"])) if quote else None,
            volume_24h_usd=Decimal(str(quote["volume_24h_usd"])) if quote and quote.get("volume_24h_usd") else None,
            liquidity_usd=Decimal(str(quote["liquidity_usd"])) if quote and quote.get("liquidity_usd") else None,
            is_active=True,
        )
        self.session.add(new_item)
        await self.session.commit()
        await self.session.refresh(new_item)

        logger.info("watchlist_item_added", symbol=sym, exchange=new_item.source_exchange)
        return {
            "message": f"Đã thêm thành công {sym} vào danh sách theo dõi!",
            "item": {
                "id": new_item.id,
                "symbol": new_item.symbol,
                "token_name": new_item.token_name,
                "network": new_item.network,
                "contract_address": new_item.contract_address,
                "source_exchange": new_item.source_exchange,
                "price_usd": quote["price_usd"] if quote else None,
                "change_24h_pct": quote["change_24h_pct"] if quote else None,
            }
        }

    async def remove_item(self, symbol_or_ca: str) -> bool:
        """Remove a token or contract address from the default watchlist."""
        wl = await self.get_or_create_default_watchlist()
        target = symbol_or_ca.strip()

        norm_target = target.upper()
        norm_pair = f"{norm_target}/USDT" if not norm_target.endswith("/USDT") else norm_target
        norm_base = norm_target.replace("/USDT", "").replace("$", "")
        norm_dollar = f"${norm_base}"

        stmt = delete(WatchlistItem).where(
            WatchlistItem.watchlist_id == wl.id,
            (WatchlistItem.symbol == target) |
            (WatchlistItem.symbol == norm_target) |
            (WatchlistItem.symbol == norm_pair) |
            (WatchlistItem.symbol == norm_base) |
            (WatchlistItem.symbol == norm_dollar) |
            (WatchlistItem.contract_address == target)
        )
        res = await self.session.execute(stmt)
        await self.session.commit()
        return (res.rowcount or 0) > 0
