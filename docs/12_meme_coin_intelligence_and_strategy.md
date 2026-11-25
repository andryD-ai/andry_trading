# DOCUMENT 12: MEME COIN INTELLIGENCE & INFO-DRIVEN STRATEGY
## System: AI Trading Intelligence & Automated Trading Platform (`trading-warning`)

---

## 1. TỔNG QUAN & TRIẾT LÝ ĐẦU TƯ MEME COIN (INVESTMENT MANIFESTO)

Khác biệt hoàn toàn với giao dịch giao ngay (Spot) các coin lớn trên CEX, đầu tư Meme coin mang tính chất rủi ro cực đoan nhưng có tỷ lệ lợi nhuận bất đối xứng (Asymmetric Upside). Do đó, phân hệ **Meme Coin Intelligence & Strategy** được xây dựng dựa trên triết lý **"Asymmetric Quick-Win & Capital Recycling"** (Lợi nhuận bất đối xứng, thu hồi vốn thần tốc, bảo vệ lãi gồng free-roll).

### 1.1. 5 Nguyên Tắc Cốt Lõi:
1. **Cô Lập Vốn Tuyệt Đối (Strict Account Isolation):**
   - Tài khoản và ví giao dịch Meme coin là **Ví On-chain chuyên dụng (Dedicated DEX Hot Wallets)**, hoàn toàn tách biệt với tài khoản giao dịch CEX chính để ngăn ngừa rủi ro lây lan (Contagion Risk).
   - Toàn bộ cấu hình giới hạn vốn được lưu trữ trong Database và có thể cập nhật linh hoạt qua API/Dashboard.
2. **Chiến Lược Quick-Win "Đớp Nhỏ - Phân Tán Rộng" (Spray & Pray with High Filter):**
   - Không dồn vốn vào một đồng coin duy nhất. Mỗi lệnh đi một tấm vé nhỏ (Ticket Size) cố định (ví dụ: $0.2\% - 0.5\%$ quỹ meme, tương đương \$20 - \$50).
   - Tập trung tích lũy các trận thắng nhanh $+30\% - +80\%$ để tạo thặng dư an toàn.
3. **Thu Hồi Vốn Gốc Thần Tốc (Capital Recovery Trigger):**
   - Khi giá đạt mức mục tiêu (ví dụ: $+50\% \rightarrow +100\%$, tương đương x1.5 hoặc x2), **hệ thống tự động bán một phần vị thế để rút đủ 100% số vốn gốc ban đầu**.
   - Số token còn lại trở thành **"Moonbag" (Hàng miễn phí / Free-Roll)** với rủi ro bằng 0.
4. **Kiểm Duyệt 2 Lớp (Human-In-The-Loop Approval):**
   - Vì tính biến động dữ dội của meme coin, hệ thống **không tự ý mua token mới** nếu chưa có sự phê duyệt trực tiếp của Admin/Trader qua nút bấm tương tác trên Telegram Bot.
5. **Giám Sát Sau Khi Vào Lệnh & Thoát Lệnh Sớm (Proactive Early Exit):**
   - Theo dõi liên tục 24/7 sau khi vào lệnh: nếu xuất hiện tin FUD, lượng thảo luận nguội lạnh hoặc cá mập xả hàng, hệ thống phát tín hiệu cảnh báo thoát hàng ngay để giữ vốn thay vì chờ cắn Stop Loss.

---

## 2. BỘ THÔNG SỐ CẤU HÌNH QUẢN TRỊ RỦI RO & LƯU TRỮ CSDL

Toàn bộ thông số vận hành của phân hệ Meme Coin được lưu trữ trong bảng `meme_configs` của PostgreSQL, hỗ trợ cập nhật thời gian thực (Hot-reload) mà không cần khởi động lại dịch vụ:

