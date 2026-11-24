# DOCUMENT 1: PRODUCT REQUIREMENT DOCUMENT (PRD)
## Project: AI Trading Intelligence & Automated Trading Platform (`trading-warning`)

---

## 1. TỔNG QUAN SẢN PHẨM (PRODUCT OVERVIEW)

### 1.1. Tầm nhìn Sản phẩm (Vision Statement)
Xây dựng một nền tảng **Trading Intelligence & Quantitative AI Platform** thế hệ mới, có khả năng tự động hóa chu trình: từ thu thập đa nguồn dữ liệu (thị trường, tin tức, mạng xã hội, on-chain, kinh tế vĩ mô), làm sạch và chuẩn hóa, đến sử dụng Machine Learning định lượng và Large Language Models (LLM) để phân tích bối cảnh, xây dựng kịch bản thị trường, phát hiện cơ hội đầu tư, tạo tín hiệu giao dịch và quản trị rủi ro nghiêm ngặt.

### 1.2. Mục tiêu Cốt lõi (Core Objectives)
1. **Toàn diện về Dữ liệu:** Thu thập và chuẩn hóa dữ liệu realtime, near-realtime và lịch sử từ đa tài sản (Crypto, Forex, Stocks, Meme coins, New listings).
2. **Tách bạch Trách nhiệm AI:** Kết hợp mô hình định lượng (Quant Models) với Statistical ML để dự đoán và phân loại xu hướng, trong khi LLM chỉ tập trung vào tổng hợp thông tin, trích xuất sự kiện và giải thích luận điểm (Reasoning & Scenario Analysis).
3. **Quản trị Rủi ro Tối thượng (Risk-First Philosophy):** Mọi tín hiệu hay quyết định giao dịch bắt buộc phải qua Risk Engine tất định (Deterministic Risk Engine). Không một mô hình AI hay LLM nào được phép tự ý gửi lệnh ra sàn mà không vượt qua các chốt kiểm soát an toàn.
4. **Tối ưu Hóa Chi phí (Frugal AI Architecture):** Ngăn chặn lãng phí token LLM thông qua kiến trúc lọc 4 tầng (Rule -> Local Embeddings/SLM -> Context Compression -> Frontier LLM invocation).
5. **Khả năng Mở rộng:** Kiến trúc Adapter/Plugin cho phép thêm sàn giao dịch, nguồn tin, tài sản hoặc kênh thông báo mới mà không cần chỉnh sửa logic nghiệp vụ lõi.

---

## 2. CHÂN DUNG NGƯỜI DÙNG & USER STORIES

### 2.1. Phân loại Người dùng (User Personas)
- **Quant / Algorithmic Trader (Chuyên gia định lượng):** Cần hệ thống thu thập dữ liệu sạch, cơ chế backtesting không rò rỉ dữ liệu (No Look-ahead Bias), khả năng tùy biến chiến lược và theo dõi chỉ số rủi ro (Sharpe, Sortino, Max Drawdown).
- **Discretionary Trader (Nhà giao dịch bán tự động):** Cần dashboard realtime, tóm tắt tin tức vĩ mô, cảnh báo bất thường (Whale alert, Volume spike, Price breakout) và nhận đề xuất kịch bản qua Telegram để tự ra quyết định.
- **Meme Alpha Hunter (Nhà săn cơ hội Meme Coin):** Cần hệ thống lắng nghe cộng đồng (Telegram/X fandoms), radar lọc rác & chống Rugpull tự động, đề xuất các kèo Quick-Win cược nhỏ vốn an toàn, nhận thông báo rút gốc thần tốc và bảo vệ lãi Moonbag.
- **System Administrator / Risk Officer (Quản trị viên & Kiểm soát rủi ro):** Cần theo dõi sức khỏe hệ thống, chi phí API/LLM realtime, giám sát trạng thái tài khoản, và có quyền kích hoạt nút dừng khẩn cấp (**Kill Switch**) ngay lập tức khi phát hiện bất thường.

### 2.2. User Stories Chi tiết

