# DOCUMENT 7: TRADING & RISK ARCHITECTURE SPECIFICATION
## System: AI Trading Intelligence & Automated Trading Platform

---

## 1. NGUYÊN TẮC QUẢN TRỊ RỦI RO TỐI THƯỢNG (RISK-FIRST MANIFESTO)

1. **Deterministic Gatekeeper:** Risk Engine là một cỗ máy trạng thái tất định độc lập, được viết bằng mã nguồn thuần túy (Pure deterministic logic). Không có bất kỳ mô hình AI, LLM hay chiến lược nào có quyền can thiệp hay vượt mặt (bypass) Risk Engine.
2. **Bắt buộc có Stop Loss (Mandatory Stop Loss):** 100% các lệnh mở vị thế phải được gắn kèm lệnh Cắt lỗ. Nếu sàn không chấp nhận Stop Loss, lệnh mua mở vị thế phải bị hủy ngay lập tức.
3. **Mặc định Chỉ Giao dịch Spot (Không Đòn Bẩy):** Loại bỏ hoàn toàn rủi ro cháy tài khoản do thanh lý cưỡng bức. Chế độ Margin/Futures mặc định bị khóa hoàn toàn ở cấp mã nguồn (Hardcoded disabled).
4. **Cơ chế Dừng Khẩn Cấp (Kill Switch):** Cho phép cắt toàn bộ rủi ro trong vòng dưới 2 giây qua nút bấm Web, lệnh Telegram hoặc kích hoạt tự động.
5. **Đối soát Nghiêm ngặt (Strict Reconciliation):** Không bao giờ tin tưởng tuyệt đối vào kết nối mạng; liên tục đối chiếu trạng thái nội bộ với thực tế tại sàn.

---

## 2. VÒNG ĐỜI TRẠNG THÁI LỆNH & VỊ THẾ (STATE MACHINES)

### 2.1. Finite State Machine của Lệnh (Order Lifecycle FSM)

```mermaid
stateDiagram-v2
    [*] --> PENDING : Signal Generated
    PENDING --> VALIDATING : Sent to Risk Engine
    VALIDATING --> RISK_REJECTED : Violates Risk Limits
    VALIDATING --> RISK_APPROVED : All Checks Passed
    
    RISK_APPROVED --> SUBMITTING : Generate clientOrderId
    SUBMITTING --> SUBMITTED : Exchange Acknowledged
    SUBMITTING --> FAILED : Network / API Error
    
    SUBMITTED --> PARTIALLY_FILLED : Partial Fill
    PARTIALLY_FILLED --> FILLED : Full Fill
    SUBMITTED --> FILLED : Instant Fill
    
    SUBMITTED --> CANCELED : User / Kill Switch / Timeout
    SUBMITTED --> REJECTED : Exchange Rejected
    
    FILLED --> [*]
    CANCELED --> [*]
    RISK_REJECTED --> [*]
    FAILED --> [*]
    REJECTED --> [*]
```

### 2.2. Vòng đời Quản lý Vị thế (Position Lifecycle)

```
[NEW SIGNAL] 
     │
     ▼
[OPENING] ──(1. Sàn chấp nhận Stop Loss ➔ 2. Khớp lệnh Entry)──► [OPEN ACTIVE]
     │                                                                 │
     ▼ (Nếu Stop Loss lỗi hoặc hủy)                                     ▼
[EMERGENCY_ABORT] ◄──(Phát hiện Stop Loss bị hủy)──────────── [TRAILING / TP]
(Đóng vị thế ngay lập tức bằng Market Order)                           │
                                                                       ▼
                                                                  [CLOSED]
```

---

## 3. THIẾT KẾ CÁC CHỐT KIỂM SOÁT RỦI RO (PRE-TRADE RISK CHECKS)

Trước khi bất kỳ lệnh nào được gửi ra cổng kết nối sàn, Risk Engine bắt buộc phải duyệt qua danh sách kiểm tra (Checklist) gồm 7 bước:

