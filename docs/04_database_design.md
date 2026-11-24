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

    PORTFOLIOS ||--o{ MEME_CONFIGS : configures
    PORTFOLIOS ||--o{ MEME_WALLETS : controls
    MEME_WALLETS ||--o{ MEME_POSITIONS : holds
    MEME_TOKENS ||--o{ MEME_SAFETY_AUDITS : audited_by
    MEME_TOKENS ||--o{ MEME_POSITIONS : targeted_by
    MEME_TOKENS ||--o{ MEME_SOCIAL_SIGNALS : detected_in
```

---

## 2. ĐẶC TẢ CHI TIẾT CÁC SCHEMA & BẢNG DỮ LIỆU

Cơ sở dữ liệu được triển khai trên **PostgreSQL 16** kích hoạt 2 extensions quan trọng:
```sql
CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;
CREATE EXTENSION IF NOT EXISTS vector CASCADE;
CREATE EXTENSION IF NOT EXISTS pgcrypto CASCADE;
```

---

### 2.0. Phân hệ Quản trị Người dùng & Xác thực Dashboard (Users & Authentication)

#### Bảng `users` (Tài khoản người dùng đăng nhập Dashboard)
```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(64) NOT NULL UNIQUE,
    email VARCHAR(128) NOT NULL UNIQUE,
    hashed_password VARCHAR(255) NOT NULL,        -- Argon2id hoặc Bcrypt
    role VARCHAR(32) NOT NULL DEFAULT 'TRADER',   -- ADMIN, OPERATOR, VIEWER
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    two_factor_secret VARCHAR(128),               -- Khóa bí mật TOTP (Google Authenticator)
    is_two_factor_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    telegram_chat_id BIGINT UNIQUE,               -- Liên kết tài khoản Telegram để nhận cảnh báo và duyệt lệnh
    last_login_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_users_role ON users(role, is_active);
CREATE INDEX idx_users_telegram ON users(telegram_chat_id);
```

#### Bảng `user_sessions` (Phiên làm việc & Quản lý Token)
```sql
CREATE TABLE user_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    refresh_token_hash VARCHAR(255) NOT NULL,
    ip_address VARCHAR(45),
    user_agent TEXT,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_sessions_user ON user_sessions(user_id, expires_at);

#### Bảng `watchlists` & `watchlist_items` (Danh sách theo dõi tùy chọn của người dùng)
```sql
CREATE TABLE watchlists (
    id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(64) NOT NULL DEFAULT 'Default Watchlist',
    description TEXT,
    is_default BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE watchlist_items (
    id BIGSERIAL PRIMARY KEY,
    watchlist_id INT NOT NULL REFERENCES watchlists(id) ON DELETE CASCADE,
    instrument_id INT REFERENCES instruments(id) ON DELETE CASCADE,
    custom_notes TEXT,
    alert_on_breakout BOOLEAN NOT NULL DEFAULT TRUE,
    alert_on_volume_spike BOOLEAN NOT NULL DEFAULT TRUE,
    alert_on_fandom_spike BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    added_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (watchlist_id, instrument_id)
);
CREATE INDEX idx_watchlist_items_active ON watchlist_items(watchlist_id, is_active);
```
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

#### Bảng `user_coin_advisories` (Bản đề xuất phương án hai chiều Cơ hội - Rủi ro)
Lưu trữ toàn bộ các phương án phân tích 2 chiều đã được AI tạo ra và gửi tới người dùng qua Telegram hoặc Dashboard.
```sql
CREATE TABLE user_coin_advisories (
    id BIGSERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(id),
    instrument_id INT NOT NULL REFERENCES instruments(id),
    trigger_signal_type VARCHAR(64) NOT NULL,     -- BREAKOUT, VOLUME_SPIKE, RSI_DIVERGENCE, FANDOM_SPIKE, ON_DEMAND_QUERY
    current_price NUMERIC(36, 18) NOT NULL,
    -- Phương án 1: Cơ hội tăng giá
    bullish_probability NUMERIC(5, 4) NOT NULL,   -- Xác suất (0.0000 - 1.0000)
    bullish_entry_low NUMERIC(36, 18) NOT NULL,
    bullish_entry_high NUMERIC(36, 18) NOT NULL,
    bullish_tp1 NUMERIC(36, 18) NOT NULL,
    bullish_tp2 NUMERIC(36, 18),
    bullish_risk_reward_ratio NUMERIC(6, 2),      -- Ví dụ 2.40
    bullish_thesis TEXT NOT NULL,
    -- Phương án 2: Rủi ro giảm giá & Phòng thủ
    bearish_risks_summary TEXT NOT NULL,
    invalidation_price NUMERIC(36, 18) NOT NULL,  -- Mức giá hủy kịch bản
    mandatory_stop_loss NUMERIC(36, 18) NOT NULL,
    worst_case_drawdown_pct NUMERIC(5, 2),        -- Ví dụ -12.5%
    -- Khuyến nghị hành động cụ thể
    actionable_advice TEXT NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'DELIVERED', -- DELIVERED, APPROVED, REJECTED, EXPIRED
    delivered_via VARCHAR(16) NOT NULL DEFAULT 'TELEGRAM', -- TELEGRAM, DASHBOARD
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_advisories_user_time ON user_coin_advisories(user_id, created_at DESC);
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

---

### 2.5. Phân hệ Meme Coin & On-Chain Intelligence (Info-Driven Strategy)

#### Bảng `meme_configs` (Cấu hình thông số vốn & an toàn)
Lưu trữ toàn bộ các tham số rủi ro, trần vốn và cơ chế chốt gốc của ví Meme, hỗ trợ cập nhật động qua API/Dashboard.
```sql
CREATE TABLE meme_configs (
    id SERIAL PRIMARY KEY,
    portfolio_id INT NOT NULL UNIQUE REFERENCES portfolios(id) ON DELETE CASCADE,
    meme_portfolio_total_cap NUMERIC(24, 8) NOT NULL DEFAULT 500.00,  -- Trần vốn tối đa cho ví Meme
    max_order_ticket_usd NUMERIC(24, 8) NOT NULL DEFAULT 30.00,      -- Giá trị tối đa cho 1 lệnh mua
    capital_recovery_profit_pct NUMERIC(5, 2) NOT NULL DEFAULT 80.00, -- % Lãi đạt để bán rút 100% gốc (VD: +80%)
    max_daily_meme_loss_usd NUMERIC(24, 8) NOT NULL DEFAULT 100.00,   -- Ngưỡng lỗ tối đa trong ngày
    hard_stop_loss_pct NUMERIC(5, 2) NOT NULL DEFAULT 25.00,          -- Cắt lỗ cứng tối đa (-25%)
    trailing_stop_moonbag_pct NUMERIC(5, 2) NOT NULL DEFAULT 20.00,   -- Trailing Stop cho phần Moonbag
    max_slippage_pct NUMERIC(5, 2) NOT NULL DEFAULT 5.00,             -- Trượt giá tối đa cho phép trên DEX
    min_safety_score INT NOT NULL DEFAULT 85,                         -- Điểm an toàn hợp đồng tối thiểu (0-100)
    is_market_warning_active BOOLEAN NOT NULL DEFAULT FALSE,          -- Cờ khóa tự động khi thị trường vĩ mô biến động
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### Bảng `meme_wallets` (Quản lý ví On-Chain tách biệt)
Quản lý các ví nóng On-chain độc lập cho từng chain (Solana, EVM/BSC, Base). Private key được mã hóa AES-256-GCM.
```sql
CREATE TABLE meme_wallets (
    id SERIAL PRIMARY KEY,
    portfolio_id INT NOT NULL REFERENCES portfolios(id),
    network VARCHAR(32) NOT NULL,                 -- SOLANA, BSC, BASE, ETHEREUM
    public_address VARCHAR(128) NOT NULL UNIQUE,
    encrypted_private_key TEXT NOT NULL,          -- AES-256-GCM
    current_sol_balance NUMERIC(24, 8) DEFAULT 0.0,
    current_usdt_balance NUMERIC(24, 8) DEFAULT 0.0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_meme_wallets_net ON meme_wallets(network, is_active);
```

#### Bảng `meme_tokens` & `meme_safety_audits` (Quản lý Token & Radar An Toàn Anti-Rug)
```sql
CREATE TABLE meme_tokens (
    id BIGSERIAL PRIMARY KEY,
    network VARCHAR(32) NOT NULL,
    contract_address VARCHAR(128) NOT NULL UNIQUE,
    symbol VARCHAR(32) NOT NULL,
    name VARCHAR(128) NOT NULL,
    dex_platform VARCHAR(32) NOT NULL,            -- PUMP_FUN, RAYDIUM, UNISWAP_V3
    liquidity_pool_address VARCHAR(128),
    initial_market_cap NUMERIC(24, 4),
    current_market_cap NUMERIC(24, 4),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE meme_safety_audits (
    id BIGSERIAL PRIMARY KEY,
    meme_token_id BIGINT NOT NULL REFERENCES meme_tokens(id) ON DELETE CASCADE,
    safety_score INT NOT NULL,                    -- Thang điểm 0 - 100
    is_lp_burned_or_locked BOOLEAN NOT NULL,
    lp_lock_duration_days INT DEFAULT 0,
    is_mint_renounced BOOLEAN NOT NULL,
    is_freeze_renounced BOOLEAN NOT NULL,
    buy_tax_pct NUMERIC(5, 2) NOT NULL DEFAULT 0.0,
    sell_tax_pct NUMERIC(5, 2) NOT NULL DEFAULT 0.0,
    top_10_holders_pct NUMERIC(5, 2) NOT NULL,
    is_honeypot BOOLEAN NOT NULL DEFAULT FALSE,
    is_sybil_dev_detected BOOLEAN NOT NULL DEFAULT FALSE,
    raw_audit_json JSONB,
    audited_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_safety_token ON meme_safety_audits(meme_token_id, safety_score);
```

#### Bảng `meme_positions` (Quản lý Vị thế & Vòng đời Moonbag)
Theo dõi vị thế từ khi mua đến khi rút gốc và gồng lãi Moonbag.
```sql
CREATE TABLE meme_positions (
    id BIGSERIAL PRIMARY KEY,
    wallet_id INT NOT NULL REFERENCES meme_wallets(id),
    meme_token_id BIGINT NOT NULL REFERENCES meme_tokens(id),
    status VARCHAR(32) NOT NULL DEFAULT 'INITIAL_ENTRY', -- INITIAL_ENTRY, PRINCIPAL_RECOVERED, MOONBAG_ACTIVE, CLOSED
    entry_price NUMERIC(36, 18) NOT NULL,
    initial_quantity NUMERIC(36, 18) NOT NULL,
    current_quantity NUMERIC(36, 18) NOT NULL,
    invested_usd NUMERIC(24, 8) NOT NULL,
    recovered_usd NUMERIC(24, 8) NOT NULL DEFAULT 0.0,    -- Số tiền gốc đã rút về
    realized_profit_usd NUMERIC(24, 8) NOT NULL DEFAULT 0.0,
    highest_price_observed NUMERIC(36, 18),               -- Phục vụ Trailing Stop
    hard_stop_loss_price NUMERIC(36, 18) NOT NULL,
    capital_recovery_price NUMERIC(36, 18) NOT NULL,      -- Giá kích hoạt rút 100% gốc
    opened_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    capital_recovered_at TIMESTAMPTZ,
    closed_at TIMESTAMPTZ
);
CREATE INDEX idx_meme_pos_status ON meme_positions(wallet_id, status);
```

#### Bảng `meme_social_signals` (Dữ liệu Động Lượng Fandom & NLP)
```sql
CREATE TABLE meme_social_signals (
    id BIGSERIAL PRIMARY KEY,
    meme_token_id BIGINT NOT NULL REFERENCES meme_tokens(id),
    source_platform VARCHAR(32) NOT NULL,         -- TELEGRAM, TWITTER, REDDIT
    channel_name VARCHAR(128) NOT NULL,
    mention_count_15m INT NOT NULL DEFAULT 1,
    velocity_spike_pct NUMERIC(8, 2) DEFAULT 0.0,
    narrative_category VARCHAR(64),               -- AI_MEME, ANIMAL, POLITICS, TIKTOK_TREND
    virality_score NUMERIC(5, 2) NOT NULL,        -- Điểm lan truyền (0.00 - 10.00)
    sentiment_score NUMERIC(5, 4),
    llm_thesis_summary TEXT,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_social_token_time ON meme_social_signals(meme_token_id, detected_at DESC);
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
