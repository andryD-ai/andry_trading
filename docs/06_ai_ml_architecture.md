# DOCUMENT 6: AI & MACHINE LEARNING ARCHITECTURE
## System: AI Trading Intelligence & Automated Trading Platform

---

## 1. NGUYÊN TẮC THIẾT KẾ AI / ML TRONG ĐỊNH LƯỢNG

Hệ thống tuân thủ triệt để các nguyên lý của **Marcos López de Prado**:
1. **Không coi LLM là cỗ máy dự báo giá (Price Predictor):** LLM không được huấn luyện để giải quyết bài toán chuỗi thời gian số học có độ nhiễu cao (High Noise-to-Signal Ratio). LLM chỉ được dùng để phân tích ngữ nghĩa, tóm tắt sự kiện bất thường và xây dựng kịch bản logic (Reasoning Engine).
2. **Loại bỏ rò rỉ dữ liệu (Information Leakage):** Mọi chỉ báo kỹ thuật, chuẩn hóa dữ liệu và trích xuất đặc trưng phải được tính toán hoàn toàn độc lập theo từng cửa sổ thời gian (No Look-ahead Bias).
3. **Gán nhãn bằng Phương pháp Triple-Barrier (Triple-Barrier Method):** Không sử dụng cách gán nhãn nhị phân cố định thời gian ($P_{t+k} > P_t$). Thay vào đó, gán nhãn dựa trên việc giá chạm vào rào cản trên (Take Profit), rào cản dưới (Stop Loss) hay hết thời gian nắm giữ (Vertical Barrier).
4. **Kỹ thuật Meta-Labeling:** Tách biệt bài toán thành 2 bước:
   - *Primary Model:* Mô hình Quant xác định chiều vị thế (Mua hay Không mua).
   - *Secondary Meta-Model (ML):* Dự đoán xác suất thành công của lệnh đó và quyết định tỷ trọng vốn (Bet Sizing).

---

## 2. QUY TRÌNH HUẤN LUYỆN & SUY LUẬN (ML PIPELINE)

```mermaid
flowchart TD
    subgraph "Tầng 1: Feature Engineering"
        Raw[Nến OHLCV & Volume] --> FracDiff[Fractional Differentiation (Đảm bảo tính dừng)]
        Raw --> Inds[Chỉ báo Động lượng & Biến động: ATR, RSI, Bollinger]
        Raw --> Imbal[Orderbook Microstructure Imbalance]
        FracDiff & Inds & Imbal --> FeatSet[Ma trận Đặc trưng Dừng]
    end

    subgraph "Tầng 2: Gán nhãn & Xác thực"
        FeatSet --> TripleBarrier[Triple Barrier Method (SL/TP dynamic theo ATR)]
        TripleBarrier --> PurgedCV[Purged & Embargoed K-Fold Cross Validation]
    end

    subgraph "Tầng 3: Mô hình ML Định lượng"
        PurgedCV --> LGBM[LightGBM Directional Classifier]
        FeatSet --> HMM[Hidden Markov Model (Regime Detection)]
    end

    subgraph "Tầng 4: LLM Macro Synthesis"
        News[Tin tức & Sự kiện Kinh tế] --> Filter[Local Deduplication & Embedding Filter]
        Filter --> Context[Compressed Rolling Context]
        Context --> LLM[Gemini Flash / Claude 3.5 (Scenario Analysis)]
    end

    subgraph "Tầng 5: Tổng hợp Tín hiệu Meta-Labeling"
        LGBM & HMM & LLM --> MetaEnsemble[Meta-Labeling Consensus Engine]
        MetaEnsemble --> FinalSignal[Candidate Signal với Độ tin cậy Calibrated]
    end
```

---

## 3. CHI TIẾT CÁC MÔ HÌNH HỌC MÁY (QUANT & STATISTICAL ML)

### 3.1. Fractional Differentiation (Vi phân Bậc phân số)
- **Vấn đề của tài chính:** Lấy sai phân bậc 1 ($\Delta P_t = P_t - P_{t-1}$) làm chuỗi giá có tính dừng (stationary) nhưng làm mất sạch trí nhớ dài hạn (memory).
- **Giải pháp:** Sử dụng vi phân bậc phân số với hệ số $d \in (0, 1)$ sao cho vượt qua bài kiểm tra ADF Test ($p\text{-value} < 0.05$) với giá trị $d$ nhỏ nhất, bảo tồn tối đa thông tin chuỗi lịch sử.

### 3.2. Mô hình Phân loại Xu hướng (LightGBM Directional Predictor)
- **Kiến trúc:** Gradient Boosted Decision Trees (LightGBM).
- **Bộ đặc trưng (Features):**
  - Biến động chuẩn hóa qua ATR (ATR Normalized Volatility).
  - Tỷ lệ mất cân bằng sổ lệnh (Orderbook Depth Ratio).
  - Khoảng cách giá đến các đường EMA quan trọng ($20, 50, 200$).
  - Chỉ số RSI và RSI Slope.
  - Chế độ thị trường (Regime: Ranging, Trending, Volatile Shock).
- **Hiệu chuẩn xác suất (Probability Calibration):**
  - Sử dụng **Isotonic Regression** hoặc **Platt Scaling** để đảm bảo điểm xác suất đầu ra phản ánh chính xác tỷ lệ thắng thực tế.

---

## 4. CHIẾN LƯỢC TỐI ƯU HÓA TOKEN & NGỮ CẢNH LLM (COST OPTIMIZATION)

