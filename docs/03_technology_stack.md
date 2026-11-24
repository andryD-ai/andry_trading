# DOCUMENT 3: TECHNOLOGY STACK EVALUATION & SELECTION
## System: AI Trading Intelligence & Automated Trading Platform

---

## 1. TỔNG QUAN CHIẾN LƯỢC CÔNG NGHỆ

Hệ thống được thiết kế theo nguyên tắc: **Độ tin cậy cao, chi phí tối ưu, khả năng tích hợp thư viện Quant/AI mạnh mẽ nhất, và loại bỏ sự phức tạp vận hành không cần thiết (Operational Simplicity).**

---

## 2. BẢNG SO SÁNH & ĐỀ XUẤT CÔNG NGHỆ

### 2.1. Backend Framework & Ngôn ngữ Lập trình

| Công nghệ | Điểm mạnh | Hạn chế | Quyết định |
| :--- | :--- | :--- | :--- |
| **Python 3.12+ (FastAPI + AsyncIO + uv)** | - Hệ sinh thái Quant/ML/LLM phong phú nhất thế giới (Polars, NumPy, Scikit-Learn, LightGBM, PyTorch, LiteLLM).<br>- `AsyncIO` xử lý hàng chục nghìn WebSocket connections đồng thời.<br>- `uv` quản lý dependencies và venv với tốc độ cực nhanh (Rust-based). | - Tốc độ CPU-bound chậm hơn Go/Rust (được bù đắp bằng việc dùng thư viện C/Rust core như Polars/NumPy). | **CHỌN LÀM NỀN TẢNG CHÍNH** cho toàn bộ backend, ingestion, quant, AI, và API. |
| **Go (Golang)** | - Hiệu năng xử lý concurrency tuyệt vời, tiêu thụ RAM cực thấp, biên dịch nhị phân duy nhất. | - Hệ sinh thái ML/Data Science rất yếu; việc tích hợp các mô hình AI hoặc xử lý ma trận chuỗi thời gian phức tạp. | *Phương án dự phòng:* Cân nhắc viết lại Execution Worker bằng Go trong tương lai nếu cần giao dịch HFT microsecond. |
| **Rust** | - Độ trễ cực thấp (Sub-millisecond), an toàn bộ nhớ tuyệt đối. | - Thời gian phát triển lâu (High development cost), khó bảo trì cho team nhỏ trong giai đoạn R&D. | *Không chọn cho MVP.* |

### 2.2. Frontend & Giao diện Bảng điều khiển (Dashboard)

| Công nghệ | Điểm mạnh | Hạn chế | Quyết định |
| :--- | :--- | :--- | :--- |
| **Next.js 14+ (React, TypeScript, TailwindCSS, Shadcn UI)** | - Hỗ trợ Server-Side Rendering (SSR) & Server Components.<br>- Tích hợp mượt mà với **TradingView Lightweight Charts**.<br>- Hệ sinh thái component UI chất lượng cao (Shadcn UI, Lucide Icons, Recharts). | - Cần cấu hình WebSocket client cẩn thận để tránh re-render thừa. | **CHỌN LÀM GIAO DIỆN CHÍNH** cho Web Dashboard. |
| **Vite + React SPA** | - Nhẹ nhàng, đơn giản, build nhanh. | - Thiếu routing mạnh mẽ và các tối ưu backend-for-frontend tích hợp sẵn như Next.js. | *Phương án thay thế nếu không cần SSR.* |

### 2.3. Cơ sở Dữ liệu & Lưu trữ (Data Persistence)

Một quyết định kiến trúc mang tính đột phá của hệ thống là **Hội tụ Dữ liệu vào PostgreSQL 16**:

```
                 ┌────────────────────────────────────────────────────────┐
                 │       POSTGRESQL 16 ENTERPRISE MULTI-ENGINE            │
                 ├────────────────────────────────────────────────────────┤
                 │ 1. Core Engine: Relational (Users, Portfolios, Orders) │
                 │ 2. TimescaleDB Extension: Hypertable (OHLCV, Trades)   │
                 │ 3. pgvector Extension: Vector Store (News Embeddings)  │
                 └────────────────────────────────────────────────────────┘
```