| Tên Tham Số Cấu Hình | Kiểu Dữ Liệu | Mặc Định | Mô Tả Nghiệp Vụ & Giới Hạn An Toàn |
| :--- | :---: | :---: | :--- |
| `meme_portfolio_total_cap` | `NUMERIC(24,8)` | `500.0` | Tổng hạn mức vốn tối đa (USD) được phép nạp vào ví Meme. |
| `max_order_ticket_usd` | `NUMERIC(24,8)` | `30.0` | Giá trị tối đa cho mỗi lệnh mua một token meme (Trần vé vào). |
| `capital_recovery_profit_pct` | `NUMERIC(5,2)` | `80.0` | % Lợi nhuận đạt mức để tự động kích hoạt lệnh bán rút 100% vốn gốc. |
| `max_daily_meme_loss_usd` | `NUMERIC(24,8)` | `100.0` | Giới hạn thua lỗ tối đa trong ngày của phân hệ Meme. Vượt ngưỡng sẽ tự khóa. |
| `hard_stop_loss_pct` | `NUMERIC(5,2)` | `25.0` | Ngưỡng cắt lỗ cứng tối đa (-25%) tính từ giá vào lệnh. |
| `trailing_stop_moonbag_pct` | `NUMERIC(5,2)` | `20.0` | Ngưỡng Trailing Stop tính từ đỉnh cao nhất cho số hàng Moonbag còn lại. |
| `max_slippage_pct` | `NUMERIC(5,2)` | `5.0` | Giới hạn trượt giá tối đa cho phép khi thực hiện Swap trên DEX. |
| `min_safety_score` | `INT` | `85` | Điểm an toàn hợp đồng tối thiểu (thang điểm 100) từ Radar Anti-Rug. |
| `is_market_warning_active` | `BOOLEAN` | `FALSE` | Trạng thái khóa ngắt mạch tự động khi thị trường vĩ mô biến động mạnh. |

---

## 3. LÁ CHẮN THỊ TRƯỜNG BIẾN ĐỘNG (MARKET-WIDE VOLATILITY WARNING)

Meme coin là nhóm tài sản thanh khoản mỏng nhất; khi thị trường chung biến động mạnh hoặc hoảng loạn, Meme coin sẽ bị xả và rút thanh khoản nghiêm trọng nhất.

```
[Bộ Giám Sát Thị Trường Vĩ Mô (Macro Sensor)]
               │
               ├─► Giá BTC giảm >= 3.0% trong 60 phút
               ├─► Lịch kinh tế: Trước/Sau 2h sự kiện đỏ (CPI, FOMC, NFP)
               ├─► Tỷ lệ thanh lý toàn thị trường (Liquidation Cascade) > $50M/h
               │
               ▼
[KÍCH HOẠT LÁ CHẮN: MARKET_VOLATILITY_WARNING = TRUE]
               │
               ├─► 1. Cập nhật DB: meme_configs.is_market_warning_active = TRUE
               ├─► 2. HARD BLOCK: Tạm dừng quét và cấm gửi đề xuất mua meme mới
               ├─► 3. Gửi cảnh báo đỏ tới Telegram Admin:
               │      "⚠️ THỊ TRƯỜNG BIẾN ĐỘNG MẠNH - TẠM DỪNG VÀO KÈO MEME!"
               └─► 4. Nâng mức cảnh giác cho các vị thế Meme đang mở
```

Khi các chỉ số thị trường trở lại trạng thái ổn định trong tối thiểu 60 phút liên tục, hệ thống mới tự động gỡ cờ cảnh báo hoặc cho phép Admin gỡ thủ công qua lệnh `/meme_resume`.

---

## 4. QUY TRÌNH THU THẬP THÔNG TIN & RADAR AN TOÀN (PIPELINE)

