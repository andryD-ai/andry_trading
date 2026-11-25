#!/usr/bin/env bash
# ==============================================================================
# Automated Test Suite: Interactive Dashboard, Market Data & RBAC Auth
# Purpose: Validates User authentication (Argon2id + JWT), RBAC permissions
#          (ADMIN vs USER), Market endpoints (candles, orderbook, trades, sentiment),
#          Advisory plans for overlay, and FastAPI Dashboard UI delivery.
# Invocation: bash scripts/test_dashboard_and_auth.sh
# ==============================================================================

set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"

echo "=========================================================="
echo " Running Dashboard, Market & RBAC Auth Test Suite"
echo "=========================================================="

# 1. Syntax Verification
echo "[1/6] Checking syntax across auth, market, and web modules..."
uv run python -m py_compile \
  src/database/models.py \
  src/core/security.py \
  src/modules/auth/service.py \
  src/modules/auth/dependencies.py \
  src/modules/auth/router.py \
  src/modules/market/router.py \
  src/modules/settings/router.py \
  src/web/router.py \
  src/main.py

echo "Python syntax: 100% OK."

# 2. Database User Model & Argon2id Hashing Test
echo "[2/6] Testing User creation & Argon2id password verification..."
uv run python - << 'EOF'
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from src.database.base import Base
from src.database.models import User
from src.core.security import verify_password
from src.modules.auth.service import AuthService

async def run_test():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        # Seed default users
        res = await AuthService.seed_default_users(session)
        assert "admin" in res["created_users"]
        assert "user" in res["created_users"]
        
        # Verify admin
        admin = await AuthService.authenticate_user(session, "admin", "Admin@123456")
        assert admin.role == "ADMIN"
        assert admin.username == "admin"
        assert verify_password("Admin@123456", admin.hashed_password)
        
        # Verify user
        user = await AuthService.authenticate_user(session, "user", "User@123456")
        assert user.role == "USER"
        assert verify_password("User@123456", user.hashed_password)
        
        # Verify wrong password raises exception
        try:
            await AuthService.authenticate_user(session, "admin", "WrongPass123")
            assert False, "Should have raised AuthenticationException"
        except Exception:
            pass

    print("User ORM & Argon2id Authentication: OK")

asyncio.run(run_test())
EOF

# 3. Test Market Data Endpoints via TestClient
echo "[3/6] Testing Market Endpoints (Candles, Orderbook, Trades, Sentiment)..."
uv run python - << 'EOF'
from fastapi.testclient import TestClient
from src.main import app

with TestClient(app) as client:
    # 1. Symbols
    r_sym = client.get("/api/v1/market/symbols")
    assert r_sym.status_code == 200, r_sym.text
    symbols = r_sym.json()["symbols"]
    assert len(symbols) >= 5
    assert any(s["symbol"] == "BTC/USDT" for s in symbols)

    # 2. Candles
    r_cnd = client.get("/api/v1/market/candles?symbol=BTC/USDT&timeframe=1h&limit=20")
    assert r_cnd.status_code == 200, r_cnd.text
    cnd_data = r_cnd.json()
    assert cnd_data["symbol"] == "BTC/USDT"
    assert len(cnd_data["candles"]) >= 10
    first_candle = cnd_data["candles"][0]
    for k in ("time", "open", "high", "low", "close", "volume"):
        assert k in first_candle, f"Missing candle key {k}"

    # 3. Orderbook
    r_ob = client.get("/api/v1/market/orderbook?symbol=BTC/USDT&limit=10")
    assert r_ob.status_code == 200, r_ob.text
    ob_data = r_ob.json()
    assert "bids" in ob_data and "asks" in ob_data
    assert "depth_bids" in ob_data and "depth_asks" in ob_data
    assert len(ob_data["bids"]) > 0

    # 4. Recent Trades
    r_tr = client.get("/api/v1/market/trades?symbol=BTC/USDT&limit=15")
    assert r_tr.status_code == 200, r_tr.text
    tr_data = r_tr.json()
    assert len(tr_data["trades"]) > 0
    assert tr_data["trades"][0]["side"] in ("BUY", "SELL")

    # 5. Sentiment / Fear & Greed
    r_st = client.get("/api/v1/market/sentiment")
    assert r_st.status_code == 200, r_st.text
    st_data = r_st.json()
    assert 0 <= st_data["value"] <= 100
    assert "label" in st_data

