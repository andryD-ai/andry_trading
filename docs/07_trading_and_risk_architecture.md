# DOCUMENT 7: TRADING & RISK ARCHITECTURE
## System: AI Trading Intelligence & Automated Trading Platform

> Tài liệu này mô tả **hệ thống đang chạy** (cập nhật 2026-11-29). Mọi tham số nêu ở đây đều là setting chỉnh được trên dashboard (bảng `trade_settings`). Giá trị trong ngoặc là mặc định.

---

## 1. Nguyên tắc

1. **Logic rủi ro tất định, dùng chung cho paper và live.** AI/LLM chỉ đề xuất kế hoạch. Mọi lệnh đều phải qua cùng một cửa kiểm tra rủi ro và cùng một công thức size lệnh, bất kể chạy paper hay sàn thật.
2. **Luôn có Stop Loss.** Lệnh không có SL hợp lệ (đúng phía so với giá vào) bị từ chối. Trên sàn, SL được gắn kèm lệnh vào. Không đặt hoặc không dời được SL thì **bán ngay**.
3. **Size theo rủi ro, không theo % vốn cố định.** Mỗi lệnh lỗ tối đa một tỷ lệ vốn cố định nếu chạm SL.
4. **Chỉ vào lệnh bằng lệnh maker treo sẵn**, không đuổi giá.
5. **Khóa an toàn được lưu bền** (kill switch, circuit breaker, khóa bão, tạm dừng theo coin), không mất khi restart.
6. **Sàn là nguồn sự thật** khi chạy live. Bot đối soát mỗi 30 giây.

---

## 2. Vòng đời kế hoạch và vị thế

```
          tạo kế hoạch (worker / radar / MACRO_NEWS)
                         │  xét duyệt: R:R ≥ 1.8 (tự tính từ giá), SL đúng phía, phí,
                         │  hàng chờ ≤ 8, meme ≤ 2 slot
                         ▼
                  WAITING_ENTRY ── hết hạn (24h; meme 3h; MACRO_NEWS 15') ─► EXPIRED
                         │        vô hiệu / đảo xu hướng / quỹ bị tắt ───────► INVALIDATED / CANCELLED
                         │ cửa rủi ro mở → đặt lệnh treo maker 50/50
                         │ cửa rủi ro đóng (bão, kill switch…) → rút lệnh treo, kế hoạch vẫn chờ
                         ▼
             giá chạm limit → khớp maker (phần 2 khớp sau thì vào thêm)
                         ▼
                      ACTIVE ── chạm SL (tính theo đáy giá trong khoảng quét) ─► HIT_STOP_LOSS
                         │  dời SL về hòa vốn khi đi được 70–80% tới TP1 (50% khi biến động mạnh)
                         ▼ chạm TP1
            ┌────────────┴────────────┐
       không có TP2               có TP2 → chốt 25% / 70% (MACRO_NEWS: 50%), khóa SL trên giá vào
     HIT_TP1 (đóng hết)               ▼
                                TP1_PARTIAL ── TP2 ─► HIT_TP2 ; chạm SL đã khóa ─► HIT_TP1_TRAILING
```

- Nếu SL và TP cùng bị chạm trong một khoảng quét, hệ thống giả định **SL chạm trước** để kết quả không đẹp hơn thực tế.
- Đóng thủ công, kill switch, giới hạn thời gian của MACRO_NEWS, hoặc thoát do lãi vay margin đều đưa kế hoạch về `CLOSED_MANUAL`.

---

## 3. Cửa kiểm tra rủi ro (`src/modules/risk/entry_gate.py`)

Mọi lệnh mới đều qua `PaperTradingSimulator.size_new_entry`. Hàm này gọi cửa kiểm tra theo thứ tự:

| # | Kiểm tra | Chặn khi |
|---|---|---|
| 1 | Kill switch | Đang bật (giữ tới khi gõ `/cb reset`) |
| 2 | Circuit breaker | 3 SL liên tiếp, 5 SL/24h, hoặc tỷ lệ thắng 10 lệnh gần nhất < 30%; khóa 4 giờ |
| 3 | Chế độ thị trường | Bão (BTC −3%/60 phút, ±2h quanh tin USD mức HIGH, kill switch) hoặc biến động BTC 1h ≥ 1.8%. Lệnh `MACRO_NEWS` được miễn riêng khóa ±2h quanh tin và khóa biến động |
| 4 | Meme | Tắt vào ngày có tin vĩ mô hoặc khi biến động mạnh |
| 5 | Lỗ trong ngày | ≥ `MAX_DAILY_LOSS_PCT` (2%): lãi/lỗ đã chốt hôm nay + lãi/lỗ tạm tính |
| 6 | Lỗ 7 ngày | ≥ `MAX_WEEKLY_LOSS_PCT` (4%) |
| 7 | Sụt giảm từ đỉnh | ≥ `MAX_DRAWDOWN_PCT` (10%): chặn. ≥ `DRAWDOWN_HALF_SIZE_PCT` (6%): giảm nửa rủi ro |
| 8 | Spread | > `MAX_ALLOWED_SPREAD_PCT` (0.15%), đọc từ bookTicker của Binance (bỏ qua nếu không lấy được) |
| 9 | Live | Chỉ Long trên spot; coin đang bị đối soát tạm dừng thì chặn |

