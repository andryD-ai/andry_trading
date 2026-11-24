# DOCUMENT 11: COST ESTIMATION & INFRASTRUCTURE SIZING
## System: AI Trading Intelligence & Automated Trading Platform

---

## 1. NGUYÊN TẮC TỐI ƯU HÓA NGÂN SÁCH

Hệ thống được thiết kế theo tư duy **Lean Financial Engineering**:
- Tận dụng tối đa tài nguyên tự host trên PostgreSQL (TimescaleDB + pgvector) để không phải trả phí cho nhiều dịch vụ SaaS riêng lẻ.
- Sử dụng phễu lọc 4 tầng để giảm $90\%$ số lượng request gửi lên các API LLM đắt đỏ.
- Dự trù chi phí minh bạch theo 3 cấp độ: từ **MVP Tiết kiệm** đến **Production Vừa phải** và **Production Quy mô Lớn**.

---

## 2. BẢNG DỰ TOÁN CHI PHÍ CHI TIẾT THEO 3 CẤP ĐỘ

### MỨC 1: MVP Tiết kiệm (Frugal Tier) - Tối ưu cho Cá nhân & Thử nghiệm
*Mục tiêu: Chạy đầy đủ tính năng thu thập dữ liệu, phân tích AI, Paper Trading cho 5-10 cặp tài sản Crypto.*

| Hạng mục | Dịch vụ / Nhà cung cấp | Thông số kỹ thuật | Chi phí ước tính (USD / tháng) |
| :--- | :--- | :--- | :--- |
| **Máy chủ (Compute & RAM)** | Hetzner Cloud / OVH VPS | 4 vCPU, 8 GB RAM, 80 GB NVMe SSD | $\$12 - \$18$ |
| **Cơ sở dữ liệu & Cache** | Tự host trên VPS (Docker) | PostgreSQL 16 + TimescaleDB + pgvector + Redis 7 | $\$0$ (Đi kèm VPS) |
| **Dữ liệu Thị trường (Market Data)** | Binance CEX API | WebSocket & REST API (Public & Private) | Miễn phí (Free Tier) |
| **Tin tức & Lịch Vĩ mô** | RSS Feeds + Forex Factory | Tự crawl thông qua AsyncIO Scraper | Miễn phí |
| **Mô hình Nhúng (Embeddings)** | `BGE-small-en-v1.5` | Chạy trực tiếp trên CPU của VPS | Miễn phí |
| **Chi phí LLM Reasoning** | Google Gemini 1.5 Flash (Xoay vòng danh sách Key) | Tận dụng danh sách API Keys có sẵn; nén context (~3M tokens/tháng) | $\approx \$0 - \$3$ |
| **Telegram Bot & Thông báo** | Telegram Bot API (Kênh Vận Hành Chính) | Serverless MTProto/Bot API (Duyệt lệnh 2 chiều, warning) | Miễn phí |
| **Domain & SSL** | Cloudflare Free + Tên miền | DNS proxy, SSL miễn phí, CDN bảo vệ | $\approx \$1$ ($12/năm) |
| **TỔNG CHI PHÍ THÁNG (MVP)** | | | **Khoảng $15 - $25 / tháng** |

---

### MỨC 2: Production Vừa phải (Medium Tier) - Cho Quỹ nhỏ / Team Chuyên nghiệp
*Mục tiêu: Vận hành ổn định cao, theo dõi 30-50 tài sản, có sao lưu tự động, giám sát Prometheus/Grafana.*

