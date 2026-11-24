# MASTER SYSTEM SPECIFICATION & TECHNICAL BLUEPRINT
## System: AI Trading Intelligence & Automated Trading Platform (`trading-warning`)

> **Phiên bản:** 1.0.0 (Consolidated Master Blueprint)  
> **Tác giả:** Principal Software Architect & Quant AI System Designer  
> **Trạng thái:** Sẵn sàng phê duyệt & Triển khai (Approved Architecture Standard)

---

## MỤC LỤC TỔNG HỢP

1. [Tầm nhìn & Yêu cầu Sản phẩm (PRD Summary)](#1-tầm-nhìn--yêu-cầu-sản-phẩm-prd-summary)
2. [Kiến trúc Kỹ thuật Tổng thể (Technical Architecture)](#2-kiến-trúc-kỹ-thuật-tổng-thể-technical-architecture)
3. [Lựa chọn Công nghệ (Technology Stack)](#3-lựa-chọn-công-nghệ-technology-stack)
4. [Thiết kế Cơ sở Dữ liệu Toàn diện (Database Design & ERD)](#4-thiết-kế-cơ-sở-dữ-liệu-toàn-diện-database-design--erd)
5. [Kiến trúc Cổng Tích hợp & Bộ điều hợp (Integration & Adapters)](#5-kiến-trúc-cổng-tích-hợp--bộ-điều-hợp-integration--adapters)
6. [Kiến trúc Trí tuệ Nhân tạo & Định lượng (AI & Machine Learning)](#6-kiến-trúc-trí-tuệ-nhân-tạo--định-lượng-ai--machine-learning)
7. [Kiến trúc Thực thi & Quản trị Rủi ro (Trading & Risk Engine)](#7-kiến-trúc-thực-thi--quản-trị-rủi-ro-trading--risk-engine)
8. [Lộ trình Triển khai (Implementation Roadmap: Phase 0 - 6)](#8-lộ-trình-triển-khai-implementation-roadmap-phase-0---6)
9. [Danh mục Công việc Phát triển (Development Backlog & Epics)](#9-danh-mục-công-việc-phát-triển-development-backlog--epics)
10. [Chiến lược Kiểm thử Toàn diện (Testing & Verification Strategy)](#10-chiến-lược-kiểm-thử-toàn-diện-testing--verification-strategy)
11. [Dự toán Chi phí Vận hành (Cost Estimation & Sizing)](#11-dự-toán-chi-phí-vận-hành-cost-estimation--sizing)
12. [Phân Hệ Meme Coin & Săn Alpha Theo Thông Tin (Meme Coin Intelligence)](#12-phân-hệ-meme-coin--săn-alpha-theo-thông-tin-meme-coin-intelligence)

---

## 1. TẦM NHÌN & YÊU CẦU SẢN PHẨM (PRD SUMMARY)

### 1.1. Tầm nhìn & Mục tiêu Cốt lõi
Xây dựng nền tảng **Trading Intelligence & Quantitative AI Platform** có khả năng:
- Thu thập, làm sạch và chuẩn hóa dữ liệu đa nguồn: Giá tick/OHLCV từ sàn CEX/DEX, tin tức kinh tế, lịch vĩ mô, thảo luận Telegram và on-chain.
- Phân định rõ ràng vai trò AI: **Quantitative ML** dự báo và phân loại xu hướng thị trường; **LLM** tóm tắt ngữ nghĩa, phân tích kịch bản (Scenario Analysis) và giải thích luận điểm đầu tư.
- **Triết lý Quản trị Rủi ro Tối thượng (Risk-First):** Toàn bộ tín hiệu bắt buộc phải qua cỗ máy kiểm soát rủi ro tất định (**Deterministic Risk Engine**). LLM không bao giờ được phép trực tiếp gửi lệnh ra sàn.
- **Tối ưu hóa Chi phí Token:** Lọc 90% dữ liệu thô qua Rule và Local Embeddings trước khi gọi Frontier LLM, giữ chi phí token $\le \$0.05$ / tài sản / ngày.
- **Mặc định Giao dịch Spot (Không Đòn Bẩy):** Loại bỏ rủi ro thanh lý cưỡng bức; hỗ trợ chế độ Paper Trading trước khi giao dịch tiền thật.

### 1.2. Yêu cầu Chức năng Trọng yếu
- **FR-1 (Ingestion):** WebSocket & REST cho nến OHLCV, Orderbook L2, Trades; Scraper tin tức và lịch kinh tế (CPI, FOMC, NFP); Listener Telegram.
- **FR-2 (Intelligence):** Khử trùng lặp tin tức bằng Cosine Similarity ($\ge 0.85$); chấm điểm cảm xúc (Sentiment) từ $-1.0$ đến $+1.0$; nén ngữ cảnh thị trường động (Rolling Context).
- **FR-3 (AI/ML):** Tính toán chỉ báo kỹ thuật (EMA, ATR, Imbalance); phân loại chế độ thị trường (Regime); mô hình phân loại xu hướng LightGBM; phân tích kịch bản Bull/Bear với mức giá vô hiệu hóa (Invalidation Price).
- **FR-4 (Risk Engine):** Kiểm tra số dư, phân bổ vốn tối đa $\le 15\%$ NAV/tài sản, lỗ tối đa trong ngày $\le 3\%$, max drawdown $\le 7\%$, lọc spread, Stop Loss bắt buộc.
- **FR-5 (Execution):** Hỗ trợ Manual, Signal Advisory, Semi-Auto, Full-Auto; Paper Trading giả lập trượt giá và phí; sinh `clientOrderId` tất định chống trùng lệnh; Worker đối soát (Reconciliation) mỗi 30s.
- **FR-6 (Telegram Primary & Authenticated Dashboard):** Telegram Bot là kênh vận hành và tương tác chính (nhận tín hiệu, cảnh báo bão/cá mập, duyệt lệnh 2 chiều, xác nhận khớp, Kill Switch $\le 2\text{s}$); Web Dashboard Next.js là trung tâm quản trị cấu hình (tham số rủi ro, danh sách key LLM xoay vòng, quản lý ví On-chain) và bắt buộc đăng nhập tài khoản bảo mật (JWT + Argon2 + 2FA TOTP).
- **FR-7 (Meme Alpha & Anti-Rug):** Săn Alpha Meme coin theo cộng đồng/fandom; radar GoPlus/RugCheck 5 chốt an toàn ($\ge 85/100$); lá chắn bão thị trường; tự động bán rút 100% gốc ở mốc lãi mục tiêu (+80%) và ma trận bảo vệ Moonbag chống cá mập xả.
- **FR-8 (Custom Watchlist & Dual-Scenario Advisory):** Người dùng chủ động theo dõi coin tùy chọn (`/watch add/remove`); khi có tín hiệu hoặc khi gõ `/predict <SYMBOL>`, hệ thống sinh ngay bản phân tích hai chiều toàn diện: Cơ hội tăng giá (Entry, TP1, TP2, R:R) vs Rủi ro giảm giá (kháng cự, kịch bản xấu nhất, mức giá vô hiệu hóa Invalidation Level và Cắt lỗ cứng) kèm khuyến nghị hành động cụ thể.

---

## 2. KIẾN TRÚC KỸ THUẬT TỔNG THỂ (TECHNICAL ARCHITECTURE)

### 2.1. Chiến lược: Modular Monolith $\rightarrow$ Event-Driven Microservices
- **Giai đoạn MVP & Foundation:** Áp dụng **Modular Monolith** với Domain-Driven Design (DDD). Toàn bộ các module chạy trong cùng một tiến trình tối ưu, giao tiếp qua In-process Memory Bus và Redis Streams tốc độ cao, đảm bảo độ trễ kiểm tra rủi ro $< 10\text{ ms}$ và loại bỏ độ phức tạp vận hành phân tán.
- **Ranh giới Bounded Contexts:** Các module được phân tách rành mạch qua Abstract Interfaces để sẵn sàng tách thành Microservices khi quy mô tài sản mở rộng.

### 2.2. Sơ đồ Thành phần Kiến trúc (Component Diagram)

```mermaid
graph TB
    subgraph "External Feeds"
        CEX["CEX (Binance WS/REST)"]
        NEWS["News (RSS / Web Scrapers)"]
        MACRO["Economic Calendar (ForexFactory)"]
        TG["Telegram Channels (Telethon)"]
        LLM_EXT["LLM APIs (Gemini / Claude / OpenAI)"]
    end

    subgraph "Boundary: Ingestion Subsystem"
        IA_CEX["Market Feed Adapter"]
        IA_NEWS["News Scraper Adapter"]
        IA_MACRO["Macro Calendar Adapter"]
        IA_TG["Telegram Listener Adapter"]
        CB["Circuit Breaker & Rate Limiter"]
    end

    subgraph "Event Bus & Storage"
        REDIS_BUS["Redis 7 (Streams, Pub/Sub, State Cache)"]
        PG["PostgreSQL 16 (TimescaleDB + pgvector)"]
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

    subgraph "API & Presentation"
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
    DP --> PG

    QUANT & ML_PRED & LLM_ORCH --> SIG_GEN
    SIG_GEN --> RISK_ENG
    RISK_ENG -->|Pass| EXEC_ENG
    RISK_ENG -->|Reject| REDIS_BUS

    EXEC_ENG --> PORT_MGR
    EXEC_ENG <-->|Orders| CEX
    RECON_WRK <--> CEX
    RECON_WRK <--> PORT_MGR

    PORT_MGR --> PG
    API <--> PG & REDIS_BUS
    DASH <--> API
    TG_BOT <--> API & REDIS_BUS
```

### 2.3. Quy trình Đặt lệnh Bảo vệ 2 Bước (Sequence Flow)
1. Tín hiệu ứng viên được gửi đến Risk Engine.
2. Risk Engine thẩm định 7 chốt an toàn (Vốn, Phân bổ, Lỗ ngày, Drawdown, Spread, SL).
3. Khi duyệt: Execution Engine gửi lệnh **Stop Loss lên sàn trước**.
4. Sàn xác nhận Stop Loss thành công $\rightarrow$ Execution Engine mới gửi lệnh mở vị thế (**Entry**).
5. Ghi nhận giao dịch vào sổ cái bất biến (Append-only Ledger) và thông báo qua Dashboard/Telegram.
6. Worker đối soát quét trạng thái định kỳ mỗi 30s; nếu có sai lệch, tự động kích hoạt **Emergency Freeze**.

---

## 3. LỰA CHỌN CÔNG NGHỆ (TECHNOLOGY STACK)

| Tầng Hệ Thống | Công nghệ Lựa chọn | Lý do Quyết định & Điểm mạnh Vượt trội |
| :--- | :--- | :--- |
| **Backend Core** | **Python 3.12+ (uv + FastAPI)** | Hệ sinh thái Quant/ML/LLM phong phú nhất; package manager `uv` tốc độ cao; `AsyncIO` xử lý hàng chục nghìn kết nối realtime. |
| **Frontend Dashboard** | **Next.js 14+ (TypeScript, TailwindCSS)** | Server Components tối ưu; tích hợp hoàn hảo với **TradingView Lightweight Charts**; giao diện Shadcn UI hiện đại. |
| **Cơ sở Dữ liệu Đa tầng** | **PostgreSQL 16 Multi-Engine** | **Hội tụ 3 trong 1:**<br>1. *Relational:* Quản lý User, Order, Position chuẩn ACID.<br>2. *TimescaleDB Extension:* Tối ưu chuỗi thời gian nến OHLCV, nén dữ liệu $90\%$.<br>3. *pgvector Extension:* Tìm kiếm vector tin tức HNSW không tốn chi phí SaaS. |
| **In-Memory Cache & Bus** | **Redis 7** | Xử lý hàng đợi Redis Streams, Pub/Sub và bộ đệm trạng thái nến với độ trễ $< 1\text{ ms}$. |
| **Tính toán Định lượng** | **Polars, NumPy, pandas-ta** | Polars viết bằng Rust nhanh hơn Pandas 10 - 50 lần, xử lý ma trận và chỉ báo song song đa luồng. |
| **Machine Learning** | **LightGBM, Scikit-learn** | Huấn luyện siêu tốc trên dữ liệu dạng bảng, chống overfit chuỗi thời gian tài chính tốt hơn Deep Learning. |
| **Cổng Tích hợp LLM** | **LiteLLM + Key Rotation Pool** | Mặc định **Google Gemini 1.5 Flash** (rẻ nhất, context 1M+, tự xoay vòng danh sách key khi chết/dính 429); sẵn sàng mở rộng sang **DeepSeek API** hoặc **Self-hosted vLLM trên GPU Vast.ai** siêu tiết kiệm. |
| **Giám sát & Logs** | **Prometheus + Grafana + structlog** | Thu thập chỉ số hiệu năng hệ thống, bảng theo dõi trực quan, log JSON có `correlation_id` xuyên suốt. |

---

## 4. THIẾT KẾ CƠ SỞ DỮ LIỆU TOÀN DIỆN (DATABASE DESIGN & ERD)

```mermaid
erDiagram
    USERS ||--o{ ACCOUNTS : owns
    USERS ||--o{ AUDIT_LOGS : performs
    ACCOUNTS ||--o{ PORTFOLIOS : contains
    PORTFOLIOS ||--o{ POSITIONS : holds
    PORTFOLIOS ||--o{ ORDERS : executes
    ORDERS ||--o{ ORDER_EXECUTIONS : fills
    
    INSTRUMENTS ||--o{ MARKET_CANDLES : has
    INSTRUMENTS ||--o{ ORDERS : targeted_by
    INSTRUMENTS ||--o{ POSITIONS : targeted_by
    INSTRUMENTS ||--o{ AI_PREDICTIONS : analyzed_for
    
    NEWS_ARTICLES ||--o{ NEWS_EMBEDDINGS : has
    NEWS_ARTICLES ||--o{ NEWS_ASSET_TAGS : tags
    INSTRUMENTS ||--o{ NEWS_ASSET_TAGS : tagged_in
    
    MACRO_EVENTS ||--o{ MACRO_RECORDS : updates
```

### 4.1. Schemas DDL Cốt lõi
```sql
-- 1. Kích hoạt Extensions
CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;
CREATE EXTENSION IF NOT EXISTS vector CASCADE;

-- 2. Bảng Danh mục Công cụ Giao dịch
CREATE TABLE instruments (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(32) NOT NULL UNIQUE,          -- BTC/USDT, ETH/USDT
    base_asset VARCHAR(16) NOT NULL,
    quote_asset VARCHAR(16) NOT NULL,
    asset_class VARCHAR(16) NOT NULL,             -- CRYPTO_SPOT, FOREX, STOCK
    exchange VARCHAR(32) NOT NULL,                -- BINANCE
    price_precision INT NOT NULL DEFAULT 2,
    quantity_precision INT NOT NULL DEFAULT 4,
    min_quantity NUMERIC(24, 8) NOT NULL,
    min_notional NUMERIC(24, 8) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. TimescaleDB Hypertable Nến OHLCV
CREATE TABLE market_candles (
    instrument_id INT NOT NULL REFERENCES instruments(id),
    timeframe VARCHAR(8) NOT NULL,                -- 1m, 5m, 1h, 1d
    bucket TIMESTAMPTZ NOT NULL,
    open NUMERIC(24, 8) NOT NULL,
    high NUMERIC(24, 8) NOT NULL,
    low NUMERIC(24, 8) NOT NULL,
    close NUMERIC(24, 8) NOT NULL,
    volume NUMERIC(24, 8) NOT NULL,
    quote_volume NUMERIC(24, 8) NOT NULL,
    trades_count INT NOT NULL DEFAULT 0,
    is_closed BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (instrument_id, timeframe, bucket)
);
SELECT create_hypertable('market_candles', 'bucket', if_not_exists => TRUE);
ALTER TABLE market_candles SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'instrument_id, timeframe',
    timescaledb.compress_orderby = 'bucket DESC'
);
SELECT add_compression_policy('market_candles', INTERVAL '7 days');

-- 4. Bảng Vector Embeddings cho Tin tức
CREATE TABLE news_articles (
    id BIGSERIAL PRIMARY KEY,
    source VARCHAR(64) NOT NULL,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    summary TEXT,
    sentiment_score NUMERIC(5, 4),
    impact_level VARCHAR(16) DEFAULT 'MEDIUM',
    published_at TIMESTAMPTZ NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE news_embeddings (
    article_id BIGINT PRIMARY KEY REFERENCES news_articles(id) ON DELETE CASCADE,
    embedding vector(384) NOT NULL,               -- BGE-small-en-v1.5
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_news_embeddings_hnsw ON news_embeddings USING hnsw (embedding vector_cosine_ops);

-- 5. Bảng Sổ Lệnh Idempotent & Vị Thế
CREATE TABLE portfolios (
    id SERIAL PRIMARY KEY,
    name VARCHAR(64) NOT NULL,
    environment VARCHAR(16) NOT NULL,             -- PAPER_TRADING, LIVE_PRODUCTION
    exchange VARCHAR(32) NOT NULL,
    initial_balance NUMERIC(24, 8) NOT NULL,
    current_cash NUMERIC(24, 8) NOT NULL,
    locked_cash NUMERIC(24, 8) NOT NULL DEFAULT 0.0,
    max_daily_loss_pct NUMERIC(5, 2) NOT NULL DEFAULT 3.00,
    max_drawdown_pct NUMERIC(5, 2) NOT NULL DEFAULT 7.00,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE positions (
    id BIGSERIAL PRIMARY KEY,
    portfolio_id INT NOT NULL REFERENCES portfolios(id),
    instrument_id INT NOT NULL REFERENCES instruments(id),
    side VARCHAR(8) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'OPEN',   -- OPEN, CLOSED
    entry_price NUMERIC(24, 8) NOT NULL,
    quantity NUMERIC(24, 8) NOT NULL,
    stop_loss_price NUMERIC(24, 8) NOT NULL,
    take_profit_price NUMERIC(24, 8),
    realized_pnl NUMERIC(24, 8) DEFAULT 0.0,
    opened_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at TIMESTAMPTZ
);

CREATE TABLE orders (
    id BIGSERIAL PRIMARY KEY,
    client_order_id VARCHAR(64) NOT NULL UNIQUE,
    exchange_order_id VARCHAR(64),
    portfolio_id INT NOT NULL REFERENCES portfolios(id),
    instrument_id INT NOT NULL REFERENCES instruments(id),
    type VARCHAR(16) NOT NULL,
    side VARCHAR(8) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'PENDING',
    price NUMERIC(24, 8),
    stop_price NUMERIC(24, 8),
    quantity NUMERIC(24, 8) NOT NULL,
    filled_quantity NUMERIC(24, 8) NOT NULL DEFAULT 0.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

---

## 5. KIẾN TRÚC CỔNG TÍCH HỢP & BỘ ĐIỀU HỢP (INTEGRATION & ADAPTERS)

Mọi nguồn dữ liệu và sàn thực thi đều tuân thủ **Factory Method** và **Strategy Pattern**:

```
BaseMarketFeedAdapter          BaseExchangeExecutionAdapter
  ├── BinanceSpotMarketAdapter    ├── BinanceSpotExecutionAdapter
  ├── BybitSpotMarketAdapter      ├── PaperTradingExecutionSimulator
  └── (Extensible for Forex/VNS)  └── (Extensible for OKX/Other Exchanges)
```

### Quy trình 4 Bước Thêm một Sàn Mới:
1. **Tạo lớp Adapter mới** kế thừa từ `BaseExchangeExecutionAdapter`.
2. **Triển khai 5 phương thức chuẩn:** `place_order`, `cancel_order`, `cancel_all_orders`, `get_open_orders`, `get_account_balances`.
3. **Đăng ký vào Factory:** Gắn decorator `@ExchangeExecutionFactory.register("TEN_SAN")`.
4. **Cấu hình API Key:** Cập nhật file `.env` hoặc DB bảng `instruments`.  
*Toàn bộ logic tính toán rủi ro và giao diện tự động kết nối mà không phải viết lại code nghiệp vụ lõi.*

---

## 6. KIẾN TRÚC TRÍ TUỆ NHÂN TẠO & ĐỊNH LƯỢNG (AI & MACHINE LEARNING)

### 6.1. Phương pháp luận Định lượng (Marcos López de Prado)
- **Fractional Differentiation:** Áp dụng sai phân bậc phân số để biến đổi chuỗi giá thành chuỗi dừng (Stationary, vượt qua ADF Test) nhưng vẫn bảo tồn tối đa trí nhớ lịch sử (Memory).
- **Triple-Barrier Method:** Gán nhãn sự kiện giao dịch dựa trên 3 ranh giới động: Upper Barrier (Chốt lời tính theo ATR), Lower Barrier (Cắt lỗ tính theo ATR), và Vertical Barrier (Thời gian nắm giữ tối đa, ví dụ: 24 thanh nến).
- **Purged & Embargoed Cross-Validation:** Loại bỏ hoàn toàn hiện tượng rò rỉ dữ liệu giữa tập Train và Test bằng cách xóa bỏ (Purge) các mẫu có khoảng thời gian gán nhãn chồng lấn và đặt vùng đệm cách ly (Embargo).
- **Kỹ thuật Meta-Labeling:** Tách biệt thành 2 tầng:
  - *Primary Model:* Quant Engine xác định xu hướng và tìm điểm vào lệnh.
  - *Secondary Meta-Model (LightGBM):* Dự đoán xác suất lệnh đó có chạm rào cản chốt lời hay không và quyết định tỷ trọng vốn (Bet Sizing).

### 6.2. Phễu Lọc Tối Ưu Hóa Chi Phí Token LLM (4-tier Funnel)
```
[Dữ liệu thô: 100% tin tức, mạng xã hội, Telegram]
                     │
                     ▼
  [Tầng 1: Rule & Regex Filter] ──(Lọc 60% tin rác, quảng cáo)
                     │
                     ▼
  [Tầng 2: Local Embeddings (BGE-small CPU)] ──(Lọc thêm 30% tin trùng ngữ nghĩa >= 0.85)
                     │
                     ▼
  [Tầng 3: Rolling Market Context] ──(Nén thành tóm tắt 1 dòng theo giờ)
                     │ (Chỉ kích hoạt khi Biến động giá > 3-Sigma hoặc Tin vĩ mô lớn)
                     ▼
  [Tầng 4: Frontier LLM Reasoning (Gemini 1.5 Flash + Key Rotation)] ──(Hỗ trợ DeepSeek & Vast.ai)
```
*Kết quả:* Chi phí gọi LLM thực tế được kiểm soát chặt chẽ ở mức **dưới $\$0.05$ / tài sản / ngày** (khoảng $\$1.5 - \$5.0$ / tháng cho 10 tài sản).

---

## 7. KIẾN TRÚC THỰC THI & QUẢN TRỊ RỦI RO (TRADING & RISK ENGINE)

### 7.1. 7 Chốt Kiểm Soát Tiền Giao Dịch (Pre-Trade Checks)
1. **Kill Switch Status:** Nếu cờ `PORTFOLIO_FROZEN = TRUE` $\rightarrow$ Từ chối ngay.
2. **Max Daily Loss:** Thua lỗ tích lũy trong ngày $\ge 3\%$ NAV $\rightarrow$ Tự động ngắt giao dịch cả ngày.
3. **Max Drawdown:** Mức sụt giảm từ đỉnh tài khoản $\ge 7\%$ NAV $\rightarrow$ Khóa mở vị thế mới.
4. **Max Asset Weight:** Phân bổ cho một tài sản sau khi vào lệnh không được vượt quá $15\%$ NAV.
5. **Max Concurrent Positions:** Không mở quá số lượng vị thế cấu hình (ví dụ: tối đa 5 vị thế mở).
6. **Spread Filter:** Chênh lệch giá mua/bán vượt quá $0.15\%$ $\rightarrow$ Từ chối để chống trượt giá.
7. **Mandatory Stop Loss:** Bắt buộc phải có giá cắt lỗ hợp lệ và cách xa vùng nhiễu động ATR.

### 7.2. Định Kích Thước Vị Thế Theo Rủi Ro (Position Sizing)
$$\text{Khối lượng vào lệnh} = \min\left( \frac{\text{NAV} \times \text{Risk Limit Pct (ví dụ 1\%)}}{\text{Entry Price} - \text{Stop Loss Price}}, \frac{\text{NAV} \times \text{Max Asset Weight (15\%)}}{\text{Entry Price}} \right)$$

### 7.3. Cơ chế Dừng Khẩn Cấp (Kill Switch $\le 2\text{s}$)
- Kích hoạt qua: Nút bấm trên Web Dashboard, lệnh bí mật Telegram `/kill_switch <SECRET_TOKEN>`, hoặc tự động khi mất kết nối giá quá 60s.
- Hành động: Đóng băng hệ thống $\rightarrow$ Hủy toàn bộ lệnh chờ trên sàn $\rightarrow$ Bắn lệnh Market bán toàn bộ vị thế về USDT $\rightarrow$ Gửi báo động khẩn cấp.

### 7.4. Tiến trình Đối soát (Reconciliation Worker)
- Chạy ngầm định kỳ mỗi **30 giây**, lấy danh sách lệnh và số dư thực tế từ sàn qua REST API để so khớp với Database nội bộ. Mọi sai lệch đều kích hoạt trạng thái cảnh báo và tạm dừng mở lệnh trên cặp tài sản đó.

---

## 8. LỘ TRÌNH TRIỂN KHAI (IMPLEMENTATION ROADMAP: PHASE 0 - 6)

```mermaid
gantt
    title Lộ trình Triển khai Tổng thể (100 Ngày)
    dateFormat  YYYY-MM-DD
    section Giai đoạn 1: Nền tảng & MVP
    Phase 0: Foundation & DB Setup (Tuần 1)     :done, p0, 2026-11-24, 7d
    Phase 1: MVP Core - Binance & Paper (Tuần 2-4) :active, p1, after p0, 18d
    section Giai đoạn 2: Tình báo & AI
    Phase 2: Market Intelligence & News (Tuần 5-6) :p2, after p1, 15d
    Phase 3: AI & Quant Models (Tuần 7-8)          :p3, after p2, 15d
    section Giai đoạn 3: Thực thi & Sản phẩm
    Phase 4: Trading Execution & Risk (Tuần 9-10)   :p4, after p3, 15d
    Phase 5: Realtime & Next.js Dashboard (Tuần 11-12) :p5, after p4, 15d
    Phase 6: Optimization & Scaling (Tuần 13-14)    :p6, after p5, 15d
```

---

## 9. DANH MỤC CÔNG VIỆC PHÁT TRIỂN (DEVELOPMENT BACKLOG & EPICS)

- **EPIC 1 (P0): Hạ tầng & Pipeline Dữ liệu Thị trường:** Docker Compose (PostgreSQL 16, TimescaleDB, pgvector, Redis 7); Alembic migrations; WebSocket Binance Spot; Batch Upsert nến.
- **EPIC 2 (P1): Tình báo Tin tức, Vĩ mô & Xã hội:** RSS Scrapers; mô hình nhúng BGE-small trên CPU; khử trùng lặp pgvector; parser lịch Forex Factory; Telegram listener.
- **EPIC 3 (P1): Feature Engineering & Machine Learning:** Thuật toán Fractional Differentiation; gán nhãn Triple-Barrier; Purged K-Fold CV; mô hình phân loại LightGBM.
- **EPIC 4 (P1): Tối ưu Hóa Token & LLM Scenario Synthesis:** Phễu lọc 4 tầng; LiteLLM tích hợp Gemini 1.5 Flash xuất Strict JSON; module đo lường chi phí token thời gian thực.
- **EPIC 5 (P0 - CỐT LÕI): Deterministic Risk Management Engine:** 7 chốt kiểm soát rủi ro; thuật toán Position Sizing; cơ chế Kill Switch $\le 2\text{s}$; lệnh Telegram bảo mật.
- **EPIC 6 (P0): Execution Engine & Đối soát Sàn:** Paper Trading simulator có tính phí và trượt giá; Binance Spot Adapter ký HMAC; đặt lệnh bảo vệ 2 bước; Reconciliation Worker 30s.
- **EPIC 7 (P1): Web Dashboard & Notification:** FastAPI REST/WebSocket server; giao diện Next.js 14 với TradingView Charts; Telegram interactive bot.
- **EPIC 8 (P1): DevOps, Kiểm thử & Giám sát:** Logging có cấu trúc JSON qua structlog; Prometheus & Grafana dashboard; bộ test scripts tự động trong thư mục `scripts/`.

---

## 10. CHIẾN LƯỢC KIỂM THỬ TOÀN DIỆN (TESTING & VERIFICATION STRATEGY)

1. **Unit Testing:** Bao phủ tối thiểu **$90\%$** logic của `RiskEngine` và `ExecutionEngine`. Mọi tình huống vi phạm rủi ro đều được viết kịch bản test tự động.
2. **Integration Testing:** Sử dụng `testcontainers-python` để kiểm thử với PostgreSQL, TimescaleDB và Redis thực tế trong môi trường cô lập.
3. **Backtesting & Walk-Forward:** Kiểm nghiệm chiến lược trên dữ liệu lịch sử với phí sàn $0.1\%$ và trượt giá $0.05\% - 0.1\%$; cô lập hoàn toàn hiện tượng tự tương quan chuỗi thời gian.
4. **Paper Trading Verification:** Tối thiểu 14 ngày chạy giả lập thời gian thực trên thị trường sống trước khi kết nối tài khoản tiền thật.
5. **Chaos & Disaster Recovery Testing:** Giả lập sự cố mất kết nối mạng, crash server đột ngột và sàn từ chối Stop Loss để kiểm chứng tính bền vững của Reconciliation và Kill Switch.
6. **Quy định scripts kiểm thử:** Toàn bộ test scripts được lưu tại `scripts/` và phải chạy thành công $100\%$ trước khi hoàn thành bất kỳ tính năng nào.

---

## 11. DỰ TOÁN CHI PHÍ VẬN HÀNH (COST ESTIMATION & SIZING)

| Hạng mục Hạ tầng | Mức 1: MVP Tiết kiệm (Frugal) | Mức 2: Production Vừa phải (Medium) | Mức 3: Enterprise Scaled |
| :--- | :--- | :--- | :--- |
| **Máy chủ (Compute/RAM)** | $\$12 - \$18$ (VPS 4 vCPU, 8GB RAM) | $\$50 - \$80$ (Dedicated 8 vCPU, 32GB) | $\$400 - \$800$ (K8s Cluster Multi-AZ) |
| **Cơ sở Dữ liệu & Storage** | $\$0$ (Tự host PostgreSQL 3-in-1 trên VPS) | $\$20 - \$40$ (SSD lưu trữ + Backup S3) | $\$250 - $\$500$ (Managed DB High-Availability) |
| **Dữ liệu Thị trường & Tin tức** | $\$0$ (Free Binance WebSocket + RSS) | $\$30 - \$60$ (Nâng rate limit & On-chain) | $\$300 - $\$800$ (Dữ liệu chuyên nghiệp) |
| **Chi phí LLM & Embeddings** | $\$1.5 - $\$5.0$$ (Gemini Flash + BGE CPU) | $\$25 - $\$60$$ (Hybrid Gemini + Claude 3.5) | $\$300 - $\$700$ (vLLM GPU + Frontier APIs) |
| **Giám sát, Domain & An ninh** | $\approx \$1$ (Cloudflare Free) | $\$15 - \$30$ (Grafana + Sentry) | $\$250 - $\$700$ (Vault Enterprise + Datadog) |
| **TỔNG CHI PHÍ DỰ KIẾN** | **$\mathbf{\$15 - \$25}$ / tháng** | **$\mathbf{\$160 - \$310}$ / tháng** | **$\mathbf{\$1,500 - \$3,500}$ / tháng** |

---

## 12. PHÂN HỆ MEME COIN & SĂN ALPHA THEO THÔNG TIN (MEME COIN INTELLIGENCE)

Chi tiết hoàn chỉnh tại [12_meme_coin_intelligence_and_strategy.md](file:///Users/alex/Documents/trading_warning/docs/12_meme_coin_intelligence_and_strategy.md).

### 12.1. Triết lý Quick-Win & Thu hồi Vốn (Capital Recycling)
- **Cô lập tài khoản tuyệt đối:** Ví Meme On-Chain độc lập (`meme_wallets`), không dùng chung số dư với tài khoản CEX Spot.
- **Trần vé vào lệnh:** Vé nhỏ cố định (\$30 - \$50 / lệnh) từ bảng `meme_configs`.
- **Rút 100% gốc thần tốc:** Đạt ngưỡng lãi cấu hình (ví dụ: $+80\%$) $\rightarrow$ tự động bán phần tương ứng để thu hồi toàn bộ vốn gốc ban đầu, chuyển phần còn lại sang trạng thái `MOONBAG_ACTIVE` (Free-Roll).

### 12.2. Lá chắn Bão Thị Trường (Market Volatility Shield)
- Kích hoạt khi BTC giảm $\ge 3\%$ trong 60 phút hoặc trước/sau 2 giờ công bố tin vĩ mô lớn (CPI, FOMC, NFP).
- Tự động đóng băng việc tìm kiếm và cấm mở lệnh mua Meme mới (`is_market_warning_active = TRUE`).

### 12.3. Quy trình Kiểm duyệt 2 lớp (Human-In-The-Loop Advisory)
- Radar Anti-Rug 5 chốt (LP burned/locked, no mint/freeze, tax $\le 1\%$, top 10 holders $\le 25\%$, no sybil dev).
- Hệ thống gửi bản đề xuất đầy đủ kèm nút bấm tương tác qua Telegram Bot (`[DUYỆT VÀO LỆNH]` / `[TỪ CHỐI]`). Admin bấm duyệt thì hệ thống mới đẩy lệnh swap qua router DEX.

### 12.4. Giám sát Sau Khi Vào Lệnh & Ma trận Thoát hàng Moonbag
- Live Tracker quét 2-5s: Phát hiện FUD hoặc lượng thảo luận nguội lạnh $\rightarrow$ Khuyến nghị thoát lệnh sớm thay vì chờ chạm SL cứng (-25%).
- Khi cá mập xả hàng lớn ($> 3\%$ Pool) hoặc giá tụt dốc $> 15\%$ trong 1-3 phút:
  * Nếu đang lãi lớn: Bán ngay 50% số hàng Moonbag còn lại để khóa lãi.
  * Nếu có dấu hiệu Rugpull: Bán sạch 100% bằng lệnh Market với Jito priority fee cao nhất.

---

## KẾT LUẬN & ĐỀ XUẤT HÀNH ĐỘNG TIẾP THEO

Bản tài liệu hợp nhất này là **Kim chỉ nam Kỹ thuật Duy nhất (Single Source of Truth)** cho toàn bộ dự án `trading-warning`. Mọi thành viên trong đội ngũ phát triển có thể tham chiếu trực tiếp để triển khai mà không phải tự suy đoán kiến trúc.

**Kế hoạch Hành động Kế tiếp (Phase 0):**
1. Khởi tạo cấu hình môi trường Docker Compose (`PostgreSQL 16` + `TimescaleDB` + `pgvector` + `Redis 7`).
2. Khởi tạo cấu hình `pyproject.toml` và môi trường ảo thông qua công cụ `uv`.
3. Viết script kiểm thử hạ tầng `scripts/test_infrastructure.sh`.

*Sẵn sàng thực thi ngay khi bạn phê duyệt!*
