# DOCUMENT 8: IMPLEMENTATION ROADMAP (PHASE 0 TO PHASE 6)
## System: AI Trading Intelligence & Automated Trading Platform

---

## 1. TỔNG QUAN LỘ TRÌNH TRIỂN KHAI

Lộ trình được chia làm 7 giai đoạn nối tiếp nhau, đảm bảo mỗi giai đoạn đều tạo ra **Sản phẩm có thể kiểm thử (Testable Deliverable)** và có tiêu chí nghiệm thu rõ ràng trước khi chuyển sang giai đoạn tiếp theo.

```mermaid
gantt
    title Lộ trình Triển khai AI Trading Platform (Cập nhật Thực tế)
    dateFormat  YYYY-MM-DD
    section Đã hoàn thành (Done)
    Phase 0: Research & Foundation       :done, p0, 2026-11-24, 2d
    Phase 1: Market Feeds & L2 Depth     :done, p1, 2026-11-24, 2d
    Phase 2: Scrapers & 5-Day Retention  :done, p2, 2026-11-25, 2d
    Phase 3: AI Dual-Scenario & Planner  :done, p3, 2026-11-25, 2d
    Phase 5: Realtime Dashboard & Settings:done, p5, 2026-11-25, 2d
    Phase 5b: Meme Radar & Anti-Wick     :done, p5b, 2026-11-25, 2d
    section Đang triển khai / Kế tiếp
    Phase 4: Paper Trading & Risk Engine :active, p4, 2026-11-26, 7d
    Phase 6: Exchange Execution & Audit  :p6, after p4, 7d
```

---

## 2. CHI TIẾT TỪNG GIAI ĐOẠN

### Phase 0: Nghiên cứu Nền tảng & Khung Dự án (Tuần 1: Ngày 1 - 7)
- **Mục tiêu:** Thiết lập môi trường phát triển chuẩn, kho chứa mã nguồn, hệ thống CI/CD và cấu trúc cơ sở dữ liệu nền tảng.
- **Phạm vi (Scope):**
  - Cấu hình dự án bằng `uv`, cài đặt dependencies cốt lõi (`fastapi`, `polars`, `psycopg`, `pydantic`).
  - Thiết lập Docker Compose chạy PostgreSQL 16 tích hợp sẵn TimescaleDB và pgvector, cùng với Redis 7.
  - Viết script migration DB (Alembic) khởi tạo toàn bộ schema cơ bản theo Document 4.
- **Đầu ra (Deliverables):**
  - Docker Compose môi trường dev chạy ổn định.
  - Bộ scripts kiểm thử kết nối DB và Redis tự động (`scripts/test_infrastructure.sh`).
- **Tiêu chí Nghiệm thu (Acceptance Criteria):** Lệnh kiểm thử hạ tầng chạy qua $100\%$ không có lỗi kết nối.

---

### Phase 1: MVP Core - Thu thập Dữ liệu & Paper Trading Giả lập (Tuần 2 - 4: Ngày 8 - 25)
- **Mục tiêu:** Xây dựng luồng thu thập dữ liệu giá nến Binance Spot thời gian thực và mô phỏng giao dịch Paper Trading cơ bản.
- **Phạm vi (Scope):**
  - Triển khai `BinanceSpotMarketAdapter` qua WebSocket để nạp nến 1m, 5m, 1h của 5 cặp tiền lớn (BTC, ETH, SOL, BNB, XRP).
  - Triển khai `TimescaleDB Hypertable` lưu trữ và truy vấn nến.
  - Xây dựng chiến lược mẫu đơn giản (EMA 20/50 Crossover + ATR Trailing Stop).
  - Triển khai `DeterministicRiskEngine` kiểm tra số dư và Stop Loss.
  - Triển khai `PaperTradingSimulator` khớp lệnh nội bộ có trừ phí sàn và trượt giá.
- **Đầu ra (Deliverables):**
  - Hệ thống chạy ngầm thu thập nến liên tục không đứt đoạn.
  - Module Paper Trading tự động mở/đóng vị thế và tính PnL giả lập.