Sau cửa kiểm tra là các giới hạn danh mục. Các giới hạn này tính cả **lệnh treo chưa khớp**, giống như trên sàn:
- tổng rủi ro nếu mọi lệnh cùng chạm SL ≤ 3% (1.5% vào ngày có tin);
- tối đa 3 lệnh cùng chiều;
- tối đa 5 vị thế đang chịu rủi ro (3 vào ngày có tin), cộng 1 slot cho kèo rất tốt;
- tối đa 2 slot meme.

**Vị thế đã khóa hòa vốn** (SL đã bù đủ phí và trượt giá khi thoát; với margin còn phải bù cả lãi vay đã phát sinh) **không tính vào các giới hạn trên.** Vốn là giới hạn tự nhiên của chúng.

---

## 4. Size lệnh

```
notional = vốn × rủi_ro% / (khoảng_cách_SL% + chi_phí_khứ_hồi%)
```

- `rủi_ro%`: `RISK_PER_TRADE_PCT_NORMAL` (0.5%), hoặc `RISK_PER_TRADE_PCT_VOLATILE` (0.25%) vào ngày có tin vĩ mô. Giảm một nửa khi sụt giảm ≥ 6%, hoặc sau 2 lệnh thua liên tiếp.
- `chi_phí_khứ_hồi%` = 2 × (phí taker + trượt giá). Spot là 0.30%; meme lấy trượt giá theo `MEME_MAX_SLIPPAGE_PCT`.
- Các trần áp lên notional:
  - `MAX_WEIGHT_PER_ASSET_PCT` (15%), tính cả phần đang giữ và đang treo của cùng coin;
  - `MAX_SINGLE_TRADE_SL_RISK_PCT` (1.5%);
  - vốn khả dụng của quỹ, đã trừ 35% dự phòng (`RESERVE_CAPITAL_PCT`) và phần vốn đang bị lệnh treo khóa;
  - meme: min(`MEME_MAX_ORDER_TICKET_USD` = $20, `MEME_MAX_TICKET_PCT_NAV` = 1% vốn);
  - MACRO_NEWS: ≤ $40 và rủi ro ≤ 0.1% (bằng 50% mức này khi số liệu sát dự báo hoặc chưa có).
- Lệnh dưới mức tối thiểu của sàn thì bỏ. Phần lệnh (khi chia 50/50) dưới mức tối thiểu thì gộp thành 1 lệnh.

**Ba quỹ vốn và tài khoản** (`src/modules/execution/accounts.py`):

| Quỹ | Vốn (cấu hình hiện tại $1,500) | Tài khoản | Sàn mặc định |
|---|---|---|---|
| STABLECOIN (Long coin lớn) | $1,000 | STABLE_MARGIN | Bybit |
| MARGIN (Short x1) | $300 | STABLE_MARGIN | Bybit |
| MEMECOIN | $200 | MEME | OKX |

---

## 5. Hình học kế hoạch

- **Coin lớn:** SL = `ADVISORY_ATR_MULTIPLIER` (2.0) × ATR tính từ giữa vùng mua; TP1 = 2R; TP2 = 3.4R. Chỉ Short khi xu hướng giảm và RSI trong khoảng 30–45. Xu hướng giảm mà RSI ngoài khoảng đó thì `STAND_ASIDE` (không giao dịch), không bao giờ Long ngược xu hướng giảm.
- **Meme:** vùng mua 90–98% giá hiện tại, SL cứng `MEME_HARD_STOP_LOSS_PCT`, TP1 bằng mức lãi thu hồi vốn. Mô tả kế hoạch chỉ nói hợp đồng "an toàn" khi đã có kết quả kiểm tra anti-rug.
- **MACRO_NEWS** (`src/modules/strategies/macro_news.py`):
  - chỉ BTC, chỉ tin USD mức HIGH;
  - chờ 3 phút để giá quét hai đầu (1 phút nếu số liệu thực tế lệch dự báo mạnh và cùng chiều giá);
  - nến 1 phút đóng ngoài vùng tin ≥ 0.15% (0.10% ở chế độ số liệu lệch mạnh) thì treo lệnh maker chờ giá test lại mép vùng;
  - SL ở giữa vùng tin; chốt 50% tại 1R, phần còn lại ở 1.5R; giới hạn thời gian 60 phút;
  - số liệu lệch mạnh mà ngược chiều giá thì bỏ qua tin.

---

## 6. Thực thi (`src/modules/execution/backend.py`)

`get_execution_backend()` trả về `RoutingExecutionBackend`, chọn backend cho từng kế hoạch:
- **Paper** (`PaperExecutionBackend`) là mặc định.
- **Live** (`LiveExecutionBackend`) khi `DEFAULT_EXECUTION_MODE` là CANARY/FULL_LIVE **và** tài khoản của kế hoạch đã bật live execution (bảng `exchange_accounts`).
- Kế hoạch đã có lệnh ở chế độ nào thì luôn ở chế độ đó.