#### Epic 1: Market Data & Intelligence Ingestion
- **US-1.1:** Là một Trader, tôi muốn hệ thống tự động cập nhật nến OHLCV, Orderbook L2 và Volume giao dịch theo thời gian thực từ các sàn CEX lớn (Binance, Bybit) để tôi luôn có dữ liệu thị trường mới nhất.
- **US-1.2:** Là một Trader, tôi muốn nhận thông báo khi có sự kiện kinh tế lớn (CPI, FOMC, NFP) kèm theo số liệu Actual, Forecast, Previous và độ lệch so với kỳ vọng để điều chỉnh vị thế kịp thời.
- **US-1.3:** Là một Trader, tôi muốn hệ thống tự động quét các channel Telegram và trang tin tức uy tín, phân loại tin tức liên quan đến tài sản trong Watchlist và đánh giá mức độ ảnh hưởng (Bullish/Bearish/Neutral).

#### Epic 2: AI & Quantitative Analysis
- **US-2.1:** Là một Trader, tôi muốn hệ thống phân tích xu hướng đa khung thời gian (15m, 1h, 4h, 1D) kết hợp chế độ thị trường (Market Regime: Trending, Ranging, High Volatility) để không giao dịch ngược xu hướng chính.
- **US-2.2:** Là một Trader, tôi muốn LLM tạo ra các kịch bản thị trường (Bull/Bear scenarios) với các vùng giá vô hiệu hóa (Invalidation Level) cụ thể kèm theo luận điểm hỗ trợ minh bạch.
- **US-2.3:** Là một Admin, tôi muốn hệ thống tự động nén ngữ cảnh và chỉ gọi LLM đắt tiền khi có biến động bất thường để kiểm soát chi phí token hàng tháng.
- **US-2.4:** Là một Trader, tôi muốn có thể đăng ký theo dõi các coin cụ thể (Custom Watchlist), để khi xuất hiện tín hiệu, hệ thống sẽ phân tích và gửi ngay bản đề xuất phương án hai chiều (cả cơ hội tăng giá lẫn rủi ro giảm giá kèm ngưỡng vô hiệu hóa kịch bản) qua Telegram hoặc Dashboard.

#### Epic 3: Strategy & Trading Execution
- **US-3.1:** Là một Trader, tôi muốn hệ thống hỗ trợ chế độ Paper Trading (giao dịch tiền ảo giả lập) với mô phỏng trượt giá (slippage) và phí sàn để kiểm nghiệm chiến lược trước khi bỏ tiền thật.
- **US-3.2:** Là một Trader, tôi muốn hệ thống tự động tính toán khối lượng vào lệnh (Position Size) dựa trên mức rủi ro tối đa cố định (ví dụ: tối đa 1-2% tổng vốn cho mỗi giao dịch).
- **US-3.3:** Là một Trader, tôi muốn mọi lệnh mở vị thế bắt buộc phải gắn kèm Stop Loss được sàn xác nhận thành công trước khi lệnh mở vị thế có hiệu lực.

#### Epic 4: Risk Management & Safety
- **US-4.1:** Là một Risk Officer, tôi muốn hệ thống tự động dừng mọi hoạt động mở vị thế mới khi tổng mức thua lỗ trong ngày đạt ngưỡng tối đa cho phép (Daily Loss Limit).
- **US-4.2:** Là một Risk Officer, tôi muốn có nút Kill Switch 1 chạm trên Dashboard và qua lệnh bí mật trên Telegram Bot để hủy ngay toàn bộ lệnh chờ và đóng các vị thế đang mở trong trường hợp khẩn cấp.
- **US-4.3:** Là một System Admin, tôi muốn hệ thống liên tục chạy tiến trình đối soát (Reconciliation) giữa sổ lệnh nội bộ và trạng thái thực tế trên sàn để phát hiện sai lệch ngay lập tức.

---

## 3. YÊU CẦU CHỨC NĂNG (FUNCTIONAL REQUIREMENTS)