- **Tiêu chí Nghiệm thu:** Chạy liên tục 72 giờ không rò rỉ bộ nhớ, ghi nhận đầy đủ lịch sử khớp lệnh vào database.

---

### Phase 2: Market Intelligence & Tin tức Xã hội (Tuần 5 - 6: Ngày 26 - 40)
- **Mục tiêu:** Xây dựng hệ thống thu thập và tinh lọc tin tức, mạng xã hội và lịch kinh tế vĩ mô có tối ưu chi phí token.
- **Phạm vi (Scope):**
  - Crawler RSS tự động từ CoinDesk, Cointelegraph.
  - Scraper lịch kinh tế Forex Factory lưu trữ dữ liệu vĩ mô (CPI, FOMC, NFP).
  - Tích hợp `sentence-transformers` (BGE-small) trên CPU để tạo embeddings và khử trùng lặp tin tức.
  - Lắng nghe tin nhắn từ 3 kênh Telegram công khai bằng Telethon.
- **Đầu ra (Deliverables):**
  - CSDL tin tức sạch không bị trùng lặp nội dung.
  - Bảng cảnh báo tin tức có mức ảnh hưởng cao (High Impact News).
- **Tiêu chí Nghiệm thu:** Tỷ lệ phát hiện và lọc tin trùng lặp đạt $\ge 90\%$, không gọi LLM cho các tin rác.

---

### Phase 3: AI & Quant Models Phân tích Chuyên sâu (Tuần 7 - 8: Ngày 41 - 55)
- **Mục tiêu:** Huấn luyện mô hình học máy LightGBM và xây dựng kịch bản LLM có cấu trúc.
- **Phạm vi (Scope):**
  - Feature Engineering pipeline: Fractional differentiation, ATR volatility, Volume profile.
  - Gán nhãn dữ liệu bằng Triple-Barrier Method.
  - Huấn luyện LightGBM với Purged K-Fold Cross Validation.
  - Tích hợp LiteLLM với Gemini 1.5 Flash để tóm tắt kịch bản Bull/Bear có vùng Invalidation Price.
  - Xây dựng cơ chế Meta-Labeling kết hợp Quant Signal và LLM Scenario.
- **Đầu ra (Deliverables):**
  - Pipeline huấn luyện và suy luận mô hình tự động.
  - Báo cáo đánh giá mô hình (Backtest Report: Sharpe Ratio, Max Drawdown).
- **Tiêu chí Nghiệm thu:** Mô hình ML đạt Sharpe Ratio $> 1.2$ trong giai đoạn out-of-sample backtest; chi phí gọi LLM $< \$0.05$ / ngày.

---

### Phase 4: Tích hợp Giao dịch Thực tế & Bảo mật (Tuần 9 - 10: Ngày 56 - 70)
- **Mục tiêu:** Kết nối API thực tế của sàn giao dịch (Binance Spot Testnet & Live) kèm cơ chế bảo mật tối đa.
- **Phạm vi (Scope):**
  - Triển khai `BinanceSpotExecutionAdapter` (REST API ký HMAC-SHA256).
  - Mã hóa API Credentials bằng AES-256-GCM.
  - Kiểm tra bắt buộc: Không hỗ trợ quyền Rút tiền.
  - Triển khai cơ chế khớp lệnh 2 bước (Stop Loss xác nhận trước khi mở Entry).
  - Triển khai `ReconciliationWorker` quét và đối soát trạng thái mỗi 30s.
  - Triển khai nút **Kill Switch**.
- **Đầu ra (Deliverables):**
  - Khả năng đặt lệnh thật trên Binance Testnet/Live Spot.
  - Cơ chế Kill Switch được kiểm thử hủy lệnh $< 2\text{s}$.
- **Tiêu chí Nghiệm thu:** 100% lệnh khớp có Stop Loss trên sàn; Reconciliation phát hiện tức thì mọi sai lệch số dư.

---

