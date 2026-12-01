# 04. Quy Tắc Vào Lệnh Khi Có Tin Vĩ Mô & Biến Động Mạnh

Hệ thống tách riêng **2 lớp xử lý** khi thị trường có tin lớn (`FOMC`, `CPI`, `NFP`, `INTEREST RATE`, `POWELL`, `FED`) hoặc BTC giật mạnh: **Lớp khiên chắn Swing** và **Chiến lược đánh Breakout sau tin**.

---

## 1. Lớp khiên chắn cho lệnh Swing (`MacroVolatilitySensor`)

Được kiểm tra trong `src/modules/risk/macro_sensor.py`:

### 1.1. Khóa bão thị trường (`Storm Lockout`)
- **Cửa sổ tin vĩ mô (`HIGH_IMPACT_MACRO_NEWS`):** Khi có tin USD mức `HIGH` trong cửa sổ **`±2.0 giờ`** quanh giờ công bố → bật khóa bão.
- **Sập nhanh BTC (`BTC_FLASH_CRASH`):** Nếu BTC giảm **`>= 3.0%`** tính từ đỉnh 60 phút gần nhất → khóa bão **`2 giờ`**.

### 1.2. Chế độ thị trường (`evaluate_market_regime_limits`)
| Trạng thái | Điều kiện | Hành động với lệnh Swing |
|---|---|---|
| **`HIGH_VOLATILITY`** | Đang trong `Storm Lockout` hoặc biên độ 1h BTC vượt ngưỡng | **Ngưng mở lệnh mới** (`allow_new_entries = False`); lệnh cũ đang mở vẫn giữ & quản lý bình thường |
| **`NEWS_DAY`** | Ngày có tin vĩ mô mức `HIGH` (ngoài cửa sổ khóa bão) | Giảm `risk_per_trade_pct` xuống **`RISK_PER_TRADE_PCT_VOLATILE`**; giảm trần SL danh mục xuống **`MAX_PORTFOLIO_SL_RISK_PCT_VOLATILE`**; siết số slot tối đa xuống **`MAX_OPEN_POSITIONS_NEWS_DAY`**; tắt slot phụ Elite; nâng điểm an toàn tối thiểu lên **`NEWS_DAY_MIN_SAFETY_SCORE` (`72.0`)**; tắt hoàn toàn `MEMECOIN` |
| **`NORMAL`** | Thị trường bình thường | Chạy theo bộ thông số tiêu chuẩn |

---

## 2. Chiến lược đánh sau tin vĩ mô (`MacroNewsTrader`)

Được triển khai trong `src/modules/strategies/macro_news.py`. Bot **không đoán mò trước giờ ra tin**, chỉ đánh **sau khi số liệu chính thức được công bố**:

1. **Chờ hình thành vùng giá tin (`News Range`):**
   - **`STRONG` (số liệu thực tế lệch rõ so với dự báo):** Dùng vùng giá **`1` phút** đầu (`strong_wait`), cần nến `1m` đóng cửa phá vỡ `r_high` hoặc `r_low` tối thiểu `strong_break_pct`, dùng **100% size ngân sách tin**. Bắt buộc hướng giá phá vỡ phải **đồng thuận** với hướng bất ngờ của số liệu (`data_direction == direction`; nếu ngược pha thì bỏ qua).
   - **`WEAK` (số liệu khớp dự báo hoặc chưa có số liệu):** Chờ vùng **`3` phút** (`wait`), cần nến `1m` đóng phá vỡ `break_pct`, và tự động giảm size theo `weak_size_factor`.
2. **Cách đặt Entry / SL / TP:**
   - **Entry (Limit Maker):** Treo lệnh ngay tại **mép vùng vừa bị phá vỡ** (`r_high` cho Long / `r_low` cho Short), chờ giá test lại mép vùng để khớp với phí Maker.
   - **Stop Loss:** Đặt tại **giữa vùng tin** (`mid = (r_high + r_low) / 2`).
   - **Take Profit:** `TP1 = 1R`, `TP2 = tp_r × R`.
3. **Time Stop (`MACRO_NEWS_TIME_STOP`):**
   - Sau **`60` phút** (`MACRO_NEWS_TIME_STOP_MINUTES`) kể từ khi khớp lệnh, nếu giá không chạy đúng kỳ vọng tin thì **tự động đóng lệnh**, không giữ qua nhịp tin.
