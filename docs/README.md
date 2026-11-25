# AI TRADING INTELLIGENCE & AUTOMATED TRADING PLATFORM
## Technical Blueprint & Architecture Documentation Master Index

---

Chào mừng bạn đến với bộ tài liệu thiết kế kỹ thuật hoàn chỉnh cho dự án **AI Trading Intelligence & Automated Trading Platform (`trading-warning`)**. 

Toàn bộ hệ thống được thiết kế theo các tiêu chuẩn kỹ thuật khắt khe của ngành giao dịch tài chính định lượng (Quantitative Finance) và trí tuệ nhân tạo (AI/LLM), tuân thủ triệt để nguyên tắc **Risk-First** (Quản trị rủi ro tối thượng) và **Frugal AI Engineering** (Tối ưu hóa chi phí token).

---

## 1. MỤC LỤC TRỌN BỘ 12 TÀI LIỆU KỸ THUẬT

| STT | Tài liệu | Mô tả tóm tắt | Liên kết |
| :---: | :--- | :--- | :--- |
| **01** | **Product Requirement Document (PRD)** | Phân tích yêu cầu, User Stories, Functional & Non-functional Requirements, Tiêu chí nghiệm thu. | [01_product_requirement_document.md](file:///Users/alex/Documents/trading_warning/docs/01_product_requirement_document.md) |
| **02** | **Technical Architecture** | Kiến trúc Modular Monolith & Event-Driven, Component Diagram, Data Flow, Sequence Diagram, Deployment. | [02_technical_architecture.md](file:///Users/alex/Documents/trading_warning/docs/02_technical_architecture.md) |
| **03** | **Technology Stack Selection** | Đánh giá & lựa chọn Python 3.12, FastAPI, PostgreSQL 16 (TimescaleDB + pgvector), Redis 7, Next.js, LiteLLM. | [03_technology_stack.md](file:///Users/alex/Documents/trading_warning/docs/03_technology_stack.md) |
| **04** | **Database Design** | ERD tổng thể, chi tiết Schemas DDL, Hypertables, HNSW Vector Indexing, Data Lifecycle & Retention. | [04_database_design.md](file:///Users/alex/Documents/trading_warning/docs/04_database_design.md) |
| **05** | **Integration Architecture** | Thiết kế Adapter & Factory Pattern cho sàn CEX/DEX, tin tức, lịch vĩ mô, Telegram; Hướng dẫn 4 bước thêm sàn mới. | [05_integration_architecture.md](file:///Users/alex/Documents/trading_warning/docs/05_integration_architecture.md) |
| **06** | **AI & Machine Learning Architecture** | Pipeline Triple-Barrier, Purged K-Fold CV, LightGBM, Phễu lọc token 4 tầng cho LLM, Drift Detection. | [06_ai_ml_architecture.md](file:///Users/alex/Documents/trading_warning/docs/06_ai_ml_architecture.md) |
| **07** | **Trading & Risk Architecture** | FSM vòng đời lệnh & vị thế, 7 chốt kiểm soát rủi ro tiền giao dịch, Kill Switch $\le 2\text{s}$, Reconciliation Worker. | [07_trading_and_risk_architecture.md](file:///Users/alex/Documents/trading_warning/docs/07_trading_and_risk_architecture.md) |
| **08** | **Implementation Roadmap** | Lộ trình chi tiết từ Phase 0 đến Phase 6 (từ Nền tảng, MVP Core, AI Models, đến Production Scaling). | [08_implementation_roadmap.md](file:///Users/alex/Documents/trading_warning/docs/08_implementation_roadmap.md) |
| **09** | **Development Backlog** | Phân rã 8 Epics lớn, danh sách User Stories và Technical Tasks chi tiết kèm mức độ ưu tiên P0/P1/P2. | [09_development_backlog.md](file:///Users/alex/Documents/trading_warning/docs/09_development_backlog.md) |
| **10** | **Testing & Validation Strategy** | Kim tự tháp kiểm thử: Unit Test $\ge 90\%$, Integration Testcontainers, Walk-Forward Backtesting, Chaos Recovery. | [10_testing_strategy.md](file:///Users/alex/Documents/trading_warning/docs/10_testing_strategy.md) |
| **11** | **Cost Estimation & Sizing** | Dự toán chi phí chi tiết 3 mức: MVP Tiết kiệm ($\approx \$15 - \$25$/tháng), Production Vừa phải, và Enterprise. | [11_cost_estimation.md](file:///Users/alex/Documents/trading_warning/docs/11_cost_estimation.md) |
| **12** | **Meme Coin Intelligence & Strategy** | Săn Alpha Meme theo thông tin, Radar Anti-Rug, lá chắn bão thị trường, thu hồi vốn thần tốc và bảo vệ lãi Moonbag. | [12_meme_coin_intelligence_and_strategy.md](file:///Users/alex/Documents/trading_warning/docs/12_meme_coin_intelligence_and_strategy.md) |
| **13** | **System Progress & Verification Report** | Báo cáo tiến độ chi tiết, ma trận trạng thái các phân hệ, danh sách 8 bộ test tự động và đột phá kỹ thuật. | [13_system_progress_and_verification_report.md](file:///Users/alex/Documents/trading_warning/docs/13_system_progress_and_verification_report.md) |

---

## 2. NGUYÊN TẮC BẤT DI BẤT DỊCH CỦA HỆ THỐNG

1. **Deterministic Gatekeeper:** Risk Engine là cỗ máy tất định duy nhất có quyền cho phép hoặc từ chối đặt lệnh. AI/LLM không bao giờ được phép trực tiếp gửi lệnh ra sàn.
2. **Mandatory Stop Loss:** 100% lệnh mở vị thế phải được sàn xác nhận có Stop Loss đi kèm.
3. **No Look-ahead Bias:** Mọi khâu trích xuất đặc trưng và backtest định lượng đều phải tuân thủ nghiêm ngặt kỹ thuật Purged Cross-Validation.
4. **Token Cost Discipline:** Lọc 90% dữ liệu thô qua Rule và Local Embeddings trước khi gọi Frontier LLM, giữ chi phí token dưới $\$0.05$ / tài sản / ngày.
5. **Fail-Safe & Kill Switch:** Khi xảy ra sự cố mạng, mất heartbeat hoặc sai lệch đối soát (Reconciliation), hệ thống tự động khóa giao dịch và đưa tài khoản về trạng thái an toàn trong vòng dưới 2 giây.
6. **Meme Risk & Capital Recycling:** Cô lập 100% ví Meme On-Chain với trần vốn cố định; tự động kích hoạt chốt rút 100% gốc khi chạm ngưỡng lãi; cấm vào lệnh khi thị trường chung biến động; bắt buộc phê duyệt 2 lớp qua Telegram.