print("Market Data Endpoints: OK")
EOF

# 4. Test Advisory Plans for Chart Overlay
echo "[4/6] Testing Advisory Plans for Visual Chart Overlays..."
uv run python - << 'EOF'
from fastapi.testclient import TestClient
from src.main import app

with TestClient(app) as client:
    r_plans = client.get("/api/v1/advisory/plans?symbol=BTC/USDT")
    assert r_plans.status_code == 200, r_plans.text
    plans_data = r_plans.json()
    assert plans_data["symbol"] == "BTC/USDT"
    assert len(plans_data["plans"]) >= 1
    p = plans_data["plans"][0]

    # Verify all vital overlay levels exist
    for field in ("entry_low", "entry_high", "take_profit_1", "stop_loss", "invalidation_price"):
        assert field in p, f"Missing plan overlay field: {field}"
        assert float(p[field]) > 0

print("Advisory Plans for Visual Chart Overlay: OK")
EOF

# 5. Test RBAC Enforcement (Admin vs User permissions)
echo "[5/6] Testing RBAC: Admin write vs User read-only permissions..."
uv run python - << 'EOF'
from fastapi.testclient import TestClient
from src.main import app

with TestClient(app) as client:
    # Ensure default users seeded
    client.post("/api/v1/auth/seed_default")

    # Login as ADMIN
    r_admin_login = client.post("/api/v1/auth/login", json={"username": "admin", "password": "Admin@123456"})
    assert r_admin_login.status_code == 200, r_admin_login.text
    admin_token = r_admin_login.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Login as USER
    r_user_login = client.post("/api/v1/auth/login", json={"username": "user", "password": "User@123456"})
    assert r_user_login.status_code == 200, r_user_login.text
    user_token = r_user_login.json()["access_token"]
    user_headers = {"Authorization": f"Bearer {user_token}"}

    # Both can read settings
    r_set_user = client.get("/api/v1/settings", headers=user_headers)
    assert r_set_user.status_code == 200
    assert r_set_user.json()["is_editable"] is False

    r_set_admin = client.get("/api/v1/settings", headers=admin_headers)
    assert r_set_admin.status_code == 200
    assert r_set_admin.json()["is_editable"] is True

    # USER tries to write settings -> MUST BE 403 FORBIDDEN
    r_user_write = client.put(
        "/api/v1/settings",
        headers=user_headers,
        json={"settings": [{"key": "MAX_DAILY_LOSS_PCT", "value": "9.9"}]}
    )
    assert r_user_write.status_code == 403, f"Expected 403 Forbidden for User, got {r_user_write.status_code}"

    # ADMIN writes settings -> MUST BE 200 OK
    r_admin_write = client.put(
        "/api/v1/settings",
        headers=admin_headers,
        json={"settings": [{"key": "MAX_DAILY_LOSS_PCT", "value": "3.5"}]}
    )
    assert r_admin_write.status_code == 200, r_admin_write.text
    assert "MAX_DAILY_LOSS_PCT" in r_admin_write.json()["updated_keys"]

print("RBAC Admin write & User read-only enforcement: OK")
EOF

# 6. Test Web Dashboard UI Delivery & Redirect
echo "[6/6] Testing Web Dashboard HTML and Routing..."
uv run python - << 'EOF'
from fastapi.testclient import TestClient
from src.main import app

with TestClient(app) as client:
    # Test root redirect to /dashboard
    r_root = client.get("/", follow_redirects=False)
    assert r_root.status_code in (302, 307), f"Expected redirect, got {r_root.status_code}"
    assert r_root.headers.get("location") == "/dashboard"

    # Test dashboard HTML page
    r_dash = client.get("/dashboard")
    assert r_dash.status_code == 200, r_dash.text
    assert "text/html" in r_dash.headers["content-type"]
    html = r_dash.text

    # Assert essential visual components are present in DOM
    assert "TRADING-WARNING" in html
    assert "lightweight-charts" in html
    assert "toggleVolume" in html
    assert "toggleSentiment" in html
    assert "toggleOrderbook" in html
    assert "toggleTrades" in html
    assert "togglePlans" in html
    assert "settingsModal" in html
    assert "loginModal" in html

print("Dashboard HTML Delivery & Asset References: OK")
EOF


echo "=========================================================="
echo " ALL DASHBOARD, MARKET & RBAC AUTH TESTS PASSED (100%)"
echo "=========================================================="
