# DOCUMENT 10: TESTING & VALIDATION STRATEGY
## System: AI Trading Intelligence & Automated Trading Platform

---

## 1. NGUYÊN TẮC KIỂM THỬ HỆ THỐNG GIAO DỊCH (TESTING MANIFESTO)

Đối với hệ thống giao dịch tài chính, **lỗi trong mã nguồn đồng nghĩa với mất tiền thật**. Do đó:
1. **Zero-Tolerance for Uncovered Risk Logic:** Module Quản lý Rủi ro (`RiskEngine`) và Khớp lệnh (`ExecutionEngine`) phải đạt độ bao phủ kiểm thử (Test Coverage) tối thiểu **$90\%$**.
2. **Không Kiểm thử Backtest dựa trên dữ liệu tương lai (No Data Leakage):** Nghiêm cấm mọi hành vi rò rỉ dữ liệu (Look-ahead bias) trong quá trình huấn luyện và đánh giá mô hình.
3. **Mọi Thay đổi Đều Phải Chạy Qua Test Suite Tự động:** Tuân thủ nguyên tắc dự án trong [AGENTS.md](file:///Users/alex/Documents/trading_warning/AGENTS.md): Mỗi module/tính năng phải có script kiểm thử tự động lưu tại `scripts/`.

---

## 2. CÁC TẦNG KIỂM THỬ HỆ THỐNG (TESTING PYRAMID)

```
                       ┌─────────────────────────┐
                       │   Failure Recovery &    │
                       │    Chaos Testing (5%)   │
                       ├─────────────────────────┤
                       │  Paper Trading Testing  │
                       │     (Forward 15%)       │
                       ├─────────────────────────┤
                       │  Backtesting & Walk-    │
                       │   Forward Testing (20%) │
                       ├─────────────────────────┤
                       │  Integration & Contract │
                       │      Testing (30%)      │
                       ├─────────────────────────┤
                       │   Unit Testing (30%)    │
                       │  (Pure Logic & Risk)    │
                       └─────────────────────────┘
```

---

## 3. CHI TIẾT CÁC PHƯƠNG PHÁP KIỂM THỬ

### 3.1. Unit Testing (Kiểm thử Đơn vị)
- **Công cụ:** `pytest`, `pytest-asyncio`, `pytest-mock`, `pytest-cov`.
- **Trọng tâm kiểm thử:**
  - Logic tính toán kích thước vị thế theo rủi ro (Position Sizing).
  - Từng chốt chặn của `PreTradeRiskEngine` (thử nghiệm các tình huống vi phạm: vượt quá max drawdown, vi phạm max daily loss, thiếu Stop Loss, spread quá rộng).
  - Trình phân giải và khử trùng lặp tin tức (Deduplication Logic).
  - Trình sinh mã định danh tất định `clientOrderId`.
  - **Cơ chế Xoay Vòng Khóa API LLM (Key Rotation Pool):** Giả lập mock HTTP 429 và kiểm tra tự động chuyển key tiếp theo mượt mà không gây lỗi phân tích.
  - **Radar An Toàn Meme Anti-Rug:** Kiểm tra 5 chốt (LP lock, Mint/Freeze authority, Tax $\le 1\%$, Top 10 holders $\le 25\%$) từ chối các token rủi ro.
  - **Logic Thu Hồi Vốn Gốc Thần Tốc & Moonbag:** Kiểm tra lệnh bán tự động rút đúng 100% vốn ban đầu khi giá chạm ngưỡng lợi nhuận mục tiêu.

### 3.2. Integration & Contract Testing (Kiểm thử Tích hợp)
- **Công cụ:** `testcontainers-python` (khởi chạy PostgreSQL và Redis thực trong Docker tạm thời khi chạy test).
- **Trọng tâm kiểm thử:**
  - Kiểm tra các câu truy vấn TimescaleDB nến OHLCV và tính năng nén dữ liệu.
  - Kiểm tra tìm kiếm độ tương đồng vector trong pgvector bằng index HNSW.
  - Kiểm tra tính toàn vẹn khóa ngoại và ràng buộc duy nhất của sổ lệnh.
  - Contract Testing: Kiểm tra tính tương thích giữa Schema dữ liệu của sàn (Binance API responses) với các Pydantic model nội bộ.

### 3.3. Phương pháp Kiểm thử Định lượng & Backtesting (Quant Validation)
Áp dụng các kỹ thuật tiên tiến nhất để tránh đánh giá sai hiệu quả chiến lược:
1. **Purged & Embargoed Cross-Validation:** Gạt bỏ các mẫu huấn luyện liền kề trước và sau điểm kiểm tra để loại trừ hoàn toàn hiện tượng tự tương quan chuỗi thời gian (Serial Correlation).
2. **Walk-Forward Analysis (WFA):** Huấn luyện mô hình trên cửa sổ thời gian quá khứ (ví dụ: 6 tháng) và kiểm thử trên tháng tiếp theo (Out-of-sample). Lặp lại quy trình cuộn tới hiện tại để đánh giá độ bền vững.
3. **Mô phỏng Chi phí Thực tế (Friction Modeling):** Mọi lệnh trong backtest đều bị trừ:
   - Phí sàn: $0.1\%$ cho mỗi lượt mua/bán.
   - Trượt giá (Slippage): $0.05\% - 0.1\%$ tùy theo độ biến động của nến.

### 3.4. Paper Trading Verification (Kiểm thử Giao dịch Giả lập Thời gian Thực)
- Trước khi cho phép giao dịch tiền thật, mọi chiến lược phải trải qua tối thiểu **14 ngày chạy Paper Trading liên tục** trên thị trường thực.
- Tiêu chí đạt chuẩn Paper Trading:
  - Tỷ lệ khớp lệnh thành công $\ge 98\%$.
  - Không có bất kỳ lệnh nào vi phạm quy tắc quản trị rủi ro.
  - Sai lệch giữa giá dự kiến và giá khớp giả lập nằm trong giới hạn cho phép ($< 0.1\%$).

### 3.5. Kiểm thử Tải & Hiệu năng (Load & Stress Testing)
- **Công cụ:** `Locust` hoặc script Python AsyncIO sinh tải giả lập.
- **Kịch bản kiểm thử:**
  - Bắn liên tục $2,000\text{ ticks/giây}$ vào Redis Streams.
  - Giả lập gửi 100 tín hiệu giao dịch đồng thời vào Risk Engine.
  - Đo lường độ trễ: Đảm bảo thời gian kiểm tra rủi ro luôn duy trì $\le 10\text{ ms}$ ở phân vị 99th percentile.

### 3.6. Kiểm thử Phục hồi Thảm họa & Sự cố Mạng (Chaos & Failure Recovery Testing)
- **Kịch bản 1: Mất kết nối WebSocket sàn.** Hệ thống phải tự động phát hiện mất heartbeat trong vòng 5 giây và tiến hành kết nối lại với thuật toán Exponential Backoff.
- **Kịch bản 2: Server bị Crash đột ngột khi đang có vị thế mở.**
  - Khi server khởi động lại: Khởi chạy `ReconciliationWorker` ngay lập tức để nạp lại toàn bộ vị thế mở từ sàn và đồng bộ lại với database.
- **Kịch bản 3: Sàn từ chối lệnh Stop Loss.** Lệnh mở vị thế phải được hủy ngay lập tức và phát chuông báo động cấp độ CRITICAL.

---

## 4. TỔ CHỨC TEST SCRIPTS THEO NGUYÊN TẮC DỰ ÁN

Toàn bộ test scripts thực thi độc lập được lưu trong thư mục `scripts/`:
- `scripts/test_project_setup.sh`: Kiểm tra cấu trúc khởi tạo dự án.
- `scripts/test_infrastructure.sh`: Kiểm tra kết nối PostgreSQL, TimescaleDB, pgvector và Redis.
- `scripts/test_risk_engine.sh`: Chạy toàn bộ test suite kiểm tra rủi ro và Kill Switch.
- `scripts/test_paper_trading.sh`: Chạy kịch bản khớp lệnh giả lập và đối soát.
- `scripts/run_all_tests.sh`: Script tổng hợp chạy toàn bộ test suite trước khi build hoặc deploy.