**Lệnh vào:** lệnh post-only treo sẵn, chia 50/50 (mép gần của vùng mua và giữa vùng). Lệnh mua không bao giờ đặt cao hơn giá thị trường. Lệnh treo khóa vốn và chiếm slot.

**Khi cửa rủi ro đóng:** chỉ rút **lệnh vào chưa khớp**. Vị thế và SL của nó được giữ.

**Paper mô phỏng giống sàn:**
- khớp khi giá chạm limit, xét theo đỉnh/đáy nến 1 giây giữa hai lần quét;
- khớp đúng giá limit, phí maker;
- lệnh vừa đặt không khớp theo cú chạm xảy ra trước khi lệnh tồn tại;
- TP là maker; SL là taker có trượt giá, khớp theo giá thực tế nếu giá gap qua SL;
- margin bị tính lãi vay theo giờ (`MARGIN_BORROW_RATE_HOURLY_PCT`).

**Live** (`src/integrations/exchanges/`):
- **Bybit V5:** lệnh PostOnly kèm TP/SL dạng limit gắn sẵn. SL được sửa tại chỗ; sửa không được thì hủy và đặt lệnh `tpslOrder` mới.
- **OKX v5:** lệnh `post_only` kèm `attachAlgoOrds`. SL được sửa qua `amend-algos`; sửa không được thì hủy và đặt lệnh conditional mới.
- **Khớp một phần:** sàn chỉ kích hoạt TP/SL khi lệnh khớp toàn bộ. Sau `LIVE_PARTIAL_FILL_MAX_SECONDS` (60 giây), bot hủy phần còn lại rồi đặt SL cho phần đã khớp; không đặt được thì bán ngay.
- **CANARY:** ≤ `LIVE_CANARY_MAX_ORDER_USD` ($15) mỗi lệnh, ≤ `LIVE_CANARY_MAX_ORDERS_PER_DAY` (5) lệnh/ngày.
- Vị thế live được ghi vào portfolio `LIVE_<ACCOUNT_GROUP>`, để mọi giới hạn rủi ro áp dụng giống paper.
- Sổ lệnh `exchange_orders` dùng chung cho paper và live.

Hướng dẫn bật live: [16_live_trading_setup.md](16_live_trading_setup.md).

---

## 7. Kill switch (`src/modules/risk/kill_switch.py`)

1. Bật khóa kill switch (lưu bền, giữ tới khi gõ `/cb reset`), cộng khóa circuit breaker và khóa bão 24 giờ.
2. Rút mọi lệnh vào đang treo (paper và live), hủy mọi kế hoạch `WAITING_ENTRY`.
3. Đóng mọi vị thế paper theo giá gần nhất, **ghi đúng lãi/lỗ**.
4. Ở chế độ live: với mỗi tài khoản Bybit/OKX đã bật live, hủy mọi lệnh (kể cả TP/SL) rồi bán market toàn bộ, **trừ stablecoin và `KILL_SWITCH_PROTECTED_ASSETS`**.
5. Gửi Telegram. Nếu lưu trạng thái khóa thất bại, kill switch vẫn chạy hết các bước.

---

## 8. Đối soát live (`src/modules/execution/reconciliation.py`)

Chạy mỗi 30 giây khi ở chế độ live:
- **Lệnh vào trên sổ mà sàn không còn biết:** đánh dấu và tạm dừng coin đó.
- **Số coin của vị thế trên sổ lệch > 2% so với tổng số dư trên sàn:** tạm dừng coin đó, báo Telegram.

Coin bị tạm dừng không được mở lệnh mới cho tới khi gõ `/cb reset`. Coin trong `KILL_SWITCH_PROTECTED_ASSETS` được bỏ qua khi đối soát.

---

## 9. Dữ liệu đầu vào cho rủi ro

| Dữ liệu | Nguồn | Dùng cho |
|---|---|---|
| Lịch tin vĩ mô | Feed tuần của ForexFactory | Ngày có tin, khóa ±2h, chiến lược MACRO_NEWS |
| Số thực tế tin vĩ mô | BLS / BEA / Fed (docs 14) | Chế độ số liệu lệch mạnh hay sát dự báo của MACRO_NEWS |
| Giá, nến 1h / 1m / 1s, spread | Binance public API | Kiểm tra lệnh, biến động BTC, phát hiện chạm giá |
| ETF / tin tức / on-chain | SoSoValue / RSS / Etherscan + mempool (docs 15) | Bối cảnh kế hoạch, dự báo trên dashboard |

Dữ liệu mẫu cũ còn sót trong DB bị loại khỏi mọi quyết định (`real_feed_filter`).

---

## 10. Chưa làm

- **Đợt C, margin cho Short live** (Bybit spot margin). Hiện lệnh Short chỉ chạy paper.
- Các hành vi khớp một phần của sàn cần kiểm chứng trên testnet/demo trước khi tăng vốn (docs 16, mục 6).
