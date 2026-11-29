# Handoff: remaining work (2026-11-29)

Context for the next agent working in this repo. Read `AGENTS.md` first: large features need a written plan approved by the user before implementation, every feature needs a passing test script in `scripts/`, and commits have no `Co-authored-by` trailer.

The user communicates in Vietnamese.

---

## 1. Current state

- Branch `dev_t11`. Last commit `850ad4e`. **Everything after that is uncommitted**: items 7, 8, 9, 11, phase B, the rewritten doc 07, and the legacy-test conversion. The user has not asked for a commit yet; ask before committing.
- Capital: **$1,500** (Meme $200 / Stablecoin $1,000 / Margin $300).
- Venues: spot + margin account → **Bybit**, meme account → **OKX** (`ACCOUNT_EXCHANGE_*`, migration v4).
- Design reference: `docs/07_trading_and_risk_architecture.md`, which describes the system as it runs now. Other relevant docs:
  - `docs/14_macro_actual_data_api_keys.md`: BLS / BEA / Fed actual values
  - `docs/15_market_data_api_keys.md`: SoSoValue ETF, RSS news, Etherscan on-chain
  - `docs/16_live_trading_setup.md`: Bybit / OKX live, CANARY

### Key modules
- `src/modules/risk/entry_gate.py`: single pre-entry gate (kill switch, circuit breaker, storm / volatility, daily / weekly / drawdown limits).
- `src/modules/risk/risk_state.py`: persisted locks, including per-symbol reconciliation pause.
- `src/modules/execution/paper_simulator.py`: `size_new_entry`, which holds all sizing and caps and counts resting orders, plus `fill_entry`.
- `src/modules/execution/backend.py`: `RoutingExecutionBackend` routes each plan to paper or live. `PaperExecutionBackend` handles resting 50/50 post-only entries.
- `src/modules/execution/live_backend.py`, `reconciliation.py`, `src/integrations/exchanges/{base,bybit,okx}.py`: live execution, long-only spot.
- `src/modules/strategies/macro_news.py`, `macro_actuals.py`: the MACRO_NEWS strategy and official actual-value polling.
- `src/integrations/market_data/feeds.py`: real ETF / news / on-chain feeds. `real_feed_filter()` hides legacy synthetic rows.

### Testing rules
- **Never run tests that write to the real DB.** Use `scripts/risk_test_harness.py`:
  - `sandbox_session()` opens an outer transaction that is rolled back; app commits become savepoints.
  - `isolate_writes(session, app=None)` routes stray `AsyncSessionLocal()` sessions and the FastAPI `get_db` dependency to the sandbox session.
- Never run `scripts/test_live_exchange_smoke.sh --run` against mainnet. The script refuses mainnet accounts anyway.
- The full regression list is in section 3.

---

## 2. Remaining tasks

### A. Finish item 10: legacy tests must not touch the real DB (in progress, ~90% done)
A previous agent converted most legacy scripts to `sandbox_session` / `isolate_writes` and was stopped before finishing.
- Still uses the real DB: **`scripts/test_meme_radar_plan_submission.sh`**. Convert it the same way.
- After the stop, these converted scripts passed: test_anti_rug_sensor, test_bucket_capital_cap_guard, test_capital_buckets_and_pnl, test_capital_opportunity_ranking, test_dashboard_bucket_trading_toggle, test_dedup_and_in_place_alerts, test_dynamic_tp_and_trailing, test_hot_reload_trade_settings. The rest of the run status is in section 4.
- Done when every `scripts/test_*.sh` passes **and** the real DB is unchanged by the run. Compare row counts and `max(updated_at)` of tracked_trading_plans, paper_positions, paper_orders, portfolios, exchange_orders and trade_settings before and after. The running app may write too, so check that no RISKTEST_ / TEST_ rows appear and that DEFAULT_PAPER does not change.
- If a legacy assertion contradicts the current design (listed in doc 07), update the assertion, not `src/`.

### B. Phase C: live shorts with **ISOLATED** risk only (needs a plan approved by the user)
User decisions so far:
- Shorts must be **isolated**: a losing short must never touch the rest of the account. **No cross margin** ("không chơi cross").
- Shorts stay behind a new setting `LIVE_SHORTS_ENABLED`, default **off**.
- Still unanswered: allow all shorts live, or only MACRO_NEWS shorts first.

