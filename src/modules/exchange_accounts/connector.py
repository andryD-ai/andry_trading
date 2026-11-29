"""Live REST + HMAC connector for checking balances and API capabilities on CEX exchanges."""
import base64
import hashlib
import hmac
import time
from typing import Any, Dict, List, Optional
import httpx


async def test_exchange_connection(
    exchange_name: str,
    api_key: str,
    api_secret: str,
    passphrase: Optional[str] = None,
    is_testnet: bool = True,
) -> Dict[str, Any]:
    """Verify API credentials, fetch live account balances, and inspect trading/SL-TP/withdraw permissions."""
    ex = (exchange_name or "BINANCE").upper()
    if ex == "BINANCE":
        return await _test_binance(api_key, api_secret, is_testnet)
    if ex == "BYBIT":
        return await _test_bybit(api_key, api_secret, is_testnet)
    if ex == "OKX":
        return await _test_okx(api_key, api_secret, passphrase or "", is_testnet)
    if ex == "GATE":
        return await _test_gate(api_key, api_secret, is_testnet)
    return {
        "connected": False,
        "total_equity_usd": 0.0,
        "balances": [],
        "capabilities": {
            "check_balance": False,
            "place_order": False,
            "modify_sl_tp": False,
            "cancel_order": False,
            "withdraw_enabled_warning": False,
        },
        "error": f"Sàn '{ex}' chưa được hỗ trợ.",
    }


