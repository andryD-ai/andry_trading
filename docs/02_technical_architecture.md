# DOCUMENT 2: TECHNICAL ARCHITECTURE SPECIFICATION
## System: AI Trading Intelligence & Automated Trading Platform

---

## 1. TỔNG QUAN KIẾN TRÚC HỆ THỐNG

Hệ thống được thiết kế theo phong cách **Modular Monolith** kết hợp **Event-Driven Architecture (EDA)** cho giai đoạn MVP và Foundation, đồng thời tuân thủ các nguyên lý của **Clean Architecture** và **Domain-Driven Design (DDD)**. 

### 1.1. Lý do Lựa chọn Modular Monolith thay vì Microservices giai đoạn đầu:
1. **Tránh Distributed System Complexity:** Loại bỏ độ trễ mạng liên dịch vụ, chi phí quản lý Kubernetes/Service Mesh phức tạp, và vấn đề phân tán dữ liệu phân tán (Distributed Transactions / 2-phase commit).
2. **Hiệu năng & Độ trễ Thấp:** Các module giao tiếp trực tiếp trong cùng một tiến trình (In-process memory bus hoặc Redis Streams tốc độ cao), đảm bảo độ trễ kiểm tra rủi ro $< 10\text{ ms}$.
3. **Lộ trình Tách Dịch vụ Tự nhiên (Evolutionary Architecture):** Từng module được đóng gói độc lập với ranh giới rành mạch (Interface Segregation). Khi khối lượng tải tăng lên (ví dụ crawl 500 kênh tin tức hoặc xử lý hàng chục nghìn tick/giây), các module này có thể tách thành Microservice độc lập mà không cần viết lại logic nghiệp vụ.

---

## 2. SƠ ĐỒ THÀNH PHẦN KIẾN TRÚC (COMPONENT DIAGRAM)

```mermaid
graph TB
    subgraph "External Providers"
        CEX["CEX Exchanges (Binance WS/REST)"]
        NEWS["News Feeds (RSS / CoinDesk / Cointelegraph)"]
        MACRO["Economic Calendars (ForexFactory)"]
        TG["Telegram Channels (Client API)"]
        LLM_EXT["LLM APIs (Gemini / Anthropic / OpenAI)"]
    end

    subgraph "Boundary: Ingestion Subsystem"
        IA_CEX["Market Feed Adapter"]
        IA_NEWS["News Scraper Adapter"]
        IA_MACRO["Macro Calendar Adapter"]
        IA_TG["Telegram Listener Adapter"]
        CB["Circuit Breaker & Rate Limiter"]
    end

    subgraph "Event Bus & In-Memory State"
        REDIS_BUS["Redis Streams / PubSub"]
        MEM_STATE["In-Memory Feature & Order State"]
    end

    subgraph "Core Intelligence Subsystem"
        DP["Data Cleaner & Deduplicator"]
        QUANT["Quant Engine (EMA, ATR, Imbalance)"]
        ML_PRED["ML Predictor (LightGBM Directional)"]
        LLM_ORCH["LLM Orchestrator (Token-optimized)"]
    end

    subgraph "Trading & Risk Subsystem"
        SIG_GEN["Signal Aggregator (Meta-Labeling)"]
        RISK_ENG["Deterministic Risk Engine (Gatekeeper)"]
        PORT_MGR["Portfolio & Position Manager"]
        EXEC_ENG["Execution Engine (Paper / Live)"]
        RECON_WRK["Reconciliation Worker"]
    end

    subgraph "Storage Layer"
        PG_REL["PostgreSQL (App, Users, Orders, Audit)"]
        TIME_DB["TimescaleDB (OHLCV, Trades, Metrics)"]
        VEC_DB["pgvector (Semantic News Embeddings)"]
    end

    subgraph "API & Presentation Subsystem"
        API["FastAPI REST & WebSocket Server"]
        DASH["Next.js Web Dashboard"]
        TG_BOT["Telegram Interactive Bot"]
    end

    CEX --> IA_CEX
    NEWS --> IA_NEWS
    MACRO --> IA_MACRO
    TG --> IA_TG

    IA_CEX & IA_NEWS & IA_MACRO & IA_TG --> CB
    CB --> REDIS_BUS

    REDIS_BUS --> DP
    DP --> QUANT & ML_PRED & LLM_ORCH
    LLM_ORCH <--> LLM_EXT
    DP --> TIME_DB & PG_REL & VEC_DB

    QUANT & ML_PRED & LLM_ORCH --> SIG_GEN
    SIG_GEN --> RISK_ENG
    RISK_ENG -->|Pass| EXEC_ENG
    RISK_ENG -->|Reject| REDIS_BUS

    EXEC_ENG --> PORT_MGR
    EXEC_ENG <-->|Orders| CEX
    RECON_WRK <--> CEX
    RECON_WRK <--> PORT_MGR

    PORT_MGR --> PG_REL
    MEM_STATE <--> PORT_MGR & RISK_ENG

    API <--> PG_REL & TIME_DB & REDIS_BUS
    DASH <--> API
    TG_BOT <--> API & REDIS_BUS
```

