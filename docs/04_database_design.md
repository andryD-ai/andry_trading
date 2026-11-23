# DOCUMENT 4: DATABASE DESIGN SPECIFICATION
## System: AI Trading Intelligence & Automated Trading Platform

---

## 1. SƠ ĐỒ THỰC THỂ QUAN HỆ TỔNG THỂ (ENTITY RELATIONSHIP DIAGRAM)

```mermaid
erDiagram
    USERS ||--o{ ACCOUNTS : owns
    USERS ||--o{ AUDIT_LOGS : performs
    USERS ||--o{ WATCHLISTS : creates
    ACCOUNTS ||--o{ PORTFOLIOS : contains
    PORTFOLIOS ||--o{ POSITIONS : holds
    PORTFOLIOS ||--o{ ORDERS : executes
    ORDERS ||--o{ ORDER_EXECUTIONS : fills
    
    WATCHLISTS ||--o{ WATCHLIST_ITEMS : contains
    INSTRUMENTS ||--o{ WATCHLIST_ITEMS : referenced_in
    INSTRUMENTS ||--o{ MARKET_CANDLES : has
    INSTRUMENTS ||--o{ ORDERS : targeted_by
    INSTRUMENTS ||--o{ POSITIONS : targeted_by
    INSTRUMENTS ||--o{ AI_PREDICTIONS : analyzed_for
    
    NEWS_ARTICLES ||--o{ NEWS_EMBEDDINGS : has
    NEWS_ARTICLES ||--o{ NEWS_ASSET_TAGS : tags
    INSTRUMENTS ||--o{ NEWS_ASSET_TAGS : tagged_in
    
    MACRO_EVENTS ||--o{ MACRO_RECORDS : updates
    AI_PREDICTIONS ||--o{ ORDERS : triggers
```

---

## 2. ĐẶC TẢ CHI TIẾT CÁC SCHEMA & BẢNG DỮ LIỆU

Cơ sở dữ liệu được triển khai trên **PostgreSQL 16** kích hoạt 2 extensions quan trọng:
```sql
CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;
CREATE EXTENSION IF NOT EXISTS vector CASCADE;
```

---

### 2.1. Phân hệ Thị trường & Chuỗi Thời gian (Market & Time-Series)

#### Bảng `instruments` (Danh mục công cụ tài chính)
Lưu thông tin định danh của các cặp giao dịch hoặc tài sản.
```sql
CREATE TABLE instruments (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(32) NOT NULL UNIQUE,          -- Ví dụ: BTC/USDT, EUR/USD, AAPL
    base_asset VARCHAR(16) NOT NULL,              -- BTC, EUR, AAPL
    quote_asset VARCHAR(16) NOT NULL,             -- USDT, USD
    asset_class VARCHAR(16) NOT NULL,             -- CRYPTO_SPOT, FOREX, STOCK
    exchange VARCHAR(32) NOT NULL,                -- BINANCE, BYBIT, FOREX_COM
    price_precision INT NOT NULL DEFAULT 2,       -- Số chữ số thập phân giá
    quantity_precision INT NOT NULL DEFAULT 4,    -- Số chữ số thập phân khối lượng
    min_quantity NUMERIC(24, 8) NOT NULL,         -- Khối lượng tối thiểu được đặt
    min_notional NUMERIC(24, 8) NOT NULL,         -- Giá trị tối thiểu của lệnh (VD: 5 USDT)
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_instruments_class ON instruments(asset_class, is_active);
```

#### Bảng `market_candles` (Hypertable nến OHLCV)
Lưu dữ liệu nến đa khung thời gian. Bảng này được chuyển thành TimescaleDB Hypertable để tối ưu hóa nén và phân vùng thời gian.
```sql
CREATE TABLE market_candles (
    instrument_id INT NOT NULL REFERENCES instruments(id),
    timeframe VARCHAR(8) NOT NULL,                -- 1m, 5m, 15m, 1h, 4h, 1d
    bucket TIMESTAMPTZ NOT NULL,                  -- Thời gian bắt đầu cây nến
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

-- Kích hoạt TimescaleDB Hypertable phân vùng theo bucket
SELECT create_hypertable('market_candles', 'bucket', if_not_exists => TRUE);

-- Thiết lập nén dữ liệu cho nến cũ hơn 7 ngày
ALTER TABLE market_candles SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'instrument_id, timeframe',
    timescaledb.compress_orderby = 'bucket DESC'
);
SELECT add_compression_policy('market_candles', INTERVAL '7 days');
```

---

### 2.2. Phân hệ Tin tức, Xã hội & Vector Embeddings

