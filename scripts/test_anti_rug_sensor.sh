#!/usr/bin/env bash
# ==============================================================================
# Automated Test Script: Anti-Rug & Honeypot On-Chain Security Sensor
# Exercises:
#   1. Safe token contract audit (Mint revoked, Freeze disabled, LP burned 100%)
#   2. Honeypot detection (Freeze authority enabled)
#   3. Rug-pull risk detection (Unburned LP < 50%)
#   4. High tax trap detection (Sell tax >= 25%)
#   5. Database caching of audit results (subsequent query within 1 hour)
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_ROOT"

PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
if [ ! -f "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

echo "================================================================="
echo "  TEST SUITE: ANTI-RUG & HONEYPOT ON-CHAIN SECURITY SENSOR"
echo "================================================================="

$PYTHON_BIN - << 'EOF'
import asyncio
from unittest.mock import patch
from decimal import Decimal
from src.database.session import AsyncSessionLocal
from src.modules.security.anti_rug import AntiRugSecurityService
from src.database.models import TokenSecurityAudit
from sqlalchemy import select, delete

async def test_anti_rug():
    async with AsyncSessionLocal() as session:
        service = AntiRugSecurityService(session)

        # Clean up any leftover test audits
        await session.execute(delete(TokenSecurityAudit).where(TokenSecurityAudit.symbol.like("TEST_%")))
        await session.commit()

        # 1. Test SAFE Token
        mock_safe = {
            "is_mint_revoked": True,
            "is_freeze_disabled": True,
            "lp_burned_pct": 100.0,
            "buy_tax_pct": 0.0,
            "sell_tax_pct": 0.0,
            "top10_holder_pct": 12.0,
        }
        with patch.object(service, "_fetch_onchain_security_report", return_value=mock_safe):
            res_safe = await service.audit_token(
                symbol="TEST_SAFE",
                contract_address="SafeContractAddr111111111111111111111111",
                network="solana",
                force_refresh=True,
            )
            assert res_safe["is_safe"] is True, f"Expected safe, got {res_safe}"
            assert res_safe["safety_score"] >= 80
            assert res_safe["status"] == "SAFE"
            assert res_safe["is_honeypot"] is False
            print(f"✅ [1/5] Safe Token contract audit (Score: {res_safe['safety_score']}/100, Status: SAFE): PASS")

        # 2. Test HONEYPOT Token (Freeze authority enabled)
        mock_freeze = {
            "is_mint_revoked": True,
            "is_freeze_disabled": False,  # FREEZE ENABLED
            "lp_burned_pct": 100.0,
            "buy_tax_pct": 0.0,
            "sell_tax_pct": 0.0,
            "top10_holder_pct": 10.0,
        }
        with patch.object(service, "_fetch_onchain_security_report", return_value=mock_freeze):
            res_freeze = await service.audit_token(
                symbol="TEST_HONEY",
                contract_address="FreezeHoneypotAddr2222222222222222222222",
                network="solana",
                force_refresh=True,
            )
            assert res_freeze["is_safe"] is False
            assert res_freeze["is_honeypot"] is True
            assert res_freeze["status"] == "HONEYPOT"
            assert any("FREEZE" in f for f in res_freeze["risk_flags"])
            print(f"✅ [2/5] Honeypot detection (Freeze Authority Active, Flagged HONEYPOT): PASS")

        # 3. Test RUG-PULL UNLOCKED LP Token (LP only 15% burned)
        mock_rug = {
            "is_mint_revoked": True,
            "is_freeze_disabled": True,
            "lp_burned_pct": 15.0,  # CRITICAL UNLOCKED LP
            "buy_tax_pct": 0.0,
            "sell_tax_pct": 0.0,
            "top10_holder_pct": 15.0,
        }
        with patch.object(service, "_fetch_onchain_security_report", return_value=mock_rug):
            res_rug = await service.audit_token(
                symbol="TEST_RUG",
                contract_address="RugPullContractAddr333333333333333333333",
                network="solana",
                force_refresh=True,
            )
            assert res_rug["is_safe"] is False
            assert res_rug["safety_score"] < 80
            assert any("LP" in f for f in res_rug["risk_flags"])
            print(f"✅ [3/5] Rug-pull risk detection (Unlocked LP 15%, Score: {res_rug['safety_score']}): PASS")

        # 4. Test HIGH SELL TAX TRAP (Sell Tax 35%)
        mock_tax = {
            "is_mint_revoked": True,
            "is_freeze_disabled": True,
            "lp_burned_pct": 99.0,
            "buy_tax_pct": 2.0,
            "sell_tax_pct": 35.0,  # EXTREME SELL TAX
            "top10_holder_pct": 15.0,
        }
        with patch.object(service, "_fetch_onchain_security_report", return_value=mock_tax):
            res_tax = await service.audit_token(
                symbol="TEST_TAX",
                contract_address="HighTaxContractAddr444444444444444444444",
                network="solana",
                force_refresh=True,
            )
            assert res_tax["is_safe"] is False
            assert res_tax["is_honeypot"] is True
            assert any("TAX" in f for f in res_tax["risk_flags"])
            print(f"✅ [4/5] High tax trap detection (Sell Tax 35%, Flagged HONEYPOT): PASS")

        # 5. Test 1-Hour Database Cache Retrieval
        # Re-query TEST_SAFE without mocking _fetch_onchain_security_report
        res_cached = await service.audit_token(
            symbol="TEST_SAFE",
            contract_address="SafeContractAddr111111111111111111111111",
            network="solana",
            force_refresh=False,
        )
        assert res_cached["contract_address"] == "SafeContractAddr111111111111111111111111"
        assert res_cached["safety_score"] >= 80
        assert res_cached["is_safe"] is True
        print(f"✅ [5/5] Database 1-hour fast cache hit: PASS")

        # Clean up test rows
        await session.execute(delete(TokenSecurityAudit).where(TokenSecurityAudit.symbol.like("TEST_%")))
        await session.commit()

asyncio.run(test_anti_rug())
EOF

echo "================================================================="
echo "  ALL 5 ANTI-RUG & HONEYPOT SENSOR TESTS PASSED 100%!"
echo "================================================================="