### Phase 5: Tự động hóa Realtime, Telegram Primary & Web Dashboard Cấu Hình (Tuần 11 - 12: Ngày 71 - 85)
- **Mục tiêu:** Xây dựng Telegram Bot tương tác 2 chiều làm kênh vận hành chính và Next.js Web Dashboard quản trị cấu hình có bảo mật đăng nhập.
- **Phạm vi (Scope):**
  - **Telegram Bot (Kênh vận hành chính):** Gửi cảnh báo tức thời, phát tín hiệu kèm nút bấm Duyệt/Từ chối, thông báo khớp lệnh, nhận lệnh tắt `/kill_switch <TOKEN>`, `/status`, `/meme_resume`.
  - **Next.js Web Dashboard (Trung tâm quản trị cấu hình):** Xác thực tài khoản bằng JWT + Argon2, kích hoạt 2FA TOTP (Google Authenticator), phân quyền RBAC (Admin/Operator/Viewer).
  - Giao diện cấu hình trực quan: Bảng quản lý tham số rủi ro Meme (`meme_configs`), bảng nạp danh sách API Key xoay vòng LLM (Gemini, DeepSeek, Vast.ai), quản lý ví On-chain (`meme_wallets`), biểu đồ TradingView Lightweight Charts, và widget theo dõi chi phí LLM.
- **Đầu ra (Deliverables):**
  - Telegram Interactive Bot vận hành mượt mà thời gian thực.
  - Web Dashboard truy cập an toàn qua HTTPS/WSS có phân quyền đăng nhập.
- **Tiêu chí Nghiệm thu:** Telegram nhận cảnh báo trong $\le 1.5\text{s}$; Dashboard lưu cấu hình rủi ro có hiệu lực ngay lập tức.

---

### Phase 5b: Phân Hệ Săn Meme Coin & An Toàn On-Chain (Tuần 12 - 13)
- **Mục tiêu:** Mở rộng săn Alpha Meme theo thông tin fandom, lá chắn bão thị trường, và router swap DEX bảo vệ vốn.
- **Phạm vi (Scope):**
  - Tích hợp GoPlus & RugCheck API (Radar Anti-Rug 5 chốt).
  - Triển khai Lá chắn bão thị trường (`MARKET_VOLATILITY_WARNING`) tự động khóa khi BTC giảm $\ge 3\%$ trong 60m hoặc có tin vĩ mô.
  - Xây dựng cơ chế chốt tự động rút 100% gốc (TP1) và ma trận bảo vệ Moonbag khi cá mập xả hàng.
  - Kết nối DEX Router (Raydium / Pump.fun trên Solana với Jito MEV priority fee).
- **Đầu ra (Deliverables):**
  - Phân hệ Meme Coin hoàn chỉnh với cơ chế duyệt 2 lớp Human-In-The-Loop.
- **Tiêu chí Nghiệm thu:** 100% token được duyệt có điểm an toàn $\ge 85/100$; rút gốc tự động thành công khi đạt ngưỡng lãi mục tiêu.

---

### Phase 6: Tối ưu Hóa, Kiểm thử Tải & Vận hành Mở rộng (Tuần 13 - 14: Ngày 86 - 100)
- **Mục tiêu:** Tối ưu hóa hiệu năng, stress test, kiểm thử phục hồi thảm họa và đóng gói tài liệu bàn giao.
- **Phạm vi (Scope):**
  - Chạy Stress Test tải nặng: Giả lập 1,000 tick/giây và 500 tin tức đồng thời.
  - Kiểm thử Failure Recovery: Đột ngột tắt nguồn server và kiểm tra tính toàn vẹn trạng thái khi bật lại.
  - Cấu hình Prometheus & Grafana dashboard cảnh báo qua Telegram khi server quá tải.
  - Viết tài liệu hướng dẫn vận hành (Runbook) và bàn giao cho đội ngũ kỹ thuật.
- **Đầu ra (Deliverables):**
  - Hệ thống sẵn sàng vận hành sản xuất (Production-Ready).
  - Bộ tài liệu vận hành và xử lý sự cố hoàn chỉnh.
- **Tiêu chí Nghiệm thu:** Hệ thống khôi phục trạng thái hoàn toàn trong vòng 30 giây sau khi restart đột ngột mà không mất dữ liệu vị thế.