```python
class PreTradeRiskEngine:
    def validate_order(self, portfolio: Portfolio, candidate_order: OrderRequest) -> RiskResult:
        # 1. Kiểm tra trạng thái Kill Switch
        if portfolio.is_kill_switch_active:
            return RiskResult(passed=False, reason="KILL_SWITCH_ACTIVE")

        # 2. Kiểm tra giới hạn thua lỗ trong ngày (Max Daily Loss)
        if portfolio.daily_realized_loss_pct >= portfolio.max_daily_loss_pct:
            return RiskResult(passed=False, reason="MAX_DAILY_LOSS_EXCEEDED")

        # 3. Kiểm tra Drawdown tối đa từ đỉnh (Max Drawdown)
        if portfolio.current_drawdown_pct >= portfolio.max_drawdown_pct:
            return RiskResult(passed=False, reason="MAX_DRAWDOWN_EXCEEDED")

        # 4. Kiểm tra tỷ trọng phân bổ vốn cho 1 tài sản (Max Asset Weight)
        current_asset_value = portfolio.get_asset_valuation(candidate_order.symbol)
        max_allowed_value = portfolio.total_equity * portfolio.max_weight_per_asset_pct
        if (current_asset_value + candidate_order.notional_value) > max_allowed_value:
            return RiskResult(passed=False, reason="MAX_ASSET_ALLOCATION_EXCEEDED")

        # 5. Kiểm tra số lượng vị thế mở tối đa đồng thời (Max Concurrent Positions)
        if portfolio.active_positions_count >= portfolio.max_concurrent_positions:
            return RiskResult(passed=False, reason="MAX_POSITIONS_LIMIT_REACHED")

        # 6. Kiểm tra chênh lệch giá mua/bán (Spread Check)
        current_spread = self.market_service.get_current_spread(candidate_order.symbol)
        if current_spread > portfolio.max_allowed_spread_pct:
            return RiskResult(passed=False, reason=f"SPREAD_TOO_HIGH: {current_spread:.4f}")

        # 7. Kiểm tra tính hợp lệ của Stop Loss
        if not candidate_order.stop_loss_price or candidate_order.stop_loss_price <= 0:
            return RiskResult(passed=False, reason="MANDATORY_STOP_LOSS_MISSING")

        return RiskResult(passed=True, reason="APPROVED")
```

---

## 4. QUY TẮC ĐỊNH KÍCH THƯỚC VỊ THẾ DỰA TRÊN BIẾN ĐỘNG (POSITION SIZING)

Hệ thống tính toán khối lượng vị thế và hình học dừng lỗ phân tách theo 2 động cơ chuyên biệt (**Dual-Engine Sizing & Risk Protection**):

### 4.1. Phân hệ Coin Top & Mainstream Altcoin (`MAINSTREAM_ALTCOIN`)
* Áp dụng tính toán Stop Loss động theo biến động thực tế ATR (Average True Range):
  $$\text{Stop Loss}_{\text{Long}} = \text{Entry} - (2.5 \times \text{ATR}_{14})$$
  $$\text{Stop Loss}_{\text{Short}} = \text{Entry} + (2.5 \times \text{ATR}_{14})$$
* **Hành lang thở:** Hệ số $\ge 2.5 \times \text{ATR}$ giúp loại trừ các cú quét râu nến H1/H4 thông thường của Bitcoin và coin top.
* **Tỷ lệ phân bổ vốn:** $10.0\% - 25.0\%$ NAV danh mục.
* **Công thức khối lượng lệnh:**
  $$\text{Khối lượng vào lệnh (Quantity)} = \min\left(\frac{\text{NAV} \times 1\%}{|\text{Entry} - \text{Stop Loss}|}, \frac{\text{NAV} \times 25\%}{\text{Entry}}\right)$$