---

## 3. SƠ ĐỒ LUỒNG DỮ LIỆU (DATA FLOW DIAGRAM)

```mermaid
flowchart LR
    subgraph S1["1. Thu thập & Chuẩn hóa"]
        Raw["Dữ liệu thô (Tick/News)"] --> Adapters["Source Adapters"]
        Adapters --> Validator["Schema Validation"]
        Validator --> Stream["Normalized Event Stream"]
    end

    subgraph S2["2. Phân tích & Suy luận"]
        Stream --> FeatureEng["Feature Calculation (EMA, Volatility)"]
        Stream --> NewsFilter["Deduplication & Local SLM Filtering"]
        FeatureEng --> MLModel["LightGBM Classification"]
        NewsFilter -->|Sự kiện lớn| LLMCall["LLM Scenario Synthesis"]
    end

    subgraph S3["3. Tín hiệu & Thẩm định Rủi ro"]
        MLModel & LLMCall --> MetaModel["Signal Generator"]
        MetaModel --> Candidate["Candidate Signal (Entry/SL/TP)"]
        Candidate --> RiskCheck{"Risk Engine Validation"}
    end

    subgraph S4["4. Khớp lệnh & Đồng bộ"]
        RiskCheck -->|Vi phạm| AlertLog["Drop & Log Reason"]
        RiskCheck -->|Hợp lệ| ExecOrder["Send Order with SL (Idempotent)"]
        ExecOrder --> FillState["Update Position State & Ledger"]
        FillState --> Notif["Notify Telegram & Dashboard"]
    end
```

---

## 4. SƠ ĐỒ TUẦN TỰ: TỪ TÍN HIỆU ĐẾN KHỚP LỆNH (SEQUENCE DIAGRAM)

Quy trình tuần tự mô tả luồng kiểm duyệt khắt khe: Không bao giờ mở vị thế nếu Stop Loss chưa được sàn ghi nhận.

```mermaid
sequenceDiagram
    autonumber
    participant Feed as MarketFeed
    participant Quant as Quant / ML Engine
    participant LLM as LLM Orchestrator
    participant Sig as Signal Generator
    participant Risk as Risk Engine
    participant Exec as Execution Engine
    participant Exch as CEX Exchange
    participant Recon as Reconciliation
    participant User as User / Telegram

    Feed->>Quant: OHLCV Candle Closed (1h)
    Quant->>Sig: Primary Quant Signal (Bullish breakout, Vol high)
    opt Có sự kiện tin tức quan trọng
        Feed->>LLM: News Event (CPI announcement)
        LLM->>Sig: Macro Context (High Impact Bullish)
    end
    Sig->>Sig: Meta-Labeling Synthesis (Calculate Confidence)
    Sig->>Risk: Submit Candidate Signal (Symbol, Side, Entry, SL, TP)
    
    rect rgb(240, 248, 255)
        Note over Risk: Pre-Trade Risk Checks
        Risk->>Risk: Check Max Capital Allocation (<= 15% NAV)
        Risk->>Risk: Check Daily Loss Limit & Drawdown
        Risk->>Risk: Check Spread & Liquidity Depth
        Risk->>Risk: Check Active Position Count
    end

    alt Rủi ro không đạt
        Risk-->>Sig: REJECTED (Reason: Daily Loss Exceeded)
        Risk->>User: Alert: Tín hiệu bị chặn do vi phạm rủi ro
    else Rủi ro hợp lệ
        Risk->>Exec: APPROVED (Generate idempotent clientOrderId)
        
        rect rgb(255, 250, 240)
            Note over Exec,Exch: Khớp lệnh bảo vệ 2 bước
            Exec->>Exch: Place Stop Loss Order First (or OCO)
            Exch-->>Exec: Stop Loss Accepted (orderId: 98765)
            Exec->>Exch: Place Entry Order (IOC / Limit Maker)
            Exch-->>Exec: Entry Filled (Avg Price: 65,000)
        end
        
        Exec->>Exec: Record Fill in Local DB (Append-only Ledger)
        Exec->>User: Notify: Vị thế mới mở thành công kèm SL
    end

    loop Định kỳ 30s
        Recon->>Exch: Fetch Open Positions & Orders
        Recon->>Recon: Compare Local State vs Exchange State
        opt Có sai lệch
            Recon->>Risk: Trigger EMERGENCY_FREEZE
            Recon->>User: Alert: Phát hiện sai lệch trạng thái lệnh!
        end
    end
```