### FR-1: Thu thập Dữ liệu Đa nguồn (Data Ingestion)
- **FR-1.1:** Hỗ trợ kết nối WebSocket và REST cho dữ liệu giá OHLCV, Ticker, Trades, Orderbook (L2) từ Binance Spot.
- **FR-1.2:** Thu thập dữ liệu tin tức qua RSS/API từ CoinDesk, Cointelegraph, Bloomberg/Yahoo Finance, Forex Factory Economic Calendar.
- **FR-1.3:** Thu thập tin nhắn từ các kênh Telegram công khai/cấu hình thông qua Telegram Client API (Telethon/Pyrogram), phân loại tin đồn, tin chính thức và ý kiến cá nhân.
- **FR-1.4:** Thiết kế Adapter Plugin chuẩn hóa mọi nguồn dữ liệu về một cấu trúc `StandardMarketEvent`, `StandardNewsEvent`, `StandardMacroEvent`.
- **FR-1.5:** Cơ chế xử lý lỗi: Exponential Backoff Retry, Rate Limiter (Token Bucket), và Circuit Breaker tự ngắt khi nguồn lỗi liên tục quá 5 lần.

### FR-2: Phân tích Dữ liệu & Xử lý Ngữ cảnh (Data Processing & Intelligence)
- **FR-2.1:** Loại bỏ tin tức trùng lặp ngữ nghĩa sử dụng kỹ thuật Vector Embeddings và ngưỡng tương đồng Cosine Similarity (threshold $\ge 0.85$).
- **FR-2.2:** Phân loại cảm xúc thị trường (Sentiment Scoring) từ thang đo $-1.0$ (Cực kỳ tiêu cực) đến $+1.0$ (Cực kỳ tích cực).
- **FR-2.3:** Cơ chế nén ngữ cảnh thị trường động (Rolling Market Context Summarization) tổng hợp các sự kiện trong cửa sổ 1h, 4h, 24h.

### FR-3: AI & Quantitative Engine
- **FR-3.1:** Tính toán các chỉ báo kỹ thuật cơ bản và nâng cao: EMA, ATR, RSI, Bollinger Bands, Volume Profile, Orderbook Imbalance.
- **FR-3.2:** Phát hiện chế độ thị trường (Market Regime Detection) phân biệt trạng thái Đi ngang (Mean-reverting) và Có xu hướng (Trend-following).
- **FR-3.3:** Mô hình ML phân loại hướng giá (Directional Classification) sử dụng LightGBM/XGBoost được huấn luyện trên các đặc trưng không có rò rỉ dữ liệu (Purged K-Fold).
- **FR-3.4:** LLM Synthesizer tạo báo cáo phân tích kịch bản: luận điểm tăng, luận điểm giảm, xác suất tham khảo và vùng giá kích hoạt (Trigger/Invalidation price).

### FR-4: Quản lý Rủi ro & Chiến lược (Risk & Strategy Engine)
- **FR-4.1:** **Nguyên tắc mặc định:** Chỉ hỗ trợ Spot Trading (không đòn bẩy). Chế độ Margin/Futures mặc định tắt hoàn toàn.
- **FR-4.2:** Kiểm tra điều kiện tiên quyết trước khi đặt lệnh (Pre-trade checks):
  - Số dư khả dụng $\ge$ Khối lượng lệnh.
  - Tỷ trọng phân bổ cho một tài sản không vượt quá giới hạn cấu hình (ví dụ: max 15% NAV).
  - Tỷ lệ Spread hiện tại không vượt quá ngưỡng cho phép (tránh trượt giá khi thanh khoản mỏng).
  - Khoảng cách Stop Loss hợp lệ (nằm ngoài vùng nhiễu động ATR).
- **FR-4.3:** Thực thi Stop Loss bắt buộc: Đặt lệnh kèm OCO (One-Cancels-the-Other) hoặc Conditional Stop Market. Nếu sàn không chấp nhận Stop Loss, lệnh mở vị thế phải bị hủy ngay lập tức.
- **FR-4.4:** Cơ chế tự khóa hệ thống (Trading Suspension) khi:
  - Thua lỗ trong ngày vượt quá mức cho phép (ví dụ: 3% NAV).
  - Drawdown từ đỉnh vượt mức cấu hình (ví dụ: 7% NAV).
  - Mất kết nối WebSocket dữ liệu giá quá 30 giây.
  - Phát hiện bất thường trong quá trình đối soát lệnh (Reconciliation Discrepancy).