Để đảm bảo chi phí LLM **dưới $\$0.05$ / tài sản / ngày**, hệ thống triển khai phễu lọc 4 tầng (4-tier Funnel):

```
[100% Raw Feeds: Hàng nghìn tin tức, tweet, tin Telegram mỗi ngày]
                          │
                          ▼
  ┌────────────────────────────────────────────────────────┐
  │ TẦNG 1: Regex & Blacklist Filter (Drop 60% rác & spam) │
  └───────────────────────┬────────────────────────────────┘
                          ▼
  ┌────────────────────────────────────────────────────────┐
  │ TẦNG 2: Local Embeddings & Semantic Deduplication      │
  │ - Model: BGE-small-en-v1.5 (Chạy CPU miễn phí)         │
  │ - Ngưỡng Cosine Similarity >= 0.85 ➔ Bỏ qua tin trùng  │
  │ (Drop thêm 30% tin viết lại)                           │
  └───────────────────────┬────────────────────────────────┘
                          ▼
  ┌────────────────────────────────────────────────────────┐
  │ TẦNG 3: Rolling Market Context Aggregator (In-Memory)  │
  │ - Nén tin tức thành Bullet Points 1 dòng               │
  │ - Chỉ giữ các tin có Impact = HIGH hoặc CRITICAL       │
  └───────────────────────┬────────────────────────────────┘
                          ▼
  ┌────────────────────────────────────────────────────────┐
  │ TẦNG 4: Trigger-Based Frontier LLM Invocation          │
  │ - Chỉ gọi LLM khi:                                     │
  │   1. Có tin vĩ mô cực lớn (CPI, FOMC vừa công bố)      │
  │   2. Biến động giá vượt 3 độ lệch chuẩn (3-Sigma Vol)  │
  │   3. Tần suất định kỳ tối đa: 1 lần mỗi 4 tiếng / mã   │
  │ - Nhà cung cấp chính: Gemini 1.5 Flash (Giá rẻ, JSON)  │
  │ - Quản lý Khóa API: Key Rotation Pool (Tự xoay vòng    │
  │   khóa khi dính 429/Hết Quota, không gián đoạn)       │
  │ - Lộ trình giá rẻ: DeepSeek API & Self-host Vast.ai    │
  └────────────────────────────────────────────────────────┘
```

### Prompt Template Chuẩn Hóa Đề Xuất Kịch Bản Hai Chiều (Dual-Scenario JSON Schema)
```json
{
  "symbol": "BTC/USDT",
  "market_regime": "TRENDING_BULLISH",
  "macro_sentiment_score": 0.65,
  "key_drivers": [
    "Dữ liệu CPI thấp hơn kỳ vọng 0.2%, giảm áp lực lãi suất",
    "Dòng tiền tổ chức tiếp tục mua ròng thông qua ETF"
  ],
  "bullish_opportunity": {
    "probability": 0.68,
    "entry_range": [67200.0, 67800.0],
    "target_tp1": 71500.0,
    "target_tp2": 74000.0,
    "risk_reward_ratio": 2.4,
    "thesis": "Giá giữ vững vùng hỗ trợ EMA50 khung 4h kết hợp volume breakout"
  },
  "downside_risks": {
    "probability": 0.32,
    "resistance_zones": [68500.0, 69000.0],
    "invalidation_price": 65800.0,
    "mandatory_stop_loss": 65200.0,
    "worst_case_drawdown_pct": -4.2,
    "key_risk_factors": [
      "Vùng cản tâm lý 69k có tường bán lớn từ thợ đào",
      "Rủi ro quét râu thanh lý trước giờ Mỹ mở phiên"
    ]
  },
  "actionable_advice": {
    "unpositioned_trader": "Chờ nến 1h đóng nến trên 67.8k hoặc rải lệnh thăm dò 30% tại 67.2k",
    "positioned_trader": "Nâng Stop Loss lên 66.5k để bảo toàn lợi nhuận nếu đã mua từ vùng 65k"
  }
}
```

---

## 5. ĐÁNH GIÁ MÔ HÌNH & PHÁT HIỆN BIẾN ĐỘNG TRÔI DẠT (MODEL EVALUATION & DRIFT)

### 5.1. Chỉ số Đánh giá Định lượng Bắt buộc
Mỗi phiên bản mô hình ML được đánh giá dựa trên:
1. **Directional Accuracy:** Tỷ lệ đoán đúng chiều biến động.
2. **Sharpe Ratio & Sortino Ratio:** Đảm bảo lợi nhuận bù đắp rủi ro biến động âm.
3. **Profit Factor:** $\frac{\text{Tổng tiền thắng}}{\text{Tổng tiền thua}} \ge 1.5$.
4. **Max Drawdown (MDD):** Mức sụt giảm tối đa từ đỉnh tài khoản trong toàn bộ giai đoạn test không được vượt quá $10\%$.

### 5.2. Phát hiện Trôi dạt Mô hình (Model Drift Detection)
- Sử dụng bài kiểm tra thống kê **Kolmogorov-Smirnov (KS-Test)** và **Population Stability Index (PSI)** trên phân phối của các đặc trưng đầu vào (Features Distribution) theo chu kỳ hàng tuần.
- Nếu $\text{PSI} > 0.25$, hệ thống cảnh báo **Data Drift** và tự động gắn cờ yêu cầu tái huấn luyện mô hình (Retraining Pipeline).
