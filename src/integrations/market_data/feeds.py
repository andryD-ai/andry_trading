"""Real market-intelligence feeds (replace the former hardcoded samples).

- ETF flows   : SoSoValue OpenAPI (free key SOSOVALUE_API_KEY, header x-soso-api-key), US spot BTC / ETH daily totals
- News        : RSS from CoinDesk, CoinTelegraph, The Block, Decrypt (no key)
- On-chain    : Etherscan V2 (free key ETHERSCAN_API_KEY) on a configurable list of exchange hot wallets
                (USDT / USDC and ETH transfers in/out), plus mempool.space for very large BTC transactions (no key)

Every fetcher returns [] when its source is unavailable or its key is missing - nothing is ever synthesized.
Keys are read from env settings only and redacted from logs.
"""
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Dict, Iterable, List, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from src.core.logging import get_logger

logger = get_logger("market_data_feeds")

SOSOVALUE_BASE = "https://openapi.sosovalue.com/openapi/v1"
ETHERSCAN_V2 = "https://api.etherscan.io/v2/api"
MEMPOOL_RECENT = "https://mempool.space/api/mempool/recent"

NEWS_FEEDS = (
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss"),
    ("CoinTelegraph", "https://cointelegraph.com/rss"),
    ("The Block", "https://www.theblock.co/rss.xml"),
    ("Decrypt", "https://decrypt.co/feed"),
)
CRYPTO_KEYWORDS = ("bitcoin", "btc", "ethereum", "eth", "crypto", "stablecoin", "solana", "etf", "defi", "token",
                   "blockchain", "binance", "coinbase", "sec ", "xrp", "web3", "exchange", "altcoin", "memecoin")
HIGH_IMPACT_KEYWORDS = ("hack", "exploit", "drained", "breach", "sec ", "lawsuit", "etf approval", "approves", "approved",
                        "bankrupt", "insolven", "halts withdrawals", "delist", "fed ", "rate cut", "rate hike", "tariff")
SYMBOL_PATTERNS = {"BTC": r"\b(bitcoin|btc)\b", "ETH": r"\b(ethereum|ether|eth)\b", "SOL": r"\b(solana|sol)\b",
                   "XRP": r"\bxrp\b", "BNB": r"\bbnb\b", "DOGE": r"\b(dogecoin|doge)\b"}

STABLECOINS = {
    "0xdac17f958d2ee523a2206206994597c13d831ec7": ("USDT", 6),
    "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48": ("USDC", 6),
}
# Default exchange hot wallets (Ethereum). Verify labels on etherscan.io; override with ONCHAIN_EXCHANGE_WALLETS.
DEFAULT_EXCHANGE_WALLETS = {
    "0x28c6c06298d514db089934071355e5743bf21d60": "Binance",
    "0x21a31ee1afc51d94c2efccaa2092ad1028285549": "Binance",
    "0xa9d1e08c7793af67e9d92fe308d5697fb81d3e43": "Coinbase",
    "0x6cc5f688a315f3dc28a7781717a9a798a59fda7b": "OKX",
    "0x267be1c1d684f78cb4f6a176c4911b741e4ffdc0": "Kraken",
    "0xf89d7b9c864f589bbf53a82105107622b35eaa40": "Bybit",
}


REAL_SOURCES = {
    "ETF_FLOW": ("SoSoValue",),
    "ONCHAIN_FLOW": ("Etherscan", "mempool.space"),
    "CRYPTO_NEWS": tuple(name for name, _ in NEWS_FEEDS),
}
LEGACY_SYNTHETIC_CATEGORIES = ("MACRO_ECONOMIC",)


def real_feed_filter():
    """
    SQLAlchemy condition excluding rows produced by the former hardcoded sample generators
    (they stay in the table until retention expires but must never feed dashboards or trading context).
    """
    from sqlalchemy import and_, not_, or_
    from src.database.models import MarketIntelligenceArticle as A

    real_rows = [and_(A.category == cat, A.source_name.in_(names)) for cat, names in REAL_SOURCES.items()]
    other = and_(not_(A.category.in_(list(REAL_SOURCES.keys()) + list(LEGACY_SYNTHETIC_CATEGORIES))))
    return or_(*real_rows, other)