```mermaid
flowchart TD
    subgraph S1["1. Lắng nghe Thông tin & Fandoms"]
        TG["Telegram Alpha Groups"] & X["Twitter / X Mentions"] & DISC["Discord Fandoms"] --> Aggregator["Social Stream Aggregator"]
        Aggregator --> SpamFilter["Bộ Lọc Bot Spam & Wash Trading"]
        SpamFilter --> ExtractCA["Trích xuất Contract Address (CA)"]
    end

    subgraph S2["2. Lá chắn An toàn On-Chain (Anti-Rug)"]
        ExtractCA --> RugRadar["Radar An Toàn Hợp Đồng & Thanh Khoản"]
        RugRadar --> SecurityAPI["Gọi GoPlus Security & RugCheck API"]
        SecurityAPI --> GateCheck{"Điểm An Toàn >= 85 & Đạt 5 Chốt?"}
        GateCheck -->|Trượt| DropAudit["Hủy & Ghi Log Cảnh Báo Lừa Đảo"]
    end

    subgraph S3["3. Đánh giá Luận điểm & Phân bổ Vốn"]
        GateCheck -->|Đạt| NarrativeEngine["LLM Narrative & Catalyst Valuation"]
        NarrativeEngine --> StrategyBuilder["Thiết lập Kế hoạch: Entry, Vốn, TP1, SL"]
    end

    subgraph S4["4. Duyệt 2 Lớp (Human-In-The-Loop)"]
        StrategyBuilder --> TgAdvisory["Gửi Đề Xuất Kèm Nút Bấm Qua Telegram"]
        TgAdvisory --> UserDecision{"Admin Phê Duyệt?"}
        UserDecision -->|Từ chối / Quá 10p| Discard["Hủy Kèo & Không Mua"]
        UserDecision -->|Bấm DUYỆT| ExecDEX["Gửi Lệnh Mua Qua DEX Execution Router"]
    end
```

### 5 Chốt Kiểm Tra An Toàn Bắt Buộc (Anti-Rug Gatekeeper):
1. **Liquidity Burned/Locked:** $100\%$ LP ban đầu phải được đốt (Burned) hoặc khóa trên 6 tháng.
2. **Authority Renounced:** Mint Authority và Freeze Authority phải là `None` (không thể in thêm token hoặc chặn ví bán).
3. **Honeypot & Tax:** Phí mua (Buy Tax) $\le 1\%$ và phí bán (Sell Tax) $\le 1\%$.
4. **Top 10 Holders:** Tổng lượng nắm giữ của 10 ví lớn nhất (không tính pool LP) không được vượt quá $25\%$ tổng cung.
5. **Dev Wallet Cluster:** Không phát hiện dấu hiệu ví Dev chia nhỏ hàng loạt ví phụ để xả ngầm (Sybil / Clustered wallets).

---

## 4.1. CƠ CHẾ ĐỊNH HÌNH ENTRY & STOP LOSS CHỐNG QUÉT RÂU (WICK-SWEEP PREVENTION)

Do đặc thù thanh khoản mỏng trên các sàn phi tập trung (Raydium, Uniswap) và hoạt động càn quét của các MEV bot / Sniper, meme coin thường xuyên tạo ra các râu nến giật sâu từ $10\% - 20\%$ trong vài giây trước khi tiếp diễn đà tăng. Nếu áp dụng mức Stop Loss hẹp như coin top (ví dụ $-1.5\% \rightarrow -3\%$) thì tỷ lệ bị dừng lỗ oan (Wick Sweep) là $100\%$.

Hệ thống triển khai chuẩn hóa hình học vào lệnh và dừng lỗ chống quét râu như sau:

### 1. Khoảng Thở Dừng Lỗ Cố Định $-25\%$ (Breathing Room)
* **Công thức Stop Loss:**
  $$\text{Stop Loss} = \text{Current Price} \times 0.75 \quad (-25\%)$$
* Biên độ $-25\%$ tạo một hành lang đủ rộng để hấp thụ các đợt giật râu của bot MEV và các đợt rũ hàng (shakeout) ngắn hạn mà không bị văng khỏi vị thế.

### 2. Vùng Gom Entry Chờ Retest (Dip Retest Range), Tuyệt Đối Không FOMO
Hệ thống không kích hoạt mua ngay tại đỉnh nến xanh hiện tại ($p$), mà thiết lập vùng chờ khớp limit/retest chiết khấu:
* $\text{Entry High} = p \times 0.98$ (Chiết khấu $-2\%$)
* $\text{Entry Low} = p \times 0.88$ (Chiết khấu $-12\%$)
* **Ý nghĩa:** Tránh hoàn toàn việc đu đỉnh cục bộ khi các nhóm sniper ban đầu xả chốt lời.