#### Bảng `news_articles` (Lưu tin tức thô và đã chuẩn hóa)
```sql
CREATE TABLE news_articles (
    id BIGSERIAL PRIMARY KEY,
    source VARCHAR(64) NOT NULL,                  -- COINDESK, COINTELEGRAPH, RSS_FEED
    external_id VARCHAR(128),                     -- Unique ID từ nguồn gốc
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    summary TEXT,
    content TEXT,
    author VARCHAR(128),
    sentiment_score NUMERIC(5, 4),                -- Từ -1.0000 đến +1.0000
    impact_level VARCHAR(16) DEFAULT 'MEDIUM',    -- LOW, MEDIUM, HIGH, CRITICAL
    published_at TIMESTAMPTZ NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_news_published ON news_articles(published_at DESC);
CREATE INDEX idx_news_impact ON news_articles(impact_level, published_at DESC);
```

#### Bảng `news_embeddings` (Lưu vector ngữ nghĩa bằng pgvector)
Phục vụ tác vụ chống trùng lặp tin tức (Semantic Deduplication) và truy hồi thông tin khi thị trường biến động.
```sql
CREATE TABLE news_embeddings (
    article_id BIGINT PRIMARY KEY REFERENCES news_articles(id) ON DELETE CASCADE,
    embedding vector(384) NOT NULL,               -- Vector 384 dimensions từ BGE-small-en-v1.5
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Tạo Index HNSW để tìm kiếm lân cận cực nhanh (Cosine Distance)
CREATE INDEX idx_news_embeddings_hnsw ON news_embeddings USING hnsw (embedding vector_cosine_ops);
```

#### Bảng `macro_events` (Lịch và Sự kiện Kinh tế Vĩ mô)
```sql
CREATE TABLE macro_events (
    id SERIAL PRIMARY KEY,
    name VARCHAR(64) NOT NULL,                    -- CPI, FOMC, NFP, FED_RATE
    country VARCHAR(8) NOT NULL DEFAULT 'USD',    -- USD, EUR, GBP
    period VARCHAR(32),                           -- Oct 2026
    event_timestamp TIMESTAMPTZ NOT NULL,
    previous_value NUMERIC(12, 4),
    forecast_value NUMERIC(12, 4),
    actual_value NUMERIC(12, 4),
    revised_value NUMERIC(12, 4),
    impact_rating VARCHAR(16) NOT NULL,           -- LOW, MEDIUM, HIGH
    status VARCHAR(16) NOT NULL DEFAULT 'UPCOMING', -- UPCOMING, RELEASED, DELAYED
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_macro_time ON macro_events(event_timestamp, status);
```

---

### 2.3. Phân hệ Trí tuệ Nhân tạo & Dự báo (AI & Scenarios)

#### Bảng `ai_predictions` (Nhật ký dự báo của ML & Kịch bản LLM)
Đảm bảo tính chịu trách nhiệm (Auditability) của AI: Ghi lại chính xác mô hình nào dự đoán, lúc mấy giờ, dữ liệu đầu vào là gì và xác suất bao nhiêu.
```sql
CREATE TABLE ai_predictions (
    id BIGSERIAL PRIMARY KEY,
    instrument_id INT NOT NULL REFERENCES instruments(id),
    model_name VARCHAR(64) NOT NULL,              -- LightGBM_v1.2, GeminiFlash_Scenario
    model_version VARCHAR(32) NOT NULL,
    prediction_type VARCHAR(32) NOT NULL,         -- DIRECTIONAL_1H, REGIME_CLASSIFICATION, SCENARIO
    horizon VARCHAR(16) NOT NULL,                 -- 1h, 4h, 24h
    input_features_hash VARCHAR(64) NOT NULL,     -- SHA256 của snapshot features
    predicted_direction VARCHAR(16) NOT NULL,     -- BULLISH, BEARISH, NEUTRAL
    confidence_score NUMERIC(5, 4) NOT NULL,      -- Xác suất (0.0000 - 1.0000)
    invalidation_price NUMERIC(24, 8),            -- Mức giá hủy kịch bản
    target_price NUMERIC(24, 8),
    reasoning_summary TEXT,                       -- Luận điểm tóm tắt từ LLM
    tokens_consumed INT DEFAULT 0,
    cost_usd NUMERIC(10, 6) DEFAULT 0.000000,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_predictions_eval ON ai_predictions(instrument_id, created_at DESC);
```

---

### 2.4. Phân hệ Giao dịch & Quản lý Rủi ro (Trading & Risk Ledger)