Open research. A previous agent was stopped before answering, so verify against the official docs:
1. Does a Bybit UTA support **isolated spot margin**? Earlier research suggests UTA spot margin is cross-only (Cross / Portfolio margin), with isolated spot margin limited to the old Classic account.
2. If not, the candidate mechanisms are:
   - **USDT linear perpetual, ISOLATED margin, leverage 1x** (`/v5/position/switch-isolated` or `/v5/account/set-margin-mode`, `/v5/position/set-leverage`; linear PostOnly order with attached TP/SL). Funding replaces borrow interest, and the max loss is the position margin.
   - A **dedicated Bybit sub-account** holding only the short capital (`/v5/user/create-sub-member`, `/v5/asset/transfer/universal-transfer`). Loss is bounded by the sub-account balance.
   - **OKX isolated spot margin** (`tdMode="isolated"`), but OKX is currently the meme account.
3. Present the options with trade-offs and get the user's choice before coding.

Already in place, to reuse:
- Paper MARGIN bucket with borrow-interest model (`MARGIN_BORROW_RATE_HOURLY_PCT`).
- Carry exit: 72h max hold, or interest ≥ 50% of profit after 24h, in `PlanTrackingService._margin_carry_exit_reason`.
- Interest-aware breakeven.
- `LiveExecutionBackend.entries_allowed` currently returns `LIVE_SPOT_LONG_ONLY` for shorts.

Scope agreed earlier, to adapt to the chosen mechanism:
- short entry and exit;
- stop / take-profit on the buy-back side;
- read the real interest or funding rate and feed it into the carry exit;
- reconciliation of liabilities / short positions against the ledger;
- kill switch closes shorts first and repays debt (repay even for protected assets);
- CANARY cap of $15 per order;
- mocked tests, plus a testnet smoke test where the venue supports it.

### C. Live smoke on testnet / demo (blocked: needs keys from the user)
Phase B was tested only with fake clients. Once the user saves Bybit testnet / OKX demo keys (Dashboard → Admin → Exchange accounts), run `bash scripts/test_live_exchange_smoke.sh --run`. Then verify the behaviours the docs leave open (partial fills, stop amend after fill) and listed in doc 16, section 6, and adjust `bybit.py` / `okx.py` if the venues behave differently.

### D. Open question for the user
All plans, paper positions and paper orders were deleted from the DB right after **05:41:33 UTC on 2026-11-29**. No code or test in this repo bulk-deletes those tables. The user has not yet confirmed whether they did it.

### E. User actions to remind them about
- Restart the app so migrations v3 / v4, the TEXT column change and the new worker loops take effect.
- Register keys: SoSoValue (manual approval), Etherscan, BLS, BEA.
- Fill in `KILL_SWITCH_PROTECTED_ASSETS` before enabling live.

---

## 3. Regression suite (all sandboxed / offline)

```
test_live_execution_backend test_bybit_client test_okx_client test_market_data_feeds
test_paper_accounting_and_touch_fills test_macro_actual_data test_macro_news_strategy test_real_macro_calendar
test_execution_backend_maker_orders test_breakeven_slots_queue_and_margin_carry test_meme_waiting_ttl_and_slots
test_risk_hardening test_risk_sizing_and_regime test_binance_execution_and_kill_switch
test_risk_budget_and_daily_llm_allocation test_fee_adjusted_tp_guard test_trade_settings test_circuit_breaker
test_macro_shock_sensor test_telegram_bot
```
Run each with `bash scripts/<name>.sh`. All of them passed at handoff time, before the legacy-test conversion; re-run after any change.

## 4. Status of the converted legacy scripts at handoff

Run after the previous agent was stopped. All of these use `sandbox_session`, so none of them write to the real DB.

**PASS (20):** test_anti_rug_sensor, test_bucket_capital_cap_guard, test_capital_buckets_and_pnl, test_capital_opportunity_ranking, test_dashboard_bucket_trading_toggle, test_dedup_and_in_place_alerts, test_dynamic_tp_and_trailing, test_hot_reload_trade_settings, test_manual_close_and_bucket_db_persistence, test_meme_auto_entry_and_non_watchlist, test_negative_pnl_and_reconciliation, test_paper_trading_simulator, test_portfolio_roi_and_invested_ui, test_trend_reversal_protection, test_waiting_and_risk_capital_reservation, test_fee_adjusted_tp_guard, test_macro_shock_sensor, test_risk_hardening, test_breakeven_slots_queue_and_margin_carry, test_execution_backend_maker_orders.

**FAIL (2), still to fix in task A:**
- `test_improved_trading_plans.sh`: `RuntimeError: ... attached to a different loop` / `Event loop is closed` in `test_api()` (script line ~147). The DB engine or session is created in one `asyncio.run()` and reused in another. Run the whole script in one event loop, or dispose the engine between loops.
- `test_investment_planner.sh`: `AssertionError` at script line ~111. Check the expectation against the current plan geometry in doc 07 section 5, or whether it depends on live LLM / market data.

**Not converted:** `test_meme_radar_plan_submission.sh` still opens real DB sessions. Do not run it until it is converted.