### 3. Cân Bằng Toán Học Bằng Phân Bổ Vốn Siêu Nhỏ (Micro Position Sizing)
Để bù trừ cho khoảng dừng lỗ xa ($-25\%$), hệ thống khống chế tỷ lệ phân bổ vốn tối đa:
* `suggested_allocation_pct`: $1.0\% - 3.0\%$ NAV danh mục (Mặc định: $2.0\%$).
* **Công thức Rủi Ro Tổng:**
  $$\text{Tổn Thất Tối Đa Trên NAV} = 2.0\% \times 25\% = 0.5\% \text{ tổng tài khoản}$$
* Ngay cả khi token sập chạm đúng Stop Loss $-25\%$, danh mục tổng chỉ thiệt hại $0.5\%$, triệt tiêu hoàn toàn nguy cơ cháy tài khoản.

### 4. Chiến Lược Chốt Lời 3 Nấc (3-Stage Moonbag Take-Profit)
* **TP1 ($+50\%$ / 1.5x):** Chốt $50\%$ vị thế $\rightarrow$ Rút toàn bộ $100\%$ tiền gốc ban đầu về ví an toàn. Vị thế còn lại chính thức trở thành **Free-Roll (Vốn rủi ro = 0)**.
* **TP2 ($+120\%$ / 2.2x):** Chốt tiếp $30\%$ số lượng token còn lại để hiện thực hóa thặng dư lớn.
* **TP3 ($+350\%$ / 4.5x):** $20\%$ còn lại thả trôi Moonbag để đón sóng bùng nổ $x5, x10$.

### 5. Hủy Kế Hoạch Chủ Động Dựa Trên Thanh Khoản On-Chain (On-Chain Liquidity Invalidation)
Không thụ động chờ giá rơi xuống chạm Stop Loss, hệ thống giám sát dòng tiền và kích hoạt trạng thái **Hủy / Thoát Khẩn Cấp (Invalidated)** ngay khi:
> *"Thanh khoản pool DEX bị rút đột ngột $> 25\%$ hoặc phát hiện cụm ví top 10 holders xả hàng liên tiếp qua router."*

---

## 5. THEO DÕI LIÊN TỤC SAU KHI VÀO LỆNH & THOÁT LỆNH SỚM (POST-ENTRY MONITORING)

Ngay sau khi lệnh mua khớp thành công trên DEX, vị thế được gán trạng thái `INITIAL_ENTRY` và được giám sát bởi tiến trình `MemeLiveTracker` với chu kỳ **2 giây/lần**:

```
[VỊ THẾ ĐANG MỞ: INITIAL_ENTRY]
               │
               ▼ (Quét liên tục giá, volume và thông tin mạng xã hội)
               │
   ┌───────────┴────────────────────────────────────────────────┐
   ▼                                                            ▼
[DẤU HIỆU CẢNH BÁO NGUY HIỂM]                       [ĐẠT MỤC TIÊU LỢI NHUẬN]
- Lượng bài thảo luận giảm > 60% (Fading Hype)      - Lợi nhuận >= capital_recovery_profit_pct
- Xuất hiện tin FUD / Dev rút ví phụ                 (Ví dụ: +80% hoặc +100%)
- Volume giao dịch sụt giảm đột ngột                            │
               │                                                ▼
               ▼                                    [TỰ ĐỘNG BÁN RÚT 100% GỐC]
   [KÍCH HOẠT THOÁT LỆNH SỚM]                       - Bán số lượng tương ứng với vốn ban đầu
   - Gửi cảnh báo khẩn cấp tới Telegram             - Chuyển trạng thái sang MOONBAG_ACTIVE
   - Khuyến nghị bán thoát hàng ngay (Hòa/Lỗ nhẹ)   - Ghi nhận PnL thực tế vào DB
   - Không thụ động chờ quét dính Hard Stop Loss
```

---

## 6. MA TRẬN BẢO VỆ LÃI (MOONBAG DEFENSE MATRIX)

Khi vị thế đã rút $100\%$ gốc và chuyển sang trạng thái `MOONBAG_ACTIVE`, số token còn lại là "tiền lãi thuần túy". Hệ thống kích hoạt **Radar Giám Sát Cá Mập Xả Hàng (Whale Dump Detector)**:

### 6.1. Dấu hiệu nhận diện xả hàng bất thường:
- Có một giao dịch bán đơn lẻ chiếm $> 3\%$ tổng thanh khoản của Pool.
- Giá token sụt giảm $> 15\%$ chỉ trong vòng $1 - 3$ phút kèm theo khối lượng bán áp đảo ($> 75\%$ Sell Volume).
- Tổng thanh khoản của Pool bị sụt giảm bất thường.

### 6.2. Ma trận Ra Quyết Định Thoát Hàng Động (Tiered Exit):

| Tình Huống Thị Trường | Tỷ Suất Sinh Lời Hiện Tại | Hành Động Thoát Hàng Của Hệ Thống |
| :--- | :---: | :--- |
| **Biến động thông thường** | Lãi dương ổn định | Duy trì Trailing Stop thả lỏng $20\%$ từ đỉnh giá cao nhất. |
| **Whale xả hàng lần 1 (Cảnh báo)** | Vị thế đang lãi lớn ($> +150\%$) | **Bán ngay 50% số token Moonbag còn lại** để khóa cứng phần lớn khoản lãi vào số dư an toàn. |
| **Xả sập sàn / Dấu hiệu Rugpull** | Giá tụt dốc đứng $> 25\%$ | **Bán sạch 100% toàn bộ token còn lại ngay lập tức** bằng lệnh Market với Priority Fee cao nhất (Jito MEV bundle) để bảo toàn số lãi cuối cùng. |

---

## 7. MẪU BẢNG ĐỀ XUẤT TELEGRAM (HUMAN-IN-THE-LOOP ADVISORY)

Khi thỏa mãn tất cả tiêu chí an toàn và động lượng, hệ thống gửi thông điệp sau tới Telegram của Admin:

```
🚨 [MEME ALPHA OPPORTUNITY DETECTED] 🚨
Token: $CHILLGUY | Mạng: Solana
Hợp đồng (CA): 7xK...9zP | Sàn: Raydium / Pump.fun
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🛡️ Điểm An Toàn (Anti-Rug): 94/100
   • LP: 100% Burned | Mint/Freeze: Renounced
   • Top 10 Holders: 14.2% | Tax: 0% / 0%
🔥 Chỉ Số Động Lượng Fandom:
   • 19 nhóm Telegram nhắc tới trong 15 phút qua (+320%)
   • Câu chuyện: Xu hướng meme viral TikTok lan tỏa sang Twitter
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🎯 Kế Hoạch Đầu Tư Đề Xuất:
   • Phân bổ vốn: $30.00 USDT (chiếm 0.3% Quỹ Meme)
   • Vùng mua kỳ vọng: $0.0025 - $0.0028
   • Điểm kích hoạt Rút 100% Gốc (TP1): $0.0050 (+80%)
   • Kế hoạch Moonbag (Lãi free): Trailing Stop 20% + Radar chống cá mập
   • Cắt lỗ cứng (Hard SL): $0.0019 (-25%)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
⏱️ Yêu cầu hết hạn sau: 10 phút

[ ✅ DUYỆT ĐẶT LỆNH ($30) ]    [ ❌ TỪ CHỐI ]
```

---

## 8. QUY TRÌNH XỬ LÝ LỖI & SỰ CỐ GIAO DỊCH DEX (ERROR HANDLING)

1. **Lỗi Trượt Giá (Slippage Exceeded):** Nếu giá biến động quá nhanh vượt quá cấu hình `max_slippage_pct`, lệnh giao dịch tự động hủy bỏ để tránh bị MEV Sandwich Attack.
2. **Kẹt Giao Dịch Mạng (Transaction Timeout):** Giao dịch gửi đi không được xác nhận sau 15 giây sẽ bị hủy (Timeout) và hoàn lại trạng thái.
3. **Cơ Chế Phí Ưu Tiên (Dynamic Priority Fees):** Trên mạng Solana, hệ thống tự động tăng Compute Unit Price và sử dụng Jito Block Engine để đảm bảo tốc độ khớp lệnh trong các thời khắc cao điểm.