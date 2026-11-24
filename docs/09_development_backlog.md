# DOCUMENT 9: DEVELOPMENT BACKLOG (EPICS, STORIES & TASKS)
## System: AI Trading Intelligence & Automated Trading Platform

---

## 1. TỔNG QUAN PHÂN RÃ HẠNG MỤC CÔNG VIỆC

Toàn bộ hệ thống được chia thành 8 Epics lớn, mỗi Epic chứa các Features, User Stories, và Technical Tasks được gán mức độ ưu tiên (Priority: P0 - Bắt buộc, P1 - Quan trọng, P2 - Nâng cao) cùng sự phụ thuộc (Dependencies).

---

## 2. CHI TIẾT CÁC EPICS VÀ TECHNICAL TASKS

### EPIC 1: Hạ tầng & Pipeline Dữ liệu Thị trường (Priority: P0)
- **Feature 1.1: Database & Cache Infrastructure**
  - **Task 1.1.1 (P0):** Viết file `docker-compose.yml` khởi chạy PostgreSQL 16 tích hợp sẵn TimescaleDB và pgvector + Redis 7. *(Deps: None)*
  - **Task 1.1.2 (P0):** Thiết lập cấu hình Alembic và viết Migration scripts khởi tạo các bảng: `instruments`, `market_candles`, `portfolios`, `positions`, `orders`. *(Deps: 1.1.1)*
- **Feature 1.2: Market Data Adapter (Binance Spot)**
  - **Task 1.2.1 (P0):** Triển khai `BaseMarketFeedAdapter` trừu tượng. *(Deps: None)*
  - **Task 1.2.2 (P0):** Triển khai `BinanceSpotMarketAdapter` kết nối WebSocket stream nến 1m, 5m, 1h có tự động kết nối lại (Auto-reconnect). *(Deps: 1.2.1)*
  - **Task 1.2.3 (P0):** Xây dựng Worker lưu trữ nến vào TimescaleDB Hypertable sử dụng cơ chế ghi theo lô (Batch Upsert). *(Deps: 1.1.2, 1.2.2)*

---

### EPIC 2: Tình báo Tin tức, Vĩ mô & Mạng Xã hội (Priority: P1)
- **Feature 2.1: News Ingestion & Deduplication**
  - **Task 2.1.1 (P1):** Triển khai RSS Feed Scraper lấy tin từ CoinDesk, Cointelegraph. *(Deps: 1.1.2)*
  - **Task 2.1.2 (P1):** Tích hợp model `BGE-small-en-v1.5` trên CPU tính toán vector embeddings cho tiêu đề và nội dung tóm tắt. *(Deps: 2.1.1)*
  - **Task 2.1.3 (P1):** Triển khai hàm truy vấn pgvector HNSW để loại bỏ các tin có Cosine Similarity $\ge 0.85$. *(Deps: 2.1.2)*
- **Feature 2.2: Macro Economic Calendar**
  - **Task 2.2.1 (P1):** Xây dựng parser lịch kinh tế vĩ mô Forex Factory (lấy CPI, FOMC, NFP, GDP). *(Deps: 1.1.2)*
  - **Task 2.2.2 (P1):** Xây dựng Event Trigger kích hoạt cảnh báo khi số liệu Actual sai lệch lớn so với Forecast. *(Deps: 2.2.1)*
- **Feature 2.3: Telegram Intelligence Listener**
  - **Task 2.3.1 (P2):** Tích hợp thư viện Telethon lắng nghe tin nhắn từ các channel công khai cấu hình trước. *(Deps: 1.1.2)*

---

### EPIC 3: Feature Engineering & Machine Learning Định lượng (Priority: P1)
- **Feature 3.1: Data Preprocessing & Stationary Transformation**
  - **Task 3.1.1 (P1):** Triển khai thuật toán Vi phân Bậc phân số (Fractional Differentiation) kiểm định ADF Test bằng Polars. *(Deps: 1.2.3)*
  - **Task 3.1.2 (P1):** Tính toán các đặc trưng động lượng & biến động: ATR, RSI, Bollinger Bands, Orderbook Depth Imbalance. *(Deps: 1.2.3)*
- **Feature 3.2: Labeling & ML Classification**
  - **Task 3.2.1 (P1):** Xây dựng thuật toán gán nhãn Triple-Barrier Method với rào cản động tính theo ATR. *(Deps: 3.1.2)*
  - **Task 3.2.2 (P1):** Triển khai quy trình Purged & Embargoed K-Fold Cross Validation. *(Deps: 3.2.1)*
  - **Task 3.2.3 (P1):** Huấn luyện mô hình LightGBM phân loại hướng giá và hiệu chuẩn xác suất (Isotonic Calibration). *(Deps: 3.2.2)*

---