### FR-5: Thực thi Lệnh & Giả lập (Execution & Paper Trading)
- **FR-5.1:** Hỗ trợ 4 chế độ vận hành:
  - `MANUAL`: Chỉ hiển thị tín hiệu và đề xuất trên Dashboard, người dùng tự đặt lệnh.
  - `SIGNAL_ADVISORY`: Gửi tín hiệu kèm nút bấm "Duyệt / Từ chối" qua Telegram/Dashboard.
  - `SEMI_AUTO`: Tự động mở vị thế dựa trên tín hiệu đạt chuẩn, người dùng can thiệp đóng lệnh hoặc điều chỉnh.
  - `FULL_AUTO`: Tự động hoàn toàn từ mở lệnh, dời Stop Loss (Trailing Stop) đến chốt lời theo kế hoạch.
- **FR-5.2:** Engine Paper Trading với sổ lệnh giả lập tính toán chính xác chi phí Maker/Taker fee và mô phỏng trượt giá dựa trên độ sâu Orderbook.
- **FR-5.3:** Tính bất biến và định danh lệnh: Mọi lệnh tạo ra phải mang một `clientOrderId` sinh ra theo quy tắc tất định kết hợp khóa Idempotency Key để chống trùng lặp.

### FR-6: Kênh Tương Tác & Quản Trị Cấu Hình (Telegram Primary & Authenticated Dashboard)
- **FR-6.1 (Kênh Vận Hành Chính - Telegram Interactive Bot):** 
  - Đóng vai trò là **kênh giao tiếp và vận hành thời gian thực chính (Primary Operational Interface)** giữa hệ thống và người dùng.
  - Nhận thông báo tín hiệu đầu tư tức thời kèm biểu đồ và nút bấm duyệt 2 chiều (`[DUYỆT VÀO LỆNH]`, `[TỪ CHỐI]`).
  - Nhận cảnh báo rủi ro khẩn cấp: Lá chắn bão thị trường (`MARKET_VOLATILITY_WARNING`), cảnh báo cá mập xả hàng, cảnh báo thoát lệnh sớm.
  - Xác nhận khớp lệnh thành công, cập nhật số dư và PnL theo thời gian thực.
  - Tiếp nhận các lệnh điều khiển từ xa bảo mật: `/status`, `/positions`, `/kill_switch <TOKEN>`, `/risk_report`, `/meme_resume`.
- **FR-6.2 (Trung Tâm Quản Trị Cấu Hình - Authenticated Web Dashboard):**
  - Đóng vai trò là **bảng điều khiển cấu hình và phân tích chuyên sâu (Configuration & Monitoring Console)**.
  - **Bắt buộc đăng nhập tài khoản:** Xác thực bằng JWT, mật khẩu băm chuẩn Argon2/Bcrypt, hỗ trợ xác thực 2 lớp (2FA TOTP). Phân quyền RBAC (Admin, Operator, Viewer).
  - Giao diện quản trị cấu hình: Cấu hình tham số rủi ro danh mục Spot và Meme (`meme_configs`), quản lý danh sách API Key xoay vòng (Gemini, DeepSeek, Vast.ai), quản lý danh sách ví nóng On-chain (`meme_wallets`), nạp/rút và cấu hình ngưỡng cảnh báo.
  - Biểu đồ tài chính TradingView Lightweight Charts, bảng Watchlist, nhật ký kiểm toán hệ thống (Audit Logs), widget theo dõi chi phí LLM và token thời gian thực.

