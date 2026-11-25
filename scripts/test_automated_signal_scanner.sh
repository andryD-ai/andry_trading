#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Autonomous Signal Scanner & Live Warning System
# Tests:
# 1. Manual Radar Scan Trigger (POST /api/v1/advisory/trigger_radar_scan)
# 2. Live Alerts Retrieval & Data Schema (GET /api/v1/advisory/live_alerts)
# 3. Telegram Alert Broadcasting (telegram_service.broadcast_alert format & execution)
# 4. Dismiss Alert Endpoint (POST /api/v1/advisory/dismiss_alert)
# 5. Dashboard HTML & Live Toast UI Components (btnAlertBell, dropdown, toast container, JS functions)
# ==============================================================================

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${PROJECT_ROOT}"

echo "======================================================================"
echo "🧪 Running Automated Tests: Autonomous Signal Scanner & Live Warnings"
echo "======================================================================"

uv run python - << 'EOF'
import sys
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch, PropertyMock
from src.main import app
from src.modules.worker.autonomous_worker import autonomous_worker
from src.modules.telegram.router import telegram_service

with TestClient(app) as client:
    # 1. Test Manual Radar Scan Trigger
    print("\n[1/5] Testing Radar Scan Trigger (POST /api/v1/advisory/trigger_radar_scan) ...")
    resp_scan = client.post("/api/v1/advisory/trigger_radar_scan")
    assert resp_scan.status_code == 200, f"Trigger radar scan failed: {resp_scan.text}"
    scan_data = resp_scan.json()
    assert scan_data.get("status") == "success"
    assert "alerts_count" in scan_data
    print(f"  ✓ Radar Scan OK: alerts_count={scan_data['alerts_count']}, message='{scan_data.get('message')}'")

    # 2. Test Live Alerts Retrieval & Schema Verification
    print("\n[2/5] Testing Live Alerts Retrieval (GET /api/v1/advisory/live_alerts) ...")
    resp_alerts = client.get("/api/v1/advisory/live_alerts")
    assert resp_alerts.status_code == 200, f"Get live alerts failed: {resp_alerts.text}"
    alerts_data = resp_alerts.json()
    assert alerts_data.get("status") == "success"
    assert "alerts" in alerts_data
    assert "unread_count" in alerts_data

    # Ensure buffer has at least 1 mock alert if market conditions were quiet
    if not alerts_data["alerts"]:
        test_alert = {
            "id": "alert_mock_pepe_99",
            "asset_class": "MEME",
            "symbol": "PEPE",
            "action": "BUY",
            "current_price": 0.0000105,
            "entry_zone": "$0.0000098 - $0.0000108",
            "take_profit_1": 0.0000157,
            "take_profit_2": 0.0000210,
            "take_profit_3": 0.0000315,
            "stop_loss": 0.0000084,
            "risk_reward_ratio": 2.5,
            "suggested_allocation_pct": 2.0,
            "invalidation_condition": "Rút thanh khoản pool",
            "trigger_headline": "Hype Score 92/100 từ Telegram Alpha",
            "timestamp": "2026-11-25T07:00:00Z",
            "plan_payload": {
                "symbol": "PEPE",
                "asset_class": "MEME_COIN",
                "execution_strategy": "FAST_SNIPING",
                "current_price": 0.0000105,
                "take_profit_1": 0.0000157,
                "stop_loss": 0.0000084,
                "risk_reward_ratio": 2.5
            }
        }
        autonomous_worker.recent_broadcasted_alerts.insert(0, test_alert)
        resp_alerts = client.get("/api/v1/advisory/live_alerts")
        alerts_data = resp_alerts.json()

    alerts_list = alerts_data["alerts"]
    assert len(alerts_list) > 0, "Expected at least 1 alert in buffer"
    first_alert = alerts_list[0]
    required_fields = ["id", "asset_class", "symbol", "action", "current_price", "take_profit_1", "stop_loss", "risk_reward_ratio", "trigger_headline", "plan_payload"]
    for field in required_fields:
        assert field in first_alert, f"Missing required alert field: {field}"
    print(f"  ✓ Live Alerts OK: Count={len(alerts_list)}, Sample Alert={first_alert['symbol']} ({first_alert['asset_class']}) - Action={first_alert['action']}")

    # 3. Test Telegram Alert Broadcasting (Mock send)
    print("\n[3/5] Testing Telegram Broadcast Service ...")
    test_tg_msg = (
        "🚨 <b>[CẢNH BÁO TÍN HIỆU MEME ĐẦU TƯ: PEPE]</b> 🚀\n\n"
        "• Tên token: <b>Pepe</b> (ETH)\n"
        "• Chiến lược: ⚡ <b>FAST SNIPING (MOONSHOT)</b>\n"
        "• Giá Realtime: <b>$0.00001050</b>\n"
        "• Điểm Vào (Entry): <code>$0.0000098 - $0.0000108</code>\n"
        "• Chốt Lời TP1: <code>$0.00001575</code> (+50% THU VỐN GỐC)\n"
        "• Chốt Lời TP2: <code>$0.00002100</code> (x2)\n"
        "• Moonbag TP3: <code>$0.00003150</code>\n"
        "• Cắt Lỗ (SL Cứng): <code>$0.00000840</code> (-20%)\n"
        "• Phân bổ vốn: <b>2.0%</b>\n"
    )
    # Check method existence
    assert hasattr(telegram_service, "broadcast_alert"), "telegram_service missing broadcast_alert method"
    # Execute broadcast with mocked client to verify no crash and parameter passing
    with patch.object(type(telegram_service.client), "is_configured", new_callable=PropertyMock, return_value=True), \
         patch.object(telegram_service.client, "send_message", new_callable=AsyncMock) as mock_send:
        mock_send.return_value = True
        import asyncio
        loop = asyncio.new_event_loop()
        res = loop.run_until_complete(telegram_service.broadcast_alert(test_tg_msg))
        assert res is True, "Broadcast alert returned False"
        mock_send.assert_awaited_once()
        print("  ✓ Telegram Broadcast Service OK: Successfully executed and sent HTML formatted message.")

    # 4. Test Dismiss Alert
    print("\n[4/5] Testing Dismiss Alert (POST /api/v1/advisory/dismiss_alert) ...")
    alert_to_dismiss = alerts_list[0]["id"]
    init_count = len(autonomous_worker.recent_broadcasted_alerts)
    resp_dismiss = client.post("/api/v1/advisory/dismiss_alert", json={"alert_id": alert_to_dismiss})
    assert resp_dismiss.status_code == 200, f"Dismiss alert failed: {resp_dismiss.text}"
    dismiss_json = resp_dismiss.json()
    assert dismiss_json.get("status") == "success"
    assert dismiss_json.get("remaining_count") == init_count - 1
    # Verify it is no longer in live alerts
    remaining_ids = [a["id"] for a in autonomous_worker.recent_broadcasted_alerts]
    assert alert_to_dismiss not in remaining_ids
    print(f"  ✓ Dismiss Alert OK: Alert '{alert_to_dismiss}' removed cleanly. Remaining: {dismiss_json['remaining_count']}")

    # 5. Test Web Dashboard UI Elements & Scripts
    print("\n[5/5] Testing Web Dashboard Notification Bell, Dropdown & Toast Delivery ...")
    resp_dash = client.get("/dashboard")
    assert resp_dash.status_code == 200, f"Get /dashboard failed: {resp_dash.status_code}"
    html = resp_dash.text

    expected_dom_elements = [
        'id="btnAlertBell"',
        'id="alertBadgeCount"',
        'id="alertDropdownPanel"',
        'id="alertDropdownList"',
        'id="liveAlertToastContainer"',
    ]
    for el in expected_dom_elements:
        assert el in html, f"Missing expected DOM element in Dashboard: {el}"

    expected_js_functions = [
        "pollLiveAlerts",
        "toggleAlertDropdown",
        "triggerManualRadarScan",
        "renderAlertDropdown",
        "showLiveAlertToast",
        "dismissAlert",
        "viewAlertPlan",
    ]
    for fn in expected_js_functions:
        assert fn in html, f"Missing JavaScript function in Dashboard: {fn}"

    print("  ✓ Web Dashboard UI OK: All Notification Bell, Dropdown, Toast container, and JS functions verified.")

print("\n======================================================================")
print("🎉 ALL 5 AUTONOMOUS SIGNAL SCANNER & WARNING TESTS PASSED 100%!")
print("======================================================================")
EOF