| Hạng mục | Dịch vụ / Nhà cung cấp | Thông số kỹ thuật | Chi phí ước tính (USD / tháng) |
| :--- | :--- | :--- | :--- |
| **Máy chủ Ứng dụng & ML** | Dedicated Server / Cloud VPS (Hetzner / DigitalOcean) | 8 vCPU, 32 GB RAM, 300 GB NVMe SSD | $\$50 - \$80$ |
| **Cơ sở Dữ liệu & Backup** | Managed PostgreSQL hoặc Cấu hình Replica tự động | SSD lưu trữ Hypertables nén + Daily S3 Backups | $\$20 - \$40$ |
| **Dữ liệu Thị trường & On-chain** | Binance VIP / CoinMarketCap API / Etherscan API | Nâng hạn mức Rate Limit và dữ liệu ví cá mập | $\$30 - $\$60$$ |
| **Chi phí LLM (Hybrid / Vast.ai)** | Gemini Flash + DeepSeek API hoặc Vast.ai GPU (vLLM RTX 3090) | ~500 calls/ngày, thuê spot GPU ~$0.18/h chạy vLLM khi quy mô lớn | $\$15 - $\$45$$ |
| **Hạ tầng Proxy & Anti-ban** | Residential Rotating Proxies | Phục vụ crawl tin tức và mạng xã hội không bị chặn | $\$20 - $\$40$ |
| **Giám sát & Cảnh báo** | Tự host Grafana + Uptime Kuma + Sentry Error Tracking | Quản lý lỗi ứng dụng và cảnh báo sự cố | $\$15 - $\$30$ |
| **TỔNG CHI PHÍ THÁNG (MEDIUM)** | | | **Khoảng $160 - $310 / tháng** |

---

### MỨC 3: Production Quy mô Lớn (Scaled Enterprise Tier)
*Mục tiêu: Đa thị trường (Crypto, Forex, US Stocks), hàng trăm tài sản, tính sẵn sàng cao (High Availability).*

| Hạng mục | Dịch vụ / Nhà cung cấp | Chi phí ước tính (USD / tháng) |
| :--- | :--- | :--- |
| **Hạ tầng Cloud Cluster** | AWS / GCP (Kubernetes EKS/GKE, Multi-AZ) | $\$400 - \$800$ |
| **Database Cluster** | Managed PostgreSQL High-Availability + Read Replicas | $\$250 - $\$500$ |
| **Market Data Chuyên nghiệp** | Polygon.io / Tiingo / Binance Institutional Feed | $\$300 - $\$800$ |
| **Hạ tầng AI/LLM Chuyên dụng** | GPU Server tự host vLLM (RTX 4090/A10G) + Frontier APIs | $\$300 - $\$700$ |
| **Bảo mật, Audit & DevOps** | HashiCorp Vault Enterprise, Datadog/NewRelic, Cloudflare Enterprise | $\$250 - $\$700$ |
| **TỔNG CHI PHÍ THÁNG (ENTERPRISE)** | | **Khoảng $1,500 - $3,500 / tháng** |

---

## 3. PHÂN TÍCH HIỆU QUẢ CHI PHÍ TOKEN LLM (TOKEN MATH)

Giả sử theo dõi **10 cặp tài sản Crypto hàng đầu**:
- Số lượng sự kiện tin tức/thay đổi giá đáng kể trung bình: 4 sự kiện / ngày / tài sản $\rightarrow 40\text{ sự kiện/ngày}$.
- Kích thước context sau khi nén: $\approx 1,500\text{ tokens}$ (Input) và $400\text{ tokens}$ (Output JSON).
- Tổng token tiêu thụ mỗi ngày: 
  $$\text{Input Tokens} = 40 \times 1,500 = 60,000\text{ tokens}$$
  $$\text{Output Tokens} = 40 \times 400 = 16,000\text{ tokens}$$
- Chi phí với **Gemini 1.5 Flash** (Giá: $\$0.075 / 1\text{M input tokens}$ và $\$0.30 / 1\text{M output tokens}$):
  $$\text{Chi phí mỗi ngày} = (0.06 \times 0.075) + (0.016 \times 0.30) = 0.0045 + 0.0048 = \mathbf{\$0.0093 / ngày}$$
  $$\text{Chi phí mỗi tháng} = 0.0093 \times 30 \approx \mathbf{\$0.28 / tháng}$$

Ngay cả khi thị trường biến động dữ dội làm số lần gọi tăng gấp 10 lần, chi phí LLM hàng tháng cho 10 tài sản chỉ tốn chưa tới **$\$3.00 / tháng** nhờ kiến trúc nén ngữ cảnh và phễu lọc 4 tầng được thiết kế nghiêm ngặt.