#### Bảng `portfolios` (Tài khoản danh mục)
```sql
CREATE TABLE portfolios (
    id SERIAL PRIMARY KEY,
    name VARCHAR(64) NOT NULL,
    environment VARCHAR(16) NOT NULL,             -- PAPER_TRADING, LIVE_PRODUCTION
    exchange VARCHAR(32) NOT NULL,
    initial_balance NUMERIC(24, 8) NOT NULL,
    current_cash NUMERIC(24, 8) NOT NULL,
    locked_cash NUMERIC(24, 8) NOT NULL DEFAULT 0.0,
    currency VARCHAR(16) NOT NULL DEFAULT 'USDT',
    max_daily_loss_pct NUMERIC(5, 2) NOT NULL DEFAULT 3.00,  -- 3%
    max_drawdown_pct NUMERIC(5, 2) NOT NULL DEFAULT 7.00,    -- 7%
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### Bảng `positions` (Vị thế đang mở và đã đóng)
```sql
CREATE TABLE positions (
    id BIGSERIAL PRIMARY KEY,
    portfolio_id INT NOT NULL REFERENCES portfolios(id),
    instrument_id INT NOT NULL REFERENCES instruments(id),
    side VARCHAR(8) NOT NULL,                     -- BUY (Spot)
    status VARCHAR(16) NOT NULL DEFAULT 'OPEN',   -- OPEN, CLOSED, LIQUIDATED
    entry_price NUMERIC(24, 8) NOT NULL,
    quantity NUMERIC(24, 8) NOT NULL,
    allocated_capital NUMERIC(24, 8) NOT NULL,
    stop_loss_price NUMERIC(24, 8) NOT NULL,
    take_profit_price NUMERIC(24, 8),
    exit_price NUMERIC(24, 8),
    realized_pnl NUMERIC(24, 8) DEFAULT 0.0,
    commission_paid NUMERIC(24, 8) DEFAULT 0.0,
    opened_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at TIMESTAMPTZ
);
CREATE INDEX idx_positions_active ON positions(portfolio_id, status);
```

#### Bảng `orders` (Sổ lệnh Idempotent)
```sql
CREATE TABLE orders (
    id BIGSERIAL PRIMARY KEY,
    client_order_id VARCHAR(64) NOT NULL UNIQUE, -- SHA256 hoặc UUID sinh tất định chống trùng
    exchange_order_id VARCHAR(64),
    portfolio_id INT NOT NULL REFERENCES portfolios(id),
    instrument_id INT NOT NULL REFERENCES instruments(id),
    position_id BIGINT REFERENCES positions(id),
    type VARCHAR(16) NOT NULL,                   -- LIMIT, MARKET, STOP_LOSS_LIMIT
    side VARCHAR(8) NOT NULL,                    -- BUY, SELL
    status VARCHAR(24) NOT NULL DEFAULT 'PENDING',-- PENDING, SUBMITTED, FILLED, PARTIALLY_FILLED, CANCELED, REJECTED
    price NUMERIC(24, 8),
    stop_price NUMERIC(24, 8),
    quantity NUMERIC(24, 8) NOT NULL,
    filled_quantity NUMERIC(24, 8) NOT NULL DEFAULT 0.0,
    cumulative_quote_qty NUMERIC(24, 8) NOT NULL DEFAULT 0.0,
    rejection_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_orders_status ON orders(portfolio_id, status);
CREATE INDEX idx_orders_client_id ON orders(client_order_id);
```

#### Bảng `audit_logs` (Nhật ký kiểm toán hệ thống bất biến)
```sql
CREATE TABLE audit_logs (
    id BIGSERIAL PRIMARY KEY,
    actor VARCHAR(64) NOT NULL,                   -- SYSTEM, ADMIN, RISK_ENGINE, USER_123
    action VARCHAR(64) NOT NULL,                  -- KILL_SWITCH_TRIGGERED, ORDER_PLACED, RISK_LIMIT_CHANGED
    details JSONB NOT NULL,
    ip_address VARCHAR(45),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_audit_created ON audit_logs(created_at DESC);
```

---

## 3. CHÍNH SÁCH VÒNG ĐỜI DỮ LIỆU & RETENTION (DATA LIFECYCLE)

| Loại dữ liệu | Tần suất lưu | Thời gian lưu trữ (Retention) | Cơ chế xử lý khi hết hạn |
| :--- | :--- | :--- | :--- |
| **Nến 1m, 5m** | Liên tục | 90 ngày | Tự động drop các bucket cũ hơn 90 ngày (`drop_chunks`) vì nến 1h, 1d đã được tính toán sẵn. |
| **Nến 1h, 1d** | Định kỳ | **Vĩnh viễn (Forever)** | Nén TimescaleDB sau 7 ngày (tiết kiệm 90% dung lượng đĩa). |
| **Orderbook L2 Snapshots** | 1 snapshot / 10s | 14 ngày | Xóa định kỳ qua Scheduled Worker (chỉ giữ nến và volume). |
| **Tin tức & Embeddings** | Realtime | 180 ngày | Lưu trữ vĩnh viễn tin tức mức `CRITICAL` và `HIGH`; gạt bỏ tin `LOW` sau 6 tháng. |
| **Sổ lệnh & Lịch sử Giao dịch** | Realtime | **Vĩnh viễn (Audit Requirement)** | Không bao giờ xóa để phục vụ đối soát thuế và backtest PnL. |
| **Audit Logs** | Realtime | Tối thiểu 3 năm | Partitioning theo từng tháng (`audit_logs_y2026m11`). |
