# Kế Hoạch Giao Dịch — Margin x10 Isolated (`$200` Test)

Thư mục này tách riêng toàn bộ tài liệu vận hành chiến lược **Margin x10 Isolated** để dễ tra cứu nhanh theo từng phần:

1. **[01_capital_management.md](file:///Users/alex/Documents/trading_warning/docs/trading_plan/01_capital_management.md)** — Cách chia vốn, dự phòng `25%`, công thức tính size theo rủi ro SL, hạch toán tách `margin` vs `notional = margin × 10`, và cách tính vốn đang đầu tư (`OPEN + RESTING + WAITING_ENTRY`).
2. **[02_trading_strategy.md](file:///Users/alex/Documents/trading_warning/docs/trading_plan/02_trading_strategy.md)** — Cách đánh chi tiết: tạo plan theo ATR, kẹp biên độ SL `[1.5%, 4.5%]`, mục tiêu `R:R = 1:2.0`, quy tắc duyệt `WAITING_ENTRY`, và cơ chế **Free-Roll Scaling** (kéo SL hòa vốn ở `+1R` mới mở khóa lệnh tiếp theo).
3. **[03_risk_and_circuit_breakers.md](file:///Users/alex/Documents/trading_warning/docs/trading_plan/03_risk_and_circuit_breakers.md)** — Quản trị rủi ro & cầu dao: giới hạn cùng chiều (`1`), giới hạn tổng slot (`3`), cầu dao lỗ ngày (`5%` NAV / `3` SL), giảm nửa size khi thua liên tiếp, và thanh lý cô lập.
4. **[04_news_and_volatility_mode.md](file:///Users/alex/Documents/trading_warning/docs/trading_plan/04_news_and_volatility_mode.md)** — Quy tắc khi có tin vĩ mô & biến động mạnh: cửa sổ khóa bão `±2h`, chế độ `NEWS_DAY` / `HIGH_VOLATILITY`, chiến lược đánh breakout sau tin (`STRONG`/`WEAK`) và time stop `60` phút.

---

## Bản đồ mã nguồn & Script kiểm thử

| Thành phần | File | Vai trò chính |
|---|---|---|
| Cấu hình & Cache | [service.py](file:///Users/alex/Documents/trading_warning/src/modules/settings/service.py) | `MARGIN_LEVERAGE`, `MARGIN_SL_MIN/MAX_PCT`, `MARGIN_BREAKEVEN_R_TRIGGER`, các ngưỡng rủi ro |
| Sinh plan & kẹp SL | [scenario_synthesizer.py](file:///Users/alex/Documents/trading_warning/src/modules/ai/scenario_synthesizer.py) | Tính entry/SL/TP theo ATR và kẹp biên độ SL/TP cho kèo đòn bẩy |
| Duyệt plan & theo dõi giá | [service.py](file:///Users/alex/Documents/trading_warning/src/modules/plan_tracking/service.py) | Đếm `WAITING_ENTRY` ngang `OPEN`, kéo SL hòa vốn `+1R`, tính `order_volume_usd` cho UI |
| Mô phỏng & Sizing | [paper_simulator.py](file:///Users/alex/Documents/trading_warning/src/modules/execution/paper_simulator.py) | `size_new_entry`, tách `margin` vs `notional`, thanh lý cô lập, `is_risk_free_position` |
| Bybit Linear & Live | [bybit.py](file:///Users/alex/Documents/trading_warning/src/integrations/exchanges/bybit.py), [live_backend.py](file:///Users/alex/Documents/trading_warning/src/modules/execution/live_backend.py) | Ép `ISOLATED_MARGIN` và set `buyLeverage`/`sellLeverage` động theo `MARGIN_LEVERAGE` |
| Dashboard UI | [router.py](file:///Users/alex/Documents/trading_warning/src/web/router.py) | Tải & làm mới API luân phiên (`fastTick` / `slowTick`) |

### Bộ test tự động (chạy trên `sandbox_session`, không đụng DB thật)
- `./scripts/test_margin_leverage_10x.sh`
- `./scripts/test_waiting_counts_as_committed.sh`
- `./scripts/test_invested_includes_resting_orders.sh`