### EPIC 4: Tối ưu Hóa Token & LLM Scenario Synthesis (Priority: P1)
- **Feature 4.1: Context Compression & Token Optimizer**
  - **Task 4.1.1 (P1):** Xây dựng bộ lọc 4 tầng (Regex Filter -> Semantic Deduplication -> Rolling Context -> LLM Trigger). *(Deps: 2.1.3)*
  - **Task 4.1.2 (P1):** Tích hợp LiteLLM với Gemini 1.5 Flash xuất định dạng Structured Output JSON. *(Deps: None)*
  - **Task 4.1.3 (P1):** Triển khai module đo lường số token tiêu thụ và chi phí USD tích lũy theo từng tài sản. *(Deps: 4.1.2)*
  - **Task 4.1.4 (P1):** Xây dựng **API Key Rotation Pool** cho danh sách Gemini API Keys (tự động chuyển key khi dính 429/hết hạn), sẵn sàng kết nối DeepSeek API và Vast.ai self-hosted vLLM endpoint. *(Deps: 4.1.2)*

---

### EPIC 5: Deterministic Risk Management Engine (Priority: P0 - BẮT BUỘC)
- **Feature 5.1: Pre-Trade Risk Verification**
  - **Task 5.1.1 (P0):** Viết logic kiểm tra 7 chốt an toàn: Giới hạn vốn, tỷ trọng tài sản, số vị thế tối đa, lỗ trong ngày, drawdown từ đỉnh, spread filter, Stop Loss hợp lệ. *(Deps: 1.1.2)*
  - **Task 5.1.2 (P0):** Viết thuật toán tính toán kích thước vị thế (Position Sizing) dựa trên rủi ro cố định và khoảng cách SL. *(Deps: 5.1.1)*
- **Feature 5.2: Kill Switch & Emergency Freeze**
  - **Task 5.2.1 (P0):** Triển khai hàm `trigger_kill_switch()`: Đóng băng hệ thống, hủy toàn bộ lệnh chờ trong $\le 2\text{s}$, thanh lý vị thế về tiền mặt. *(Deps: 5.1.1)*
  - **Task 5.2.2 (P0):** Triển khai lệnh bảo mật Telegram `/kill_switch <TOKEN>`. *(Deps: 5.2.1)*

---

### EPIC 6: Execution Engine & Đối soát (Priority: P0)
- **Feature 6.1: Paper Trading Simulator**
  - **Task 6.1.1 (P0):** Xây dựng module khớp lệnh giả lập có tính phí Maker/Taker và mô phỏng trượt giá. *(Deps: 1.1.2, 5.1.1)*
  - **Task 6.1.2 (P0):** Tính toán PnL thực tế và cập nhật số dư portfolio. *(Deps: 6.1.1)*
- **Feature 6.2: Sàn Thật (Binance Spot Connector) & Bảo mật**
  - **Task 6.2.1 (P0):** Triển khai `BinanceSpotExecutionAdapter` ký HMAC-SHA256, sinh `clientOrderId` tất định. *(Deps: 1.1.2)*
  - **Task 6.2.2 (P0):** Quy trình đặt lệnh 2 bước: Đặt Stop Loss thành công trước khi gửi lệnh Entry. *(Deps: 6.2.1)*
  - **Task 6.2.3 (P0):** Triển khai `ReconciliationWorker` chạy mỗi 30s đối soát lệnh và số dư giữa sàn và DB nội bộ. *(Deps: 6.2.1)*

---

### EPIC 7: Kênh Tương Tác Telegram Primary & Authenticated Dashboard (Priority: P1)
- **Feature 7.1: FastAPI Backend Server & Security**
  - **Task 7.1.1 (P0):** Xây dựng REST API & WebSocket Server phục vụ dữ liệu nến, vị thế, lệnh và nhật ký rủi ro. *(Deps: 1.1.2)*
  - **Task 7.1.2 (P1):** Tích hợp xác thực tài khoản qua JWT, mã hóa Argon2id/Bcrypt, 2FA TOTP (Google Authenticator) và phân quyền RBAC (Admin, Operator, Viewer). *(Deps: 7.1.1)*
- **Feature 7.2: Next.js Authenticated Web Dashboard**
  - **Task 7.2.1 (P1):** Tích hợp TradingView Lightweight Charts hiển thị nến và các điểm Entry/SL/TP trực quan. *(Deps: 7.1.1)*
  - **Task 7.2.2 (P1):** Xây dựng giao diện đăng nhập bảo mật và bảng quản trị cấu hình: Bảng chỉnh sửa tham số `meme_configs`, bảng quản lý danh sách API Key xoay vòng, quản lý ví On-chain (`meme_wallets`), bảng Watchlist, nhật ký kiểm toán, widget chi phí LLM, và nút Kill Switch. *(Deps: 7.1.2, 7.2.1)*