---

## 5. ĐẶC TẢ CHI TIẾT CÁC MODULE CHỨC NĂNG

### Module 1: `DataIngestion` (Thu thập Dữ liệu Đa nguồn)
- **Nhiệm vụ:** Quản lý vòng đời kết nối với sàn (WebSocket/REST), crawler tin tức (RSS/Scraper), và Telegram listener.
- **Mẫu thiết kế (Design Pattern):** Factory Method kết hợp Strategy Pattern. Mọi nguồn kế thừa từ abstract class `BaseSourceAdapter`.
- **Cơ chế chịu lỗi:** Bọc trong `CircuitBreaker` (ngắt tạm thời sau 5 lỗi liên tiếp trong 1 phút), `TokenBucketRateLimiter` (tuân thủ rate-limit nghiêm ngặt của từng API sàn).

### Module 2: `DataProcessing & Storage` (Làm sạch & Lưu trữ Dữ liệu)
- **Nhiệm vụ:** Kiểm tra tính toàn vẹn dữ liệu (Data Integrity), gạt bỏ tick lỗi/outliers, chuẩn hóa schema thành Canonical Events.
- **Lưu trữ:** Phân chia rõ ràng:
  - Dữ liệu chuỗi thời gian nến và orderbook: **TimescaleDB / QuestDB**.
  - Dữ liệu cấu trúc, tài khoản, cấu hình, sổ lệnh: **PostgreSQL**.
  - Vector Embeddings cho tin tức: **pgvector** tích hợp sẵn trong PostgreSQL.
  - Bộ đệm trạng thái nến gần nhất và Pub/Sub: **Redis**.

### Module 3: `QuantEngine & MachineLearning` (Định lượng & Dự báo)
- **Nhiệm vụ:**
  - Tính toán chỉ báo kỹ thuật liên tục (Rolling window).
  - Phân loại trạng thái thị trường (Market Regime: HMM hoặc Volatility clustering).
  - Chạy mô hình phân loại xu hướng (LightGBM/XGBoost) với các đặc trưng dừng (Fractional Differentiation).
  - Không để dữ liệu tương lai rò rỉ vào quá khứ (Purged Cross-Validation).

### Module 4: `LLMResearch & ContextEngine` (Nghiên cứu & Tối ưu Token)
- **Nhiệm vụ:**
  - Lọc tin tức rác qua Rule và Local Embedding trước khi đến LLM.
  - Tạo bản tóm tắt thị trường động (Rolling Summarization).
  - Gọi Frontier LLM để phân tích kịch bản đa chiều (Scenarios) khi và chỉ khi có sự kiện vượt ngưỡng biến động hoặc có tin vĩ mô quan trọng.

### Module 5: `Strategy & SignalEngine` (Tạo & Tổng hợp Tín hiệu)
- **Nhiệm vụ:**
  - Ứng dụng kỹ thuật **Meta-Labeling**: Kết hợp tín hiệu từ Quant Model và phân tích ngữ cảnh từ LLM.
  - Xác định điểm Entry, Stop Loss bắt buộc, Take Profit động, và Invalidation Level.