### FR-7: Phân Hệ Săn Alpha Meme Coin Theo Thông Tin (Meme Coin Intelligence & Strategy)
- **FR-7.1 (Tách Biệt Ví & Quản Trị Vốn Cố Định):** Sử dụng các ví On-chain chuyên dụng (`meme_wallets`), hoàn toàn cô lập khỏi tài khoản CEX Spot. Tổng trần vốn ví Meme (`meme_portfolio_total_cap`) và trần vé vào lệnh (`max_order_ticket_usd`, \$30 - \$50) được lưu trữ trong DB và cấu hình động trên Dashboard.
- **FR-7.2 (Lá Chắn Bão Thị Trường - Market Volatility Shield):** Tự động phát hiện biến động vĩ mô (BTC giảm $\ge 3\%$ trong 60m hoặc trước/sau 2h tin CPI/FOMC/NFP) để bật cờ `is_market_warning_active = TRUE`, lập tức cấm quét và từ chối mở kèo Meme mới.
- **FR-7.3 (Radar An Toàn Hợp Đồng & Thanh Khoản):** Tự động kiểm tra qua GoPlus & RugCheck API (100% LP Burned/Locked, Mint/Freeze Authority = None, Tax $\le 1\%$, Top 10 Holders $\le 25\%$, loại trừ ví Dev xả ngầm). Chỉ chấp thuận khi điểm an toàn $\ge 85/100$.
- **FR-7.4 (Kiểm Duyệt Hai Lớp Human-In-The-Loop):** Tuyệt đối không tự động swap token khi chưa có sự xác nhận của Admin. Gửi bản đề xuất chi tiết lên Telegram Bot có nút `[DUYỆT VÀO LỆNH]` và `[TỪ CHỐI]` kèm bộ đếm ngược 10 phút.
- **FR-7.5 (Thu Hồi 100% Gốc Thần Tốc & Bảo Vệ Moonbag):** Tự động bán phần token tương ứng để thu hồi toàn bộ vốn gốc ban đầu khi đạt mức lãi mục tiêu (+80%), chuyển phần còn lại sang trạng thái Moonbag (Free-roll). Kích hoạt radar phát hiện cá mập xả hàng lớn ($> 3\%$ Pool) hoặc giá tụt $> 15\%$ trong 1-3m để thoát hàng bảo vệ lợi nhuận.
- **FR-7.6 (Giám Sát Sau Khi Vào Lệnh & Thoát Lệnh Sớm):** Live Tracker quét liên tục 2-5s; nếu lượng thảo luận mạng xã hội nguội lạnh ($> 60\%$) hoặc xuất hiện tin FUD, gửi cảnh báo thoát lệnh sớm để bảo toàn vốn thay vì chờ chạm Stop Loss cứng.

### FR-8: Theo Dõi Coin Tùy Chọn & Đề Xuất Kịch Bản Hai Chiều (Custom Watchlist & Dual-Scenario Advisory)
- **FR-8.1 (Quản Lý Danh Sách Theo Dõi Đa Kênh):**
  - Người dùng có thể thêm/bớt coin vào danh sách theo dõi cá nhân thông qua Telegram (`/watch add <SYMBOL>`, `/watch remove <SYMBOL>`, `/watch list`) hoặc trên giao diện Web Dashboard.
  - Cho phép người dùng chủ động yêu cầu phân tích tức thời (`/predict <SYMBOL>`, `/analyze <SYMBOL>`, `/check <CA_MEME>`) bất cứ lúc nào (On-demand ad-hoc query).
- **FR-8.2 (Phát Hiện Tín Hiệu & Sinh Phương Án Hai Chiều Cơ Hội - Rủi Ro):**
  - Khi coin trong Watchlist xuất hiện tín hiệu kỹ thuật (Breakout, Volume Spike, MA Crossover, RSI Divergence) hoặc tin tức quan trọng, hệ thống tự động tổng hợp thành **Bản Đề Xuất Hai Chiều (Dual-Scenario Advisory)**:
    1. **Phương án Cơ hội (Bullish Scenario):** Luận điểm động lực (Drivers), vùng mua tham khảo (Entry Zone), các mốc chốt lời tiềm năng (TP1, TP2), tỷ lệ Lợi nhuận/Rủi ro (R:R Ratio $\ge 1:2$).
    2. **Phương án Rủi ro & Phòng thủ (Bearish & Downside Risk):** Các áp lực cản cứng, rủi ro vĩ mô/FUD, kịch bản giảm xấu nhất (Worst-case Drawdown), mức giá vô hiệu hóa kịch bản tăng (Invalidation Price) và mức Cắt lỗ bắt buộc (Mandatory Stop Loss).
    3. **Khuyến nghị Hành động Cụ thể:** Đề xuất giải ngân an toàn cho người chưa vào hàng và điểm dời Stop Loss bảo toàn lãi cho người đang nắm giữ.