- **Feature 7.3: Telegram Interactive Bot (Kênh Vận Hành Chính)**
  - **Task 7.3.1 (P0):** Xây dựng Telegram Bot tương tác 2 chiều: Nhận tín hiệu kèm nút bấm inline `[DUYỆT VÀO LỆNH]` và `[TỪ CHỐI]` (đếm ngược 10 phút), nhận cảnh báo lá chắn bão thị trường / cá mập xả, gửi thông báo khớp lệnh, và tiếp nhận các lệnh điều khiển từ xa bí mật (`/status`, `/positions`, `/kill_switch <TOKEN>`, `/meme_resume`). *(Deps: 7.1.1)*
  - **Task 7.3.2 (P1):** Xây dựng module quản lý Watchlist và truy vấn phân tích theo yêu cầu: Xử lý lệnh Telegram `/watch add/remove/list`, `/predict <SYMBOL>`, `/analyze <SYMBOL>`, tự động gọi pipeline sinh bản tin đề xuất phương án hai chiều (Cơ hội Bullish vs Rủi ro Bearish giảm giá kèm Invalidation level). *(Deps: 7.3.1, 4.1.2)*

---

### EPIC 8: DevOps, Kiểm thử & Quan sát Hệ thống (Priority: P1)
- **Feature 8.1: Observability & Logging**
  - **Task 8.1.1 (P1):** Cấu hình `structlog` ghi log JSON có `correlation_id` xuyên suốt các luồng xử lý. *(Deps: None)*
  - **Task 8.1.2 (P1):** Cấu hình Prometheus metrics và Grafana Dashboard giám sát hệ thống. *(Deps: 8.1.1)*
- **Feature 8.2: Automated Testing Suite**
  - **Task 8.2.1 (P0):** Viết bộ unit tests cho Risk Engine (Coverage $\ge 90\%$). *(Deps: 5.1.1)*
  - **Task 8.2.2 (P0):** Viết bộ integration test cho chu trình đặt lệnh giả lập và đối soát. *(Deps: 6.1.1)*

---

### EPIC 9: Phân Hệ Săn Alpha Meme Coin & Radar An Toàn On-Chain (Priority: P1)
- **Feature 9.1: Fandom NLP & Radar Anti-Rug**
  - **Task 9.1.1 (P1):** Xây dựng bộ quét trích xuất Contract Address (CA) từ các kênh Telegram alpha và cộng đồng X/Twitter, lọc bot spam. *(Deps: 2.1.1)*
  - **Task 9.1.2 (P1):** Tích hợp GoPlus & RugCheck API triển khai Radar kiểm tra 5 chốt an toàn: LP Burned/Locked, Mint/Freeze Authority, Tax $\le 1\%$, Top 10 Holders $\le 25\%$, chấm điểm an toàn $\ge 85/100$. *(Deps: 9.1.1)*
- **Feature 9.2: Lá Chắn Bão Thị Trường & Quản Trị Vốn Quick-Win**
  - **Task 9.2.1 (P0):** Xây dựng Macro Volatility Sensor kích hoạt cờ `is_market_warning_active = TRUE` tạm dừng tìm/vào kèo meme khi BTC giảm $\ge 3\%$ trong 60m hoặc trước/sau 2h tin vĩ mô đỏ (CPI, FOMC). *(Deps: 5.1.1)*
  - **Task 9.2.2 (P0):** Triển khai logic giới hạn vốn ví Meme On-chain độc lập (`meme_wallets`) và trần vé mỗi lệnh (\$30 - \$50) từ bảng `meme_configs`. *(Deps: 5.1.2)*
- **Feature 9.3: Rút 100% Gốc Thần Tốc, Thoát Lệnh Sớm & Bảo Vệ Moonbag**
  - **Task 9.3.1 (P0):** Triển khai tính năng tự động bán phần token tương ứng để thu hồi toàn bộ 100% vốn gốc ban đầu khi giá đạt mức lãi mục tiêu (+80%), chuyển trạng thái sang `MOONBAG_ACTIVE`. *(Deps: 9.2.2)*
  - **Task 9.3.2 (P1):** Xây dựng Live Tracker quét chu kỳ 2-5s phát hiện cộng đồng nguội lạnh / FUD để đề xuất thoát lệnh sớm trước khi dính SL cứng. *(Deps: 9.3.1)*
  - **Task 9.3.3 (P0):** Triển khai ma trận phản ứng khi cá mập xả hàng lớn ($> 3\%$ Pool) hoặc giá tụt dốc $> 15\%$ trong 1-3m: chốt 50% số hàng Moonbag còn lại hoặc xả sạch 100% bằng lệnh Market với Jito MEV priority fee. *(Deps: 9.3.1)*