### Module 6: `DeterministicRiskEngine` (Chốt chặn Rủi ro Tất định)
- **Nhiệm vụ:** Gatekeeper tối thượng. Đảm bảo 100% lệnh tuân thủ quy tắc bảo toàn vốn:
  - Max Risk per Trade ($\le 2\%$ NAV).
  - Max Daily Loss ($\le 3\%$ NAV) $\rightarrow$ Tự động ngắt giao dịch cả ngày nếu chạm ngưỡng.
  - Max Drawdown ($\le 7\%$ NAV) $\rightarrow$ Kích hoạt chế độ phòng thủ.
  - Spread filter: Nếu spread vượt quá $0.15\%$ $\rightarrow$ Từ chối mở lệnh.
  - Kill Switch: Lắng nghe tín hiệu dừng khẩn cấp để cưỡng chế đóng vị thế.

### Module 7: `ExecutionEngine & Reconciliation` (Khớp lệnh & Đối soát)
- **Nhiệm vụ:**
  - Hỗ trợ chế độ Paper Trading (Giả lập trượt giá theo Orderbook depth) và Live Trading.
  - Sinh mã `clientOrderId` tất định để đảm bảo tính Idempotency.
  - Worker đối soát chạy ngầm mỗi 30 giây để đồng bộ vị thế thực tế trên sàn với cơ sở dữ liệu nội bộ.

### Module 8: `TelegramOperations & AuthenticatedDashboardBackend`
- **Nhiệm vụ:**
  - **Telegram Interactive Bot (Kênh vận hành chính - Primary Operational Interface):** Tiếp nhận luồng sự kiện thời gian thực từ Redis Pub/Sub, gửi tín hiệu đầu tư kèm nút bấm inline `[DUYỆT]` / `[TỪ CHỐI]`, phát cảnh báo bão thị trường / cá mập xả, gửi xác nhận khớp lệnh, và lắng nghe các lệnh điều khiển từ xa bảo mật (`/kill_switch <TOKEN>`, `/status`, `/positions`, `/risk_report`).
  - **Next.js Web Dashboard (Trung tâm quản trị cấu hình - Config & Analytics Console):** Bắt buộc đăng nhập tài khoản có xác thực bảo mật cao (JWT, Argon2id/Bcrypt, 2FA TOTP qua Google Authenticator), phân quyền RBAC (Admin, Operator, Viewer); cung cấp giao diện quản trị cấu hình rủi ro (`meme_configs`, portfolio limits), nạp danh sách API Key xoay vòng LLM, quản lý ví nóng On-chain, và biểu đồ TradingView Lightweight Charts.

---

## 6. SƠ ĐỒ TRIỂN KHAI HẠ TẦNG (DEPLOYMENT DIAGRAM)

```mermaid
graph TB
    subgraph "Cloud / VPS Infrastructure (Docker Compose Environment)"
        subgraph "Ingestion & Background Workers"
            W_INGEST["Ingestion Worker (Python/AsyncIO)"]
            W_QUANT["Quant & ML Inference Worker"]
            W_RECON["Reconciliation & Health Worker"]
        end

        subgraph "Core API & Presentation"
            API_SRV["FastAPI Backend Server (Uvicorn)"]
            UI_SRV["Next.js Web Dashboard (Node.js)"]
            TG_SVC["Telegram Bot Daemon"]
        end

        subgraph "State & Data Persistence"
            REDIS["Redis 7 (Cache, Streams, PubSub)"]
            PG["PostgreSQL 16 + TimescaleDB + pgvector"]
        end

        subgraph "Monitoring & Observability"
            PROM["Prometheus (Metrics Scraper)"]
            GRAF["Grafana (Dashboards)"]
        end
    end

    subgraph "External Clients"
        BROWSER["Web Browser (Trader / Admin)"]
        MOBILE_TG["Telegram App (Mobile / Desktop)"]
    end

    BROWSER <-->|HTTPS / WSS| UI_SRV
    UI_SRV <-->|REST / WS| API_SRV
    MOBILE_TG <-->|MTProto| TG_SVC

    API_SRV & W_INGEST & W_QUANT & W_RECON & TG_SVC <--> REDIS
    API_SRV & W_INGEST & W_QUANT & W_RECON <--> PG

    PROM -->|Scrape /metrics| API_SRV & W_INGEST & REDIS & PG
    GRAF --> PROM
```