- **FR-8.3 (Tương Tác & Phê Duyệt Nhanh Qua Telegram):**
  - Gửi bản tin định dạng trực quan về Telegram kèm các nút bấm tương tác: `[ ✅ DUYỆT MỞ LỆNH THĂM DÒ ]`, `[ 📊 XEM BIỂU ĐỒ ]`, `[ ❌ BỎ QUA ]`.

---

## 4. YÊU CẦU PHI CHỨC NĂNG (NON-FUNCTIONAL REQUIREMENTS)

### 4.1. Hiệu năng & Độ trễ (Performance & Latency)
- Độ trễ xử lý dữ liệu giá từ WebSocket sàn đến In-memory Bus: $\le 50\text{ ms}$.
- Thời gian từ khi nhận dữ liệu giá bất thường đến khi kích hoạt cảnh báo Telegram: $\le 1.5\text{ giây}$.
- Thời gian kiểm tra rủi ro (Risk Engine validation check): $\le 10\text{ ms}$.
- API Dashboard phản hồi các truy vấn thông thường: $\le 200\text{ ms}$ (95th percentile).

### 4.2. Độ sẵn sàng & Khả năng Phục hồi (Availability & Resilience)
- Hệ thống duy trì độ khả dụng $99.9\%$ trong giờ hoạt động thị trường.
- Tự động kết nối lại (Auto-reconnect) khi ngắt kết nối WebSocket trong vòng tối đa $3\text{ giây}$.
- Khi tiến trình bị restart đột ngột, hệ thống phải nạp lại toàn bộ trạng thái vị thế mở và tiếp tục tiến trình đối soát mà không để thất lạc bất kỳ lệnh nào.

### 4.3. Bảo mật Toàn diện (Security)
- Toàn bộ API Key/Secret của sàn giao dịch được mã hóa bằng AES-256-GCM với Master Key nạp qua biến môi trường an toàn.
- Cấm lưu trữ hoặc yêu cầu quyền Rút tiền (Withdrawal Permission) trên mọi API Key.
- Phân quyền truy cập Dashboard theo mô hình RBAC (Admin, Trader, Viewer) có xác thực JWT và hỗ trợ 2FA.
- Ghi nhật ký kiểm toán (Audit Log) bất biến cho toàn bộ các hành động: đặt lệnh, thay đổi cấu hình rủi ro, bấm nút Kill Switch.

---

## 5. BỘ TIÊU CHÍ CHẤP THUẬN (ACCEPTANCE CRITERIA)
1. **Dữ liệu:** Dữ liệu nến 1m, 5m, 1h của danh mục Watchlist không bị đứt đoạn quá 1 nến/ngày khi mạng ổn định; dữ liệu lỗi/trùng được phát hiện và loại bỏ $100\%$.
2. **Kiểm soát Chi phí LLM:** Tổng chi phí token LLM cho 1 tài sản theo dõi liên tục trong 1 ngày không vượt quá $\$0.05$ ở điều kiện thị trường thông thường.
3. **Thực thi Rủi ro:** $100\%$ các lệnh gửi qua Risk Engine đều có Stop Loss hợp lệ; không có bất kỳ trường hợp nào vi phạm giới hạn phân bổ vốn tối đa.
4. **Kill Switch:** Khi kích hoạt nút Kill Switch, toàn bộ các lệnh chờ phải bị hủy thành công trên sàn trong vòng $\le 2\text{ giây}$.
5. **Độ chính xác Đối soát:** Tiến trình Reconciliation phát hiện sự sai lệch giữa số dư nội bộ và sàn trong vòng tối đa 1 chu kỳ kiểm tra ($30\text{ giây}$) và tự động đưa hệ thống về trạng thái an toàn.
