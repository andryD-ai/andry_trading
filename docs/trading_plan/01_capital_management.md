# 01. Cách Chia Vốn & Hạch Toán Margin x10

## 1. Phân bổ tổng vốn (`$200` Test)

| Tham số (`trade_settings`) | Giá trị | Ý nghĩa |
|---|---|---|
| `TRADING_CAPITAL_USD` | `200.00` | Tổng vốn danh nghĩa của portfolio |
| `CAPITAL_MARGIN_USD` | `200.00` | Toàn bộ `$200` cấp cho bucket `MARGIN` (`STABLECOIN=0`, `MEMECOIN=0`) |
| `RESERVE_CAPITAL_PCT` | `25.00` | Khóa cứng `25%` (`$50`) làm dự phòng → **vốn được phép đánh = `75%` (`$150`)** |
| `MARGIN_LEVERAGE` | `10` | Đòn bẩy cô lập `10x` (chỉ áp dụng cho `MARGIN`; `STABLECOIN` và `MEMECOIN` luôn `1x`) |
| `MAX_WEIGHT_PER_ASSET_PCT` | `15.00` | Ký quỹ tối đa cho 1 mã = `15%` NAV (**`$30` ký quỹ**, tức `$300` notional tối đa) |

---

## 2. Công thức tính size lệnh theo rủi ro SL (Risk-Based Sizing)

Bot **không** chia đều `$30` cho mọi lệnh, mà tính `Notional` sao cho nếu dính Stop Loss (đã cộng phí giao dịch + trượt giá) thì mức lỗ đúng bằng `RISK_PER_TRADE_PCT_NORMAL` (`1.5%` NAV = **`~$3.00`/lệnh**):

$$\text{Notional} = \frac{\text{Equity} \times \text{Risk\%}}{\text{SL\_dist\%} + \text{RoundTripCost\%}}$$

$$\text{Margin bị khóa} = \frac{\text{Notional}}{\text{MARGIN\_LEVERAGE}}$$

- Bị kẹp thêm bởi trần rủi ro tuyệt đối 1 lệnh: `MAX_SINGLE_TRADE_SL_RISK_PCT = 2.00%` (`$4.00`) và trần tài sản `15%` NAV (`$30` ký quỹ).
- Sàn tối thiểu của sàn là `$10` notional → ở `10x`, chỉ cần tối thiểu `$1.00` ký quỹ (`min_notional / 10`).

### Ví dụ thực tế (`Equity = $200`, `Risk = $3.00`, `10x`):
- **Coin ít biến động (`SL = 1.5%`):** `Notional ≈ $176` → **ký quỹ khóa `~$17.60`**.
- **Altcoin chuẩn (`SL = 2.5%`):** `Notional ≈ $111` → **ký quỹ khóa `~$11.10`**.
- **Altcoin biến động mạnh (`SL = 4.0%`):** `Notional ≈ $71` → **ký quỹ khóa `~$7.10`**.

→ SL càng xa thì bot tự giảm ký quỹ xuống; dù vào cỡ nào thì dính SL cũng chỉ lỗ quanh **`$3.00`**, còn chạm TP1 (`R:R = 1:2.0`) sẽ lãi **`+$6.00`**.

---

## 3. Hạch toán `Margin` vs `Notional` & Vốn khả dụng

- **Khi khớp lệnh (`fill_entry`):**
  - `cash_balance_usd` chỉ bị trừ **`margin + entry_fee`**.
  - `allocated_margin_usd` lưu đúng số **`margin`** bị khóa.
  - `quantity = (margin × 10) / exec_price` → giá trị vị thế thực tế là **`10x`**.
  - Phí giao dịch (`fee_usd`), lãi vay theo giờ (`accrued_margin_interest_usd`), và PnL đều tính trên **`notional` (`margin × 10`)**.
- **Vốn đang đầu tư (`used_margin_usd`) & Vốn khả dụng (`available_cash_usd`):**
  $$\text{Vốn đang đầu tư} = \text{OPEN positions} + \text{RESTING ExchangeOrders} + \text{WAITING\_ENTRY chưa đặt lệnh}$$
  $$\text{Vốn khả dụng} = \max\Big(0,\; \text{BucketCap} + \text{RealizedPnL} - \text{Vốn đang đầu tư} - \text{Reserve (25\%)}\Big)$$
  - Trong đó `WAITING_ENTRY` không có `ExchangeOrder` vẫn được ước lượng theo đúng `estimate_plan_ticket_usd(...) / leverage` để UI và kiểm tra trần vốn luôn khớp số thực tế.