### 4.2. Phân hệ Meme Coin & Microcap On-Chain (`MEME_COIN`)
Do độ trượt giá (slippage) cao và râu nến quét thanh khoản DEX cực mạnh:
* **Stop Loss Cố Định Chống Quét Râu:** $\text{Stop Loss} = \text{Price} \times 0.75$ (Khoảng thở $-25\%$).
* **Vùng Gom Entry Chiết Khấu (Dip Retest):** $[\text{Price} \times 0.88, \text{Price} \times 0.98]$ (từ $-2\%$ đến $-12\%$, không mua đuổi đỉnh).
* **Phân Bổ Vốn Siêu Nhỏ (Micro Allocation):** $1.0\% - 3.0\%$ NAV danh mục (Mặc định $2.0\%$).
  $$\text{Tổn Thất Tối Đa Trên Danh Mục} = 2.0\% \times 25\% = 0.5\% \text{ NAV}$$
* **Chốt Lời 3 Nấc Rút Gốc Free-Roll:**
  - $\text{TP1} = +50\%$ (Chốt $50\%$ số token để thu hồi $100\%$ tiền gốc ban đầu).
  - $\text{TP2} = +120\%$ (Chốt tiếp $30\%$ lợi nhuận).
  - $\text{TP3} = +350\%$ (Gồng $20\%$ Moonbag theo đà tăng).
* **Thoát Lệnh Chủ Động (On-Chain Invalidation):** Kích hoạt cảnh báo thoát hàng khẩn cấp ngay khi thanh khoản Pool bị rút $> 25\%$ hoặc phát hiện Top 10 ví xả hàng mà không chờ quét Stop Loss.

---

## 5. CƠ CHẾ DỪNG KHẨN CẤP (KILL SWITCH SPECIFICATION)

### 5.1. Các kênh kích hoạt Kill Switch
1. **Giao diện Web Dashboard:** Nút bấm màu đỏ được bảo vệ bằng modal xác nhận 2 lớp.
2. **Lệnh Telegram Bot:** Gửi cú pháp `/kill_switch <SECRET_TOKEN>` từ tài khoản Telegram của Quản trị viên đã được đăng ký trước.
3. **Kích hoạt Tự động:** Khi hệ thống phát hiện mất kết nối dữ liệu giá quá 60 giây hoặc tiến trình Reconciliation phát hiện tài khoản âm bất thường.

### 5.2. Hành động của Kill Switch (Thực thi trong $\le 2\text{s}$)
```
BƯỚC 1: Đặt cờ `PORTFOLIO_FROZEN = TRUE` (Chặn ngay lập tức mọi tín hiệu mở lệnh mới).
BƯỚC 2: Gọi đồng thời API sàn `cancel_all_orders()` để hủy toàn bộ lệnh chờ (Pending/Limit).
BƯỚC 3: Đối với các vị thế đang mở: Bắn lệnh bán Market (Spot Sell) để thanh lý toàn bộ về tiền mặt (USDT/Cash).
BƯỚC 4: Ghi Audit Log mức CRITICAL và gửi còi báo động khẩn cấp tới kênh Telegram và SMS.
```

---

## 6. TIẾN TRÌNH ĐỐI SOÁT TỰ ĐỘNG (RECONCILIATION WORKER)

Một background worker độc lập chạy định kỳ mỗi **30 giây** để phát hiện và xử lý bất kỳ sai lệch nào giữa hệ thống và sàn giao dịch:

1. **Lấy danh sách lệnh mở từ sàn (REST API):** So sánh từng `exchange_order_id` với các lệnh có trạng thái `SUBMITTED` trong Database nội bộ.
   - *Nếu trên sàn đã khớp nhưng DB chưa cập nhật:* Cập nhật DB sang `FILLED`, kích hoạt tính toán PnL.
   - *Nếu trên sàn đã hủy nhưng DB vẫn đang chờ:* Cập nhật DB sang `CANCELED`.
