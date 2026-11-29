"""Actual values of US high-impact releases from the official publishers.

- BLS (api.bls.gov v2, key BLS_API_KEY): CPI, Core CPI, CPI y/y, Non-Farm Payrolls, Unemployment Rate,
  Average Hourly Earnings, PPI
- BEA (apps.bea.gov, key BEA_API_KEY): PCE / Core PCE price index m/m, GDP q/q (annualized)
- Federal Reserve press RSS (no key): Federal Funds Rate (upper bound of the target range)

Values are converted to the same unit ForexFactory uses for its forecast ("0.3%", "210K", "4.50%").
Only data for the reference period of *this* release is accepted (never last month's number).
API keys are read from env settings only and are redacted from every log message.
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from src.core.logging import get_logger

logger = get_logger("official_macro_sources")

ET = timezone(timedelta(hours=-5))  # release dates are compared on the US Eastern calendar day (DST offset irrelevant here)
BLS_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
BEA_URL = "https://apps.bea.gov/api/data/"
FED_RSS_URL = "https://www.federalreserve.gov/feeds/press_monetary.xml"


@dataclass(frozen=True)
class IndicatorSpec:
    titles: Tuple[str, ...]      # ForexFactory titles without the "USD " prefix (case-insensitive exact match)
    source: str                  # BLS | BEA | FED
    method: str                  # PCT_MOM | PCT_YOY | DIFF_K | LEVEL | BEA_LINE | FED_RATE
    series: str                  # BLS series id / BEA table / "FFR"
    unit: str                    # "%" or "K"
    surprise_group: str          # key into the surprise threshold settings
    frequency: str = "M"         # M (monthly, previous month) | Q (quarterly, previous quarter)
    bea_line: Optional[str] = None  # BEA line selector: "1" or a LineDescription substring


INDICATORS: Tuple[IndicatorSpec, ...] = (
    IndicatorSpec(("CPI m/m",), "BLS", "PCT_MOM", "CUSR0000SA0", "%", "INFLATION"),
    IndicatorSpec(("Core CPI m/m",), "BLS", "PCT_MOM", "CUSR0000SA0L1E", "%", "INFLATION"),
    IndicatorSpec(("CPI y/y",), "BLS", "PCT_YOY", "CUUR0000SA0", "%", "INFLATION"),
    IndicatorSpec(("Core CPI y/y",), "BLS", "PCT_YOY", "CUUR0000SA0L1E", "%", "INFLATION"),
    IndicatorSpec(("Non-Farm Employment Change",), "BLS", "DIFF_K", "CES0000000001", "K", "NFP"),
    IndicatorSpec(("Unemployment Rate",), "BLS", "LEVEL", "LNS14000000", "%", "UNEMPLOYMENT"),
    IndicatorSpec(("Average Hourly Earnings m/m",), "BLS", "PCT_MOM", "CES0500000003", "%", "INFLATION"),
    IndicatorSpec(("PPI m/m",), "BLS", "PCT_MOM", "WPSFD4", "%", "PPI"),
    IndicatorSpec(("Core PCE Price Index m/m",), "BEA", "BEA_LINE", "T20807", "%", "INFLATION", "M", "excluding food and energy"),
    IndicatorSpec(("PCE Price Index m/m",), "BEA", "BEA_LINE", "T20807", "%", "INFLATION", "M", "1"),
    IndicatorSpec(("Advance GDP q/q", "Prelim GDP q/q", "Final GDP q/q", "GDP q/q"), "BEA", "BEA_LINE", "T10101", "%", "GDP", "Q", "1"),
    IndicatorSpec(("Federal Funds Rate",), "FED", "FED_RATE", "FFR", "%", "FED"),
)


@dataclass
class ActualValue:
    value: float
    display: str
    period: str
    source: str
    series: str


def match_indicator(title: str) -> Optional[IndicatorSpec]:
    name = re.sub(r"^USD\s+", "", (title or "").strip(), flags=re.I).lower()
    for spec in INDICATORS:
        if name in (t.lower() for t in spec.titles):
            return spec
    return None


def format_actual(value: float, unit: str) -> str:
    if unit == "K":
        return f"{int(round(value))}K"
    return f"{value:.2f}%" if abs(value - round(value, 1)) > 1e-9 else f"{value:.1f}%"


def expected_period(release: datetime, frequency: str) -> str:
    """Reference period of a release: previous month ('2026M10') or previous quarter ('2026Q3')."""
    d = release.astimezone(ET)
    if frequency == "Q":
        q = (d.month - 1) // 3 + 1
        year, q = (d.year, q - 1) if q > 1 else (d.year - 1, 4)
        return f"{year}Q{q}"
    year, month = (d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12)
    return f"{year}M{month:02d}"


def parse_fed_number(raw: str) -> Optional[float]:
    """'4-1/4' -> 4.25, '4' -> 4.0, '3/4' -> 0.75, '4.25' -> 4.25."""
    raw = raw.strip()
    m = re.fullmatch(r"(\d+)-(\d+)/(\d+)", raw)
    if m:
        return int(m.group(1)) + int(m.group(2)) / int(m.group(3))
    m = re.fullmatch(r"(\d+)/(\d+)", raw)
    if m:
        return int(m.group(1)) / int(m.group(2))
    try:
        return float(raw)
    except ValueError:
        return None


def _rss_field(item: str, tag: str) -> Optional[str]:
    """RSS field text with CDATA wrappers removed (the Fed feed wraps link / pubDate in CDATA)."""
    m = re.search(rf"<{tag}>(.*?)</{tag}>", item, flags=re.S)
    if not m:
        return None
    return re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", m.group(1), flags=re.S).strip()


_FED_RANGE = re.compile(r"target range for the federal funds rate\s+(?:at|to)\s+([\d\-/\.]+)\s+to\s+([\d\-/\.]+)\s+percent", re.I)


def parse_fed_statement_upper_bound(text: str) -> Optional[float]:
    m = _FED_RANGE.search(re.sub(r"\s+", " ", text or ""))
    return parse_fed_number(m.group(2)) if m else None


class OfficialMacroFetcher:
    """Fetches actual values; `http_get` / `http_post` are injectable for tests."""

    def __init__(self, bls_api_key: Optional[str] = None, bea_api_key: Optional[str] = None,
                 http_get: Optional[Callable[..., Any]] = None, http_post: Optional[Callable[..., Any]] = None,
                 timeout: float = 5.0):
        if bls_api_key is None or bea_api_key is None:
            from src.core.config import settings
            bls_api_key = settings.bls_api_key if bls_api_key is None else bls_api_key
            bea_api_key = settings.bea_api_key if bea_api_key is None else bea_api_key
        self.bls_api_key = (bls_api_key or "").strip()
        self.bea_api_key = (bea_api_key or "").strip()
        self.timeout = timeout
        self._http_get = http_get
        self._http_post = http_post

    # -------------------------------------------------------------- helpers

    def key_status(self) -> Dict[str, bool]:
        return {"bls_key_configured": bool(self.bls_api_key), "bea_key_configured": bool(self.bea_api_key)}

    def can_fetch(self, spec: IndicatorSpec) -> bool:
        return spec.source == "FED" or (spec.source == "BLS" and bool(self.bls_api_key)) or (spec.source == "BEA" and bool(self.bea_api_key))

    def redact(self, text: str) -> str:
        out = str(text)
        for secret in (self.bls_api_key, self.bea_api_key):
            if secret:
                out = out.replace(secret, "***")
        return out

    async def _get(self, url: str, params: Optional[dict] = None) -> Any:
        if self._http_get:
            return await self._http_get(url, params=params)
        async with httpx.AsyncClient(timeout=self.timeout, headers={"User-Agent": "Mozilla/5.0"}) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            return resp.json() if "json" in resp.headers.get("content-type", "") else resp.text

    async def _post(self, url: str, payload: dict) -> Any:
        if self._http_post:
            return await self._http_post(url, json=payload)
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()

    # -------------------------------------------------------------- public

    async def fetch(self, spec: IndicatorSpec, release: datetime, now: Optional[datetime] = None) -> Optional[ActualValue]:
        """Actual value for this release, or None if not published yet / unavailable / key missing."""
        if not self.can_fetch(spec):
            return None
        try:
            if spec.source == "BLS":
                return await self._fetch_bls(spec, release)
            if spec.source == "BEA":
                return await self._fetch_bea(spec, release)
            return await self._fetch_fed(release)
        except Exception as exc:
            logger.warning("official_macro_fetch_failed", source=spec.source, series=spec.series,
                           error=self.redact(f"{type(exc).__name__}: {exc}"))
            return None

    async def _fetch_bls(self, spec: IndicatorSpec, release: datetime) -> Optional[ActualValue]:
        year = release.astimezone(ET).year
        data = await self._post(BLS_URL, {
            "seriesid": [spec.series],
            "startyear": str(year - 2),
            "endyear": str(year),
            "registrationkey": self.bls_api_key,
        })
        if (data or {}).get("status") != "REQUEST_SUCCEEDED":
            logger.warning("bls_request_not_succeeded", series=spec.series, message=self.redact(str((data or {}).get("message"))))
            return None
        series = ((data.get("Results") or {}).get("series") or [{}])[0]
        points = [p for p in series.get("data", []) if str(p.get("period", "")).startswith("M") and p.get("period") != "M13"]
        obs = {f"{p['year']}{p['period']}": float(p["value"]) for p in points if p.get("value") not in (None, "", "-")}
        target = expected_period(release, "M")
        if target not in obs:
            return None  # this release's month is not published yet
        y, m = int(target[:4]), int(target[5:])
        prev = f"{y}M{m - 1:02d}" if m > 1 else f"{y - 1}M12"
        year_ago = f"{y - 1}M{m:02d}"
        latest = obs[target]
        if spec.method == "PCT_MOM":
            if prev not in obs:
                return None
            value = round((latest / obs[prev] - 1.0) * 100.0, 1)
        elif spec.method == "PCT_YOY":
            if year_ago not in obs:
                return None
            value = round((latest / obs[year_ago] - 1.0) * 100.0, 1)
        elif spec.method == "DIFF_K":
            if prev not in obs:
                return None
            value = round(latest - obs[prev])
        else:
            value = round(latest, 1)
        return ActualValue(value, format_actual(value, spec.unit), target, "BLS", spec.series)

    async def _fetch_bea(self, spec: IndicatorSpec, release: datetime) -> Optional[ActualValue]:
        year = release.astimezone(ET).year
        data = await self._get(BEA_URL, params={
            "UserID": self.bea_api_key,
            "method": "GetData",
            "DataSetName": "NIPA",
            "TableName": spec.series,
            "Frequency": spec.frequency,
            "Year": f"{year},{year - 1}",
            "ResultFormat": "JSON",
        })
        results = ((data or {}).get("BEAAPI") or {}).get("Results") or {}
        if isinstance(results, list):
            results = results[0] if results else {}
        rows = results.get("Data") or []
        target = expected_period(release, spec.frequency)
        selector = spec.bea_line or "1"
        for row in rows:
            if row.get("TimePeriod") != target:
                continue
            line_ok = row.get("LineNumber") == selector if selector.isdigit() else selector.lower() in str(row.get("LineDescription", "")).lower()
            if not line_ok:
                continue
            try:
                value = round(float(str(row.get("DataValue")).replace(",", "")), 1)
            except ValueError:
                return None
            return ActualValue(value, format_actual(value, spec.unit), target, "BEA", spec.series)
        return None

    async def _fetch_fed(self, release: datetime) -> Optional[ActualValue]:
        rss = await self._get(FED_RSS_URL)
        rss_text = rss if isinstance(rss, str) else str(rss)
        release_day = release.astimezone(ET).date()
        for item in re.findall(r"<item>(.*?)</item>", rss_text, flags=re.S):
            title = _rss_field(item, "title")
            link = _rss_field(item, "link")
            pub = _rss_field(item, "pubDate")
            if not (title and link and pub) or "fomc statement" not in title.lower():
                continue
            try:
                pub_dt = datetime.strptime(pub[:25].strip(), "%a, %d %b %Y %H:%M:%S")
            except ValueError:
                continue
            if pub_dt.date() != release_day:
                continue
            page = await self._get(link)
            upper = parse_fed_statement_upper_bound(page if isinstance(page, str) else str(page))
            if upper is None:
                return None
            return ActualValue(upper, f"{upper:.2f}%", release_day.isoformat(), "FED", "FFR")
        return None