| Loại dữ liệu | Công nghệ được chọn | Lý do lựa chọn & So sánh |
| :--- | :--- | :--- |
| **Relational Data** (Tài khoản, Lệnh, Vị thế, Audit Log) | **PostgreSQL 16** | Chuẩn ACID tuyệt đối, hỗ trợ Transactional Locking, JSONB linh hoạt, bảo đảm an toàn dữ liệu giao dịch. |
| **Time-series Data** (Nến OHLCV, Orderbook, Trades) | **TimescaleDB Extension** (chạy trực tiếp trên PostgreSQL) | Thay vì phải vận hành thêm ClickHouse hay InfluxDB riêng biệt, TimescaleDB cho phép JOIN trực tiếp giữa bảng nến và bảng lệnh/danh mục; nén dữ liệu chuỗi thời gian lên đến $90\%$, tự động quản lý phân vùng thời gian (Hypertables). |
| **Vector Embeddings** (Tin tức, Semantic Search) | **pgvector Extension** | Loại bỏ hoàn toàn chi phí đắt đỏ của các dịch vụ SaaS như Pinecone/Qdrant/Weaviate; tìm kiếm vector lân cận trực tiếp trong câu lệnh SQL với index HNSW hoặc IVFFlat. |
| **In-Memory Cache & Pub/Sub** (Tick cache, Heartbeat) | **Redis 7 (Redis Streams + Memory Cache)** | Độ trễ dưới 1 mili-giây, hỗ trợ cấu trúc dữ liệu phong phú (Hashes, Sorted Sets), làm hàng đợi thông điệp nhẹ (Streams) giữa Ingestion và Quant Engine. |

### 2.4. Trình Điều phối & Tác vụ Định kỳ (Scheduler & Workflow)
- **Công nghệ chọn:** **APScheduler (Advanced Python Scheduler)** kết hợp **FastAPI BackgroundTasks** và **Redis-based Locks**.
- **Lý do:** Đối với giai đoạn MVP và Medium Production, việc triển khai Celery/RabbitMQ hoặc Temporal quá cồng kềnh. APScheduler cung cấp Cron triggers, Interval triggers chính xác theo mili-giây, lưu job state trực tiếp trên PostgreSQL.

### 2.5. AI, Machine Learning & Quantitative Libraries
- **Feature Engineering & Data Processing:** **Polars** (nhanh hơn Pandas từ 10 - 50 lần nhờ engine Rust song song đa luồng), kết hợp **NumPy** và **TA-Lib / pandas-ta**.
- **Statistical & ML Models:** **LightGBM** và **Scikit-Learn**. LightGBM tiêu thụ ít RAM, huấn luyện siêu tốc trên dữ liệu dạng bảng (tabular/time-series data), chống overfit tốt hơn Deep Learning trên chuỗi giá ngắn.
- **Local Embeddings & Small Language Models (SLM):** `sentence-transformers` với model `BAAI/bge-small-en-v1.5` (chạy trên CPU cực nhanh, độ chính xác cao) phục vụ chống trùng lặp tin tức.