2. **Lấy số dư tài sản thực tế:** So sánh số dư từng token giữa sàn và nội bộ. Nếu phát hiện chênh lệch vượt quá sai số làm tròn cho phép:
   - Ghi nhật ký cảnh báo Discrepancy.
   - Tạm dừng mở lệnh trên cặp tài sản đó cho đến khi người dùng kiểm tra.

---

## 7. MÔ PHỎNG GIAO DỊCH GIẢ LẬP (PAPER TRADING ENGINE)

Để phản ánh chính xác kết quả giao dịch trước khi nạp tiền thật, Paper Trading Engine không khớp lệnh đơn giản theo giá thị trường hiện tại mà áp dụng:
1. **Mô phỏng Phí sàn:** Trừ phí Taker ($0.1\%$) hoặc Maker ($0.05\%$) trực tiếp vào số dư ảo.
2. **Mô phỏng Trượt giá (Slippage Model):** 
   - Với các lệnh kích thước nhỏ ($< 1,000\text{ USD}$): Trượt giá cố định $0.02\% - 0.05\%$.
   - Với các lệnh kích thước lớn: Tính toán độ trượt giá dựa trên độ sâu khối lượng của 20 bước giá Orderbook thực tế tại thời điểm khớp.

---

## 8. QUẢN TRỊ RỦI RO ĐẶC THÙ CHO PHÂN HỆ MEME COIN (MEME RISK & VOLATILITY SHIELD)

Chi tiết đặc tả tại [12_meme_coin_intelligence_and_strategy.md](file:///Users/alex/Documents/trading_warning/docs/12_meme_coin_intelligence_and_strategy.md). Đối với danh mục Meme Coin, Risk Engine áp dụng bộ quy tắc tách biệt:

1. **Ví On-Chain Tách Biệt & Trần Vốn Tuyệt Đối:** Toàn bộ lệnh Meme Coin chỉ được giải ngân từ bảng `meme_wallets` với trần vốn tối đa `meme_portfolio_total_cap` (mặc định $5\% - 10\%$ NAV) và trần mỗi lệnh `max_order_ticket_usd` (\$30 - \$50), không bao giờ sử dụng tiền từ tài khoản CEX Spot chính.
2. **Lá Chắn Bão Thị Trường (Market Volatility Shield):** Khi BTC giảm $\ge 3\%$ trong 60 phút hoặc trước/sau 2 giờ công bố tin vĩ mô lớn (CPI, FOMC, NFP), hệ thống kích hoạt cờ `is_market_warning_active = TRUE`, lập tức đóng băng việc tìm kiếm và cấm mở lệnh mua Meme mới.
3. **Tự Động Thu Hồi 100% Vốn Gốc (Capital Recovery Trigger):** Khi giá đạt mức lợi nhuận cấu hình `capital_recovery_profit_pct` (mặc định $+80\%$), hệ thống tự động bán số lượng token tương ứng để thu hồi trọn vẹn $100\%$ tiền gốc ban đầu, chuyển số token còn lại sang trạng thái `MOONBAG_ACTIVE` (Free-Roll).
4. **Giám Sát Sau Khi Vào Lệnh & Thoát Lệnh Sớm (Proactive Early Exit):** Nếu sau khi mua mà lượng bài thảo luận giảm $> 60\%$ hoặc phát hiện tin FUD/Dev rút thanh khoản, hệ thống phát tín hiệu cảnh báo bán thoát hàng khẩn cấp trước khi giá rơi về ngưỡng cắt lỗ cứng (-25%).
5. **Ma Trận Bảo Vệ Moonbag Chống Cá Mập Xả:** Khi phát hiện lệnh xả lớn $> 3\%$ Pool hoặc giá tụt dốc $> 15\%$ trong 1-3 phút:
   - *Vị thế đang lãi lớn ($> +150\%$):* Bán ngay 50% số hàng Moonbag còn lại để khóa lãi.
   - *Dấu hiệu Rugpull / Xả sạch:* Bán sạch 100% ngay lập tức với Priority Fee cao nhất (Jito MEV bundle) để bảo toàn vốn.