async def _test_binance(api_key: str, api_secret: str, is_testnet: bool) -> Dict[str, Any]:
    base_url = "https://testnet.binance.vision" if is_testnet else "https://api.binance.com"
    ts = int(time.time() * 1000)
    query = f"timestamp={ts}&recvWindow=5000"
    sig = hmac.new(api_secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()
    headers = {"X-MBX-APIKEY": api_key}

    caps = {
        "check_balance": False,
        "place_order": False,
        "modify_sl_tp": False,
        "cancel_order": False,
        "withdraw_enabled_warning": False,
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{base_url}/api/v3/account?{query}&signature={sig}", headers=headers)
            if resp.status_code != 200:
                err_msg = resp.text[:250]
                return {"connected": False, "total_equity_usd": 0.0, "balances": [], "capabilities": caps, "error": f"Binance HTTP {resp.status_code}: {err_msg}"}

            data = resp.json()
            caps["check_balance"] = True
            can_trade = bool(data.get("canTrade", True))
            caps["place_order"] = can_trade
            caps["modify_sl_tp"] = can_trade
            caps["cancel_order"] = can_trade

            balances: List[Dict[str, Any]] = []
            usdt_total = 0.0
            for b in data.get("balances", []):
                free_v = float(b.get("free", 0) or 0)
                lock_v = float(b.get("locked", 0) or 0)
                if free_v > 0 or lock_v > 0:
                    balances.append({"asset": b["asset"], "free": free_v, "locked": lock_v})
                    if b["asset"] in ("USDT", "USDC", "FDUSD"):
                        usdt_total += free_v + lock_v

            # Check API restrictions on Mainnet for withdraw safety warning
            if not is_testnet:
                try:
                    ts2 = int(time.time() * 1000)
                    q2 = f"timestamp={ts2}&recvWindow=5000"
                    s2 = hmac.new(api_secret.encode("utf-8"), q2.encode("utf-8"), hashlib.sha256).hexdigest()
                    r2 = await client.get(f"{base_url}/sapi/v1/account/apiRestrictions?{q2}&signature={s2}", headers=headers)
                    if r2.status_code == 200:
                        r2_data = r2.json()
                        caps["withdraw_enabled_warning"] = bool(r2_data.get("enableWithdrawals", False))
                        if "enableSpotAndMarginTrading" in r2_data:
                            spot_ok = bool(r2_data["enableSpotAndMarginTrading"])
                            caps["place_order"] = spot_ok
                            caps["modify_sl_tp"] = spot_ok
                            caps["cancel_order"] = spot_ok
                except Exception:
                    pass

            balances.sort(key=lambda x: x["free"] + x["locked"], reverse=True)
            return {
                "connected": True,
                "total_equity_usd": round(usdt_total, 2),
                "balances": balances[:20],
                "capabilities": caps,
                "error": None,
            }
    except Exception as exc:
        return {"connected": False, "total_equity_usd": 0.0, "balances": [], "capabilities": caps, "error": str(exc)}


async def _test_bybit(api_key: str, api_secret: str, is_testnet: bool) -> Dict[str, Any]:
    base_url = "https://api-testnet.bybit.com" if is_testnet else "https://api.bybit.com"
    ts = str(int(time.time() * 1000))
    recv_win = "5000"
    query = "accountType=UNIFIED"
    pre_sign = f"{ts}{api_key}{recv_win}{query}"
    sig = hmac.new(api_secret.encode("utf-8"), pre_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    headers = {
        "X-BAPI-API-KEY": api_key,
        "X-BAPI-SIGN": sig,
        "X-BAPI-TIMESTAMP": ts,
        "X-BAPI-RECV-WINDOW": recv_win,
    }
    caps = {
        "check_balance": False,
        "place_order": False,
        "modify_sl_tp": False,
        "cancel_order": False,
        "withdraw_enabled_warning": False,
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{base_url}/v5/account/wallet-balance?{query}", headers=headers)
            data = resp.json() if resp.status_code == 200 else {}
            if resp.status_code != 200 or data.get("retCode") != 0:
                return {"connected": False, "total_equity_usd": 0.0, "balances": [], "capabilities": caps, "error": f"Bybit error: {data.get('retMsg') or resp.text[:200]}"}

            caps["check_balance"] = True
            caps["place_order"] = True
            caps["modify_sl_tp"] = True
            caps["cancel_order"] = True

            balances: List[Dict[str, Any]] = []
            total_eq = 0.0
            for acct in data.get("result", {}).get("list", []):
                total_eq += float(acct.get("totalEquity", 0) or 0)
                for coin in acct.get("coin", []):
                    wb = float(coin.get("walletBalance", 0) or 0)
                    locked = float(coin.get("locked", 0) or 0)
                    if wb > 0 or locked > 0:
                        balances.append({"asset": coin["coin"], "free": max(0.0, wb - locked), "locked": locked})

            # Query API permissions
            try:
                ts2 = str(int(time.time() * 1000))
                pre2 = f"{ts2}{api_key}{recv_win}"
                sig2 = hmac.new(api_secret.encode("utf-8"), pre2.encode("utf-8"), hashlib.sha256).hexdigest()
                h2 = {
                    "X-BAPI-API-KEY": api_key,
                    "X-BAPI-SIGN": sig2,
                    "X-BAPI-TIMESTAMP": ts2,
                    "X-BAPI-RECV-WINDOW": recv_win,
                }
                r2 = await client.get(f"{base_url}/v5/user/query-api", headers=h2)
                if r2.status_code == 200 and r2.json().get("retCode") == 0:
                    perms = r2.json().get("result", {}).get("permissions", {})
                    read_only = int(r2.json().get("result", {}).get("readOnly", 0) or 0)
                    trade_ok = (read_only == 0) and (bool(perms.get("Spot")) or bool(perms.get("ContractTrade")))
                    caps["place_order"] = trade_ok
                    caps["modify_sl_tp"] = trade_ok
                    caps["cancel_order"] = trade_ok
                    caps["withdraw_enabled_warning"] = bool(perms.get("Wallet")) and ("Withdraw" in str(perms.get("Wallet")))
            except Exception:
                pass

            return {
                "connected": True,
                "total_equity_usd": round(total_eq, 2),
                "balances": balances[:20],
                "capabilities": caps,
                "error": None,
            }
    except Exception as exc:
        return {"connected": False, "total_equity_usd": 0.0, "balances": [], "capabilities": caps, "error": str(exc)}


async def _test_okx(api_key: str, api_secret: str, passphrase: str, is_testnet: bool) -> Dict[str, Any]:
    from datetime import datetime, timezone
    base_url = "https://www.okx.com"
    req_path = "/api/v5/account/balance"
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    pre_sign = f"{ts}GET{req_path}"
    sig = base64.b64encode(hmac.new(api_secret.encode("utf-8"), pre_sign.encode("utf-8"), hashlib.sha256).digest()).decode("utf-8")
    headers = {
        "OK-ACCESS-KEY": api_key,
        "OK-ACCESS-SIGN": sig,
        "OK-ACCESS-TIMESTAMP": ts,
        "OK-ACCESS-PASSPHRASE": passphrase,
    }
    if is_testnet:
        headers["x-simulated-trading"] = "1"

    caps = {
        "check_balance": False,
        "place_order": False,
        "modify_sl_tp": False,
        "cancel_order": False,
        "withdraw_enabled_warning": False,
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{base_url}{req_path}", headers=headers)
            data = resp.json() if resp.status_code == 200 else {}
            if resp.status_code != 200 or data.get("code") != "0":
                return {"connected": False, "total_equity_usd": 0.0, "balances": [], "capabilities": caps, "error": f"OKX error: {data.get('msg') or resp.text[:200]}"}

            caps["check_balance"] = True
            caps["place_order"] = True
            caps["modify_sl_tp"] = True
            caps["cancel_order"] = True
            balances: List[Dict[str, Any]] = []
            total_eq = 0.0
            for acct in data.get("data", []):
                total_eq += float(acct.get("totalEq", 0) or 0)
                for det in acct.get("details", []):
                    avail = float(det.get("availBal", 0) or 0)
                    frozen = float(det.get("frozenBal", 0) or 0)
                    if avail > 0 or frozen > 0:
                        balances.append({"asset": det["ccy"], "free": avail, "locked": frozen})
            return {
                "connected": True,
                "total_equity_usd": round(total_eq, 2),
                "balances": balances[:20],
                "capabilities": caps,
                "error": None,
            }
    except Exception as exc:
        return {"connected": False, "total_equity_usd": 0.0, "balances": [], "capabilities": caps, "error": str(exc)}


async def _test_gate(api_key: str, api_secret: str, is_testnet: bool) -> Dict[str, Any]:
    base_url = "https://fx-api-testnet.gateio.ws/api/v4" if is_testnet else "https://api.gateio.ws/api/v4"
    prefix = "/api/v4/spot/accounts"
    ts = str(int(time.time()))
    body_hash = hashlib.sha512(b"").hexdigest()
    pre_sign = f"GET\n{prefix}\n\n{body_hash}\n{ts}"
    sig = hmac.new(api_secret.encode("utf-8"), pre_sign.encode("utf-8"), hashlib.sha512).hexdigest()
    headers = {"KEY": api_key, "Timestamp": ts, "SIGN": sig}
    caps = {
        "check_balance": False,
        "place_order": False,
        "modify_sl_tp": False,
        "cancel_order": False,
        "withdraw_enabled_warning": False,
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{base_url}/spot/accounts", headers=headers)
            if resp.status_code != 200:
                return {"connected": False, "total_equity_usd": 0.0, "balances": [], "capabilities": caps, "error": f"Gate HTTP {resp.status_code}: {resp.text[:200]}"}
            caps["check_balance"] = True
            caps["place_order"] = True
            caps["modify_sl_tp"] = True
            caps["cancel_order"] = True
            balances = []
            usdt_total = 0.0
            for item in resp.json():
                av = float(item.get("available", 0) or 0)
                lk = float(item.get("locked", 0) or 0)
                if av > 0 or lk > 0:
                    balances.append({"asset": item["currency"], "free": av, "locked": lk})
                    if item["currency"] == "USDT":
                        usdt_total += av + lk
            return {
                "connected": True,
                "total_equity_usd": round(usdt_total, 2),
                "balances": balances[:20],
                "capabilities": caps,
                "error": None,
            }
    except Exception as exc:
        return {"connected": False, "total_equity_usd": 0.0, "balances": [], "capabilities": caps, "error": str(exc)}
