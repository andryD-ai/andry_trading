# Trading Warning (AI Trading Intelligence & Market Opportunity Radar)

Hệ thống thông minh nhân tạo cảnh báo thị trường, phân tích định lượng 3 trụ cột và tự động đề xuất kế hoạch đầu tư Crypto (Meme Fast Sniping & Mainstream Swing).

---

## 🚀 Trạng Thái Dự Án (Project Status)

* **Nhánh phát triển:** `dev_t11`
* **Trạng thái:** ✅ **Sẵn sàng vận hành thử nghiệm (Beta Ready - 100% Tests Pass)**
* **Kiểm định chất lượng:** Toàn bộ 8 bộ kiểm thử tự động trong thư mục `scripts/` đều đạt **100% PASS**.
* **Tài liệu kỹ thuật chi tiết:** Xem trọn bộ 13 tài liệu tại [docs/README.md](docs/README.md) và báo cáo tiến độ chi tiết tại [docs/13_system_progress_and_verification_report.md](docs/13_system_progress_and_verification_report.md).

---

## 🌟 Các Tính Năng Đột Phá Đã Triển Khai

1. **Dual-Engine Investment Planner (Động Cơ Kế Hoạch Kép):**
   * **Meme Fast Sniping:** Chống quét râu thanh khoản (SL -25%), vùng mua chờ Retest $[-2\%, -12\%]$, quản trị vốn siêu nhỏ ($1\% - 3\%$ NAV $\rightarrow$ Rủi ro tối đa $0.5\%$ tài khoản), chốt lời 3 nấc Free-roll rút 100% gốc.
   * **Mainstream Swing/Short:** Cắt lỗ động $\ge 2.5 \times ATR$, hỗ trợ kịch bản 2 chiều linh hoạt (Mua khi giá điều chỉnh về hỗ trợ, Bán khống khi hồi về kháng cự).
2. **Autonomous Market Opportunity Radar & Live Alerts:**
   * Quét tự động ngầm mỗi 60s: Bắt token Meme breakout ($Hype \ge 80$, có CA xác thực) và dòng tiền nạp/rút cá mập CEX lớn.
   * **Chống spam & Cập nhật tại chỗ (In-Place Update):** 1 đồng coin chỉ phát 1 thông báo duy nhất; các lần quét sau sẽ cập nhật đè giá và thông số mới lên card cũ.
3. **Bảng Quản Trị Tham Số Giao Dịch Động (Hot-Reload Zero-Restart):**
   * Điều chỉnh toàn bộ thông số rủi ro (`MAX_DAILY_LOSS_PCT`, `MEME_HARD_STOP_LOSS_PCT`, `ADVISORY_ATR_MULTIPLIER`,...) trực tiếp từ Web Dashboard.
   * Cơ chế In-Memory Cache $O(1)$ áp dụng ngay lập tức mà không cần khởi động lại server; tự động xuất ra `env/.env.trade.setting`.
4. **Data Retention & Scraper Engine:**
   * 5 kênh cào thông tin: Tin tức RSS, Lịch vĩ mô Forex, Spot ETF Inflow/Outflow, Dòng tiền On-chain CEX, Telegram Alpha.
   * Tự động dọn dẹp dữ liệu cũ hơn 5 ngày để bảo vệ dung lượng CSDL.
5. **Giao Diện Web Dashboard & Telegram Bot:**
   * Web Dashboard trực quan: TradingView Charts, Orderbook L2, Chuông thông báo, Toast popup thời gian thực.
   * Telegram Bot: Hệ thống lệnh phong phú, gửi cảnh báo khẩn cấp cho Meme Breakout và kết quả chốt lời.

---

## 🛠️ Yêu Cầu & Cài Đặt

### Yêu cầu môi trường
* Python 3.12 trở lên
* [uv](https://docs.astral.sh/uv/)
* PostgreSQL 16 (Hỗ trợ TimescaleDB & pgvector)
* Redis 7

### Cài đặt dependencies
```bash
uv sync
```

### Khởi chạy máy chủ
```bash
uv run uvicorn src.main:app --host 0.0.0.0 --port 8000 --reload
```
Truy cập Web Dashboard tại: `http://localhost:8000/dashboard`

---

## 🧪 Chạy Kiểm Thử Tự Động (Automated Tests)

```bash
# Kiểm tra Bảng Quản trị Tham số Hot-Reload & RBAC
./scripts/test_hot_reload_trade_settings.sh

# Kiểm tra cơ chế chống trùng lặp & cập nhật tại chỗ (1 coin = 1 alert)
./scripts/test_dedup_and_in_place_alerts.sh

# Kiểm tra động cơ kế hoạch 2 chiều & hình học Stop Loss
./scripts/test_improved_trading_plans.sh

# Kiểm tra Radar quét cơ hội & Live Alerts
./scripts/test_automated_signal_scanner.sh

# Kiểm tra bộ cào dữ liệu & cơ chế dọn dẹp 5 ngày
./scripts/test_unified_scraper_and_retention.sh

# Kiểm tra tổng hợp giá Meme đa sàn (OKX & Raydium)
./scripts/test_meme_watchlist_and_pricing.sh

# Kiểm tra hệ thống ghi log 5 file độc lập & dọn log quá hạn
./scripts/test_logging_system.sh
```

---

## 📄 Bản Quyền & Giấy Phép

Đây là phần mềm độc quyền. Không được phép sử dụng, sao chép, chỉnh sửa hoặc
phân phối nếu chưa mua giấy phép thương mại và nhận được chấp thuận bằng văn
bản từ chủ sở hữu bản quyền. Xem [LICENSE](LICENSE) để biết chi tiết.

