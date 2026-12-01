# 03. Quản Trị Rủi Ro & Cầu Dao Bảo Vệ

## 1. Các lớp bảo vệ chủ động

| Lớp bảo vệ | Tham số | Ngưỡng hiện tại | Tác dụng |
|---|---|---|---|
| **Khóa cùng chiều** | `MAX_SAME_DIRECTION_POSITIONS` | **`1`** | Tối đa 1 lệnh chịu rủi ro cùng chiều (`LONG` hoặc `SHORT`); tránh bị quét chùm khi BTC giật 1 cây nến |
| **Tổng slot rủi ro** | `MAX_OPEN_POSITIONS_NORMAL` | **`3`** | Tổng `ACTIVE (chưa hòa vốn) + WAITING_ENTRY` tối đa `3` lệnh |
| **Hàng chờ tối đa** | `MAX_PENDING_PLANS` | **`3`** | Không rải quá `3` lệnh chờ cùng lúc |
| **Tổng rủi ro SL mở** | `MAX_PORTFOLIO_SL_RISK_PCT` | **`5.00%`** (`$10`) | Tổng tiền có thể mất nếu toàn bộ lệnh mở + waiting dính SL cùng lúc không vượt quá `$10` |
| **Cầu dao lỗ ngày** | `MAX_DAILY_LOSS_PCT` | **`5.00%`** (`$10`) | Ngưng mở lệnh mới trong ngày nếu tổng lỗ ngày chạm `5%` NAV |
| **Cầu dao số SL ngày** | `CIRCUIT_BREAKER_MAX_DAILY_SL_COUNT` | **`3`** | Dừng mở lệnh mới (cooldown `CIRCUIT_BREAKER_COOLDOWN_HOURS = 4h`) nếu dính `3` SL trong 24h |
| **Giảm size khi thua** | `CONSECUTIVE_LOSS_THROTTLE_COUNT` | **`2`** | Thua `2` lệnh liên tiếp → tự động giảm một nửa `risk_pct` đến khi có 1 lệnh thắng |

---

## 2. Thanh lý cô lập (`ISOLATED_MARGIN`)
- **Paper Simulator:** Trong `update_positions_market_price`, nếu lỗ thả nổi của riêng vị thế chạm **`-95%`** của `allocated_margin_usd`, vị thế tự động đóng với `reason = LIQUIDATED_ISOLATED`, `status = CLOSED_SL`, `returned_cash = 0`. Lỗ thực tế được khóa chặt trong `allocated_margin_usd + entry_fees`, **không âm lẹm sang tiền mặt dự phòng hay vị thế khác**.
- **Bybit Linear (Live):** `BybitSpotClient.ensure_isolated_1x_short(symbol, leverage=MARGIN_LEVERAGE)` luôn ép `setMarginMode = "ISOLATED_MARGIN"` và `buyLeverage = sellLeverage = str(leverage)` trước khi đặt lệnh, tuyệt đối không dùng Cross Margin.