def strip_tracking(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def _text(el: Optional[ET.Element]) -> str:
    return (el.text or "").strip() if el is not None else ""


def parse_rss(xml_text: str, source: str, limit: int = 15) -> List[Dict[str, Any]]:
    """RSS 2.0 items -> CRYPTO_NEWS article dicts (HTML stripped, tracking params removed)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    out: List[Dict[str, Any]] = []
    for item in root.iter("item"):
        title = re.sub(r"\s+", " ", _text(item.find("title")))
        link = _text(item.find("link"))
        if not title or not link:
            continue
        desc = re.sub(r"<[^>]+>", " ", _text(item.find("description")))
        desc = re.sub(r"\s+", " ", desc).strip()[:400]
        haystack = f" {title} {desc} ".lower()
        if source == "Decrypt" and not any(k in haystack for k in CRYPTO_KEYWORDS):
            continue  # Decrypt also publishes AI / gaming stories
        try:
            published = parsedate_to_datetime(_text(item.find("pubDate"))).astimezone(timezone.utc)
        except (TypeError, ValueError):
            published = datetime.now(timezone.utc)
        is_high = any(k in haystack for k in HIGH_IMPACT_KEYWORDS)
        symbols = [sym for sym, pat in SYMBOL_PATTERNS.items() if re.search(pat, haystack)]
        retention = 14 if is_high else 2
        out.append({
            "category": "CRYPTO_NEWS",
            "impact_level": "HIGH" if is_high else "MEDIUM",
            "source_name": source,
            "source_url": strip_tracking(link),
            "title": title[:500],
            "summary": desc,
            "symbols_mentioned": ",".join(symbols)[:128] or None,
            "is_high_value": is_high,
            "retention_days": retention,
            "published_at": published,
            "expires_at": published + timedelta(days=retention),
        })
        if len(out) >= limit:
            break
    return out


def _find_rows(payload: Any) -> List[Dict[str, Any]]:
    """SoSoValue wraps lists differently per endpoint: data / data.list / data.items."""
    data = payload.get("data") if isinstance(payload, dict) else payload
    if isinstance(data, dict):
        for key in ("list", "items", "records", "rows"):
            if isinstance(data.get(key), list):
                return data[key]
        return []
    return data if isinstance(data, list) else []


def parse_etf_summary(payload: Any, symbol: str) -> Optional[Dict[str, Any]]:
    """Most recent settled day (first row with a non-null total_net_inflow) -> ETF_FLOW article dict."""
    rows = sorted(_find_rows(payload), key=lambda r: str(r.get("date", "")), reverse=True)
    for row in rows:
        flow = row.get("total_net_inflow", row.get("totalNetInflow"))
        if flow in (None, "", "null"):
            continue
        try:
            flow_f = float(flow)
            day = datetime.strptime(str(row.get("date"))[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        abs_flow = abs(flow_f)
        impact = "HIGH" if abs_flow >= 300e6 else ("MEDIUM" if abs_flow >= 100e6 else "LOW")
        sign = "+" if flow_f >= 0 else "-"
        label = "Bitcoin" if symbol == "BTC" else "Ethereum"
        published = day + timedelta(hours=23)  # US session close of that trading day
        retention = 30 if impact == "HIGH" else 7
        assets = row.get("total_net_assets", row.get("totalNetAssets"))
        return {
            "category": "ETF_FLOW",
            "impact_level": impact,
            "source_name": "SoSoValue",
            "source_url": f"https://sosovalue.com/assets/etf/us-{symbol.lower()}-spot",
            "title": f"Spot {label} ETF (US) {day.date().isoformat()}: dòng tiền ròng {sign}${abs_flow / 1e6:,.1f}M",
            "summary": f"Tổng dòng tiền ròng ngày {day.date().isoformat()}: {sign}${abs_flow / 1e6:,.1f}M"
                       + (f" | Tổng tài sản ròng ${float(assets) / 1e9:,.2f}B" if assets not in (None, "") else ""),
            "symbols_mentioned": symbol,
            "etf_net_inflow_usd": Decimal(str(round(flow_f, 2))),
            "is_high_value": impact == "HIGH",
            "retention_days": retention,
            "published_at": published,
            "expires_at": published + timedelta(days=retention),
        }
    return None


def parse_exchange_wallets(raw: Optional[str]) -> Dict[str, str]:
    """ONCHAIN_EXCHANGE_WALLETS setting: JSON {"0xaddr": "Label"} or "Label:0xaddr,Label:0xaddr"."""
    if not raw:
        return dict(DEFAULT_EXCHANGE_WALLETS)
    raw = raw.strip()
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return {str(k).lower(): str(v) for k, v in data.items() if str(k).startswith("0x")}
    except ValueError:
        pass
    out = {}
    for part in raw.split(","):
        if ":" in part:
            label, addr = part.split(":", 1)
            if addr.strip().lower().startswith("0x"):
                out[addr.strip().lower()] = label.strip()
    return out or dict(DEFAULT_EXCHANGE_WALLETS)


def classify_transfers(transfers: Iterable[Dict[str, Any]], wallets: Dict[str, str], eth_price: float,
                       min_usd: float) -> List[Dict[str, Any]]:
    """
    Etherscan tokentx / txlist rows -> ONCHAIN_FLOW article dicts.
    Stablecoin into an exchange = STABLECOIN_INFLOW_PUMP; ETH into an exchange = CEX_DEPOSIT_DUMP_RISK;
    ETH out of an exchange = CEX_WITHDRAW_ACCUMULATION. Transfers between wallets of the same exchange are ignored.
    """
    out: Dict[str, Dict[str, Any]] = {}
    for tx in transfers:
        h = str(tx.get("hash", "")).lower()
        if not h or h in out:
            continue
        frm, to = str(tx.get("from", "")).lower(), str(tx.get("to", "")).lower()
        frm_label, to_label = wallets.get(frm), wallets.get(to)
        if not frm_label and not to_label:
            continue
        if frm_label and to_label and frm_label == to_label:
            continue  # internal hot/cold shuffle
        contract = str(tx.get("contractAddress", "")).lower()
        try:
            if contract:
                if contract not in STABLECOINS:
                    continue
                token, decimals = STABLECOINS[contract]
                amount = int(tx.get("value", "0")) / (10 ** decimals)
                usd = amount
            else:
                token = "ETH"
                amount = int(tx.get("value", "0")) / 1e18
                usd = amount * eth_price
            ts = datetime.fromtimestamp(int(tx.get("timeStamp", "0")), tz=timezone.utc)
        except (TypeError, ValueError):
            continue
        if usd < min_usd:
            continue
        if token in ("USDT", "USDC"):
            if not to_label:
                continue  # stablecoin withdrawals are not a buy signal on their own
            direction = "STABLECOIN_INFLOW_PUMP"
            text = f"{amount:,.0f} {token} (~${usd / 1e6:,.1f}M) nạp vào {to_label}"
        elif to_label:
            direction = "CEX_DEPOSIT_DUMP_RISK"
            text = f"{amount:,.0f} ETH (~${usd / 1e6:,.1f}M) nạp vào {to_label}"
        else:
            direction = "CEX_WITHDRAW_ACCUMULATION"
            text = f"{amount:,.0f} ETH (~${usd / 1e6:,.1f}M) rút khỏi {frm_label}"
        impact = "HIGH" if usd >= 50e6 else "MEDIUM"
        out[h] = {
            "category": "ONCHAIN_FLOW",
            "impact_level": impact,
            "source_name": "Etherscan",
            "source_url": f"https://etherscan.io/tx/{h}",
            "title": f"On-chain: {text}",
            "summary": text,
            "symbols_mentioned": "ETH" if token == "ETH" else token,
            "flow_direction": direction,
            "flow_volume_usd": Decimal(str(round(usd, 2))),
            "from_entity": frm_label or frm[:12],
            "to_entity": to_label or to[:12],
            "is_high_value": impact == "HIGH",
            "retention_days": 7,
            "published_at": ts,
            "expires_at": ts + timedelta(days=7),
        }
    return list(out.values())


def classify_btc_mempool(txs: Iterable[Dict[str, Any]], btc_price: float, min_btc: float) -> List[Dict[str, Any]]:
    now = datetime.now(timezone.utc)
    out = []
    for tx in txs:
        try:
            btc = int(tx.get("value", 0)) / 1e8
        except (TypeError, ValueError):
            continue
        if btc < min_btc:
            continue
        usd = btc * btc_price
        txid = str(tx.get("txid", ""))
        out.append({
            "category": "ONCHAIN_FLOW",
            "impact_level": "MEDIUM",
            "source_name": "mempool.space",
            "source_url": f"https://mempool.space/tx/{txid}",
            "title": f"On-chain: giao dịch BTC lớn {btc:,.0f} BTC (~${usd / 1e6:,.1f}M) chưa xác nhận",
            "summary": "Giao dịch BTC giá trị lớn trong mempool (không có nhãn ví sàn).",
            "symbols_mentioned": "BTC",
            "flow_direction": "WHALE_SWAP",
            "flow_volume_usd": Decimal(str(round(usd, 2))),
            "from_entity": None,
            "to_entity": None,
            "is_high_value": False,
            "retention_days": 3,
            "published_at": now,
            "expires_at": now + timedelta(days=3),
        })
    return out


class RealMarketFeeds:
    """Async fetchers; `http_get(url, params=None, headers=None)` is injectable for tests."""

    def __init__(self, sosovalue_key: Optional[str] = None, etherscan_key: Optional[str] = None,
                 http_get: Optional[Callable[..., Any]] = None, timeout: float = 8.0):
        if sosovalue_key is None or etherscan_key is None:
            from src.core.config import settings
            sosovalue_key = settings.sosovalue_api_key if sosovalue_key is None else sosovalue_key
            etherscan_key = settings.etherscan_api_key if etherscan_key is None else etherscan_key
        self.sosovalue_key = (sosovalue_key or "").strip()
        self.etherscan_key = (etherscan_key or "").strip()
        self.timeout = timeout
        self._http_get = http_get

    def key_status(self) -> Dict[str, bool]:
        return {"sosovalue_key_configured": bool(self.sosovalue_key), "etherscan_key_configured": bool(self.etherscan_key)}

    def redact(self, text: str) -> str:
        out = str(text)
        for secret in (self.sosovalue_key, self.etherscan_key):
            if secret:
                out = out.replace(secret, "***")
        return out

    async def _get(self, url: str, params: Optional[dict] = None, headers: Optional[dict] = None) -> Any:
        if self._http_get:
            return await self._http_get(url, params=params, headers=headers)
        hdrs = {"User-Agent": "Mozilla/5.0 (TradingWarning feed reader)"}
        hdrs.update(headers or {})
        async with httpx.AsyncClient(timeout=self.timeout, headers=hdrs, follow_redirects=True) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            return resp.json() if "json" in resp.headers.get("content-type", "") else resp.text

    async def _safe(self, label: str, coro):
        try:
            return await coro
        except Exception as exc:
            logger.warning("market_feed_fetch_failed", feed=label, error=self.redact(f"{type(exc).__name__}: {exc}"))
            return None

    async def fetch_etf_flows(self) -> List[Dict[str, Any]]:
        if not self.sosovalue_key:
            return []
        out = []
        for symbol in ("BTC", "ETH"):
            payload = await self._safe(f"sosovalue_{symbol}", self._get(
                f"{SOSOVALUE_BASE}/etfs/summary-history",
                params={"symbol": symbol, "country_code": "US"},
                headers={"x-soso-api-key": self.sosovalue_key},
            ))
            row = parse_etf_summary(payload, symbol) if payload else None
            if row:
                out.append(row)
        return out

    async def fetch_news(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for source, url in NEWS_FEEDS:
            xml_text = await self._safe(f"rss_{source}", self._get(url))
            if isinstance(xml_text, str):
                out.extend(parse_rss(xml_text, source))
        return out

    async def fetch_onchain_flows(self, wallets: Dict[str, str], eth_price: float, btc_price: float,
                                  min_usd: float = 10e6, min_btc: float = 500.0) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if self.etherscan_key and eth_price > 0:
            rows: List[Dict[str, Any]] = []
            for addr in wallets:
                for action in ("tokentx", "txlist"):
                    payload = await self._safe(f"etherscan_{action}", self._get(ETHERSCAN_V2, params={
                        "chainid": 1, "module": "account", "action": action, "address": addr,
                        "page": 1, "offset": 50, "sort": "desc", "apikey": self.etherscan_key,
                    }))
                    if isinstance(payload, dict) and isinstance(payload.get("result"), list):
                        rows.extend(payload["result"])
            out.extend(classify_transfers(rows, wallets, eth_price, min_usd))
        if btc_price > 0:
            txs = await self._safe("mempool_recent", self._get(MEMPOOL_RECENT))
            if isinstance(txs, list):
                out.extend(classify_btc_mempool(txs, btc_price, min_btc))
        return out