### 2.6. Nhà cung cấp LLM (LLM Provider & Abstraction)
- **Công nghệ trừu tượng:** **LiteLLM** (Python SDK) kết hợp **Custom API Key Rotation Pool**.
- **Lý do & Chiến lược Lựa chọn Nhà cung cấp:**
  1. **Nhà cung cấp Chính (Giai đoạn Đầu & Mặc định):** **Google Gemini 1.5 Flash**
     - *Ưu điểm vượt trội:* Cửa sổ ngữ cảnh khổng lồ (1M+ tokens), chi phí rẻ nhất thị trường (\$0.075 / 1M input tokens), tốc độ phản hồi mili-giây, khả năng xuất định dạng JSON có cấu trúc (Strict JSON Schema) cực kỳ ổn định.
     - *Cơ chế Xoay Vòng Khóa API (API Key Rotation & Failover Pool):*
       - Hệ thống hỗ trợ nạp một danh sách các API Keys (`GEMINI_API_KEYS=["key_1", "key_2", "key_3", ...]`) qua file cấu hình hoặc bảng DB.
       - Áp dụng thuật toán **Round-Robin** phân phối đều tải giữa các keys.
       - Khi một key gặp sự cố (HTTP 429 Quota/Rate Limit, HTTP 403 Expired, hoặc 5xx), hệ thống **tự động chuyển ngay sang Key kế tiếp (Seamless Failover)** trong danh sách, đưa key lỗi vào hàng chờ hồi phục (Cooldown 60s) mà không làm gián đoạn tiến trình phân tích.
  2. **Phương án Mở rộng Chi phí Siêu Rẻ (Next Phase Roadmap):**
     - **DeepSeek API (DeepSeek-V3 / DeepSeek-R1):** Tích hợp nhanh qua chuẩn OpenAI-compatible của LiteLLM khi cần năng lực lập luận toán học / tài chính chuyên sâu với mức giá cực cạnh tranh.
     - **Self-Hosted LLM trên GPU Vast.ai / RunPod:** Thuê GPU spot giá rẻ (RTX 3090 / 4090 khoảng \$0.15 - \$0.25/giờ trên Vast.ai) chạy **vLLM** hoặc **Ollama** phục vụ các mô hình mã nguồn mở (DeepSeek-R1-Distill-Qwen-14B, Llama 3.3). Phương án này giúp cố định trần chi phí hàng tháng khi quy mô tài sản theo dõi mở rộng lên hàng trăm coin mà không lo hóa đơn API tăng theo số lượng token.

### 2.7. Quan sát Hệ thống & Giám sát (Observability & Monitoring)
- **Metrics Collection:** **Prometheus** kết hợp thư viện `prometheus-fastapi-instrumentator`.
- **Visualization:** **Grafana** (Dashboard theo dõi System Latency, Ingestion Rate, Order Execution Errors, LLM Token Spends).
- **Structured Logging:** **structlog** xuất định dạng JSON (Correlation ID xuyên suốt từ lúc nhận tin/tick đến khi khớp lệnh).

---

## 3. BẢNG TỔNG HỢP TECH STACK ĐƯỢC PHÊ DUYỆT

```
┌───────────────────────┬─────────────────────────────────────────────────────┐
│ Tầng Hệ Thống         │ Công Nghệ Chính Thức                                │
├───────────────────────┼─────────────────────────────────────────────────────┤
│ Ngôn ngữ Backend      │ Python 3.12+ (Package manager: uv)                  │
│ Web Framework         │ FastAPI (Uvicorn / uvloop)                          │
│ Kênh Vận Hành Chính   │ Telegram Bot (python-telegram-bot / Telethon)       │
│                       │ (Tín hiệu, duyệt lệnh, warning bão/cá mập, lệnh tắt)│
│ Bảng Quản Trị Cấu Hình│ Next.js 14+ (TypeScript, TailwindCSS, Shadcn UI)    │
│ Xác Thực & Bảo Mật    │ JWT (python-jose), Argon2id/Bcrypt, TOTP 2FA (pyotp)│
│ Biểu đồ Tài chính     │ TradingView Lightweight Charts (Canvas-based)       │
│ Cơ sở Dữ liệu Chính   │ PostgreSQL 16 (TimescaleDB + pgvector)              │
│ Cache & Event Bus     │ Redis 7 (Redis Streams, Pub/Sub, Memory Cache)      │
│ Thư viện Quant/Data   │ Polars, NumPy, pandas-ta, SciPy                     │
│ Thư viện ML           │ LightGBM, Scikit-learn                              │
│ Cổng Tích hợp LLM     │ LiteLLM + Key Rotation Pool (Gemini, DeepSeek, Vast)│
│ Quản lý Tác vụ        │ APScheduler + AsyncIO Event Loop                    │
│ Hạ tầng Đóng gói      │ Docker, Docker Compose (Multi-stage build)          │
│ Giám sát & Logs       │ Prometheus, Grafana, structlog (JSON Logging)       │
└───────────────────────┴─────────────────────────────────────────────────────┘
```
