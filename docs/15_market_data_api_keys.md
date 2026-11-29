# 15. Nguồn dữ liệu thị trường thật: ETF, tin tức, on-chain

Ba nguồn dữ liệu trước đây là **dữ liệu mẫu ghi cứng** nay lấy từ nguồn thật. Nguồn nào lỗi hoặc thiếu key thì hệ thống để trống và ghi "chưa có dữ liệu", **không bao giờ tự bịa số**.

| Dữ liệu | Nguồn | Key | Tần suất làm mới |
|---|---|---|---|
| Dòng tiền ròng Spot ETF BTC / ETH (Mỹ) | SoSoValue OpenAPI | `SOSOVALUE_API_KEY` (miễn phí, duyệt thủ công) | 6 giờ/lần. Số liệu chốt sau 1 ngày (T+1) |
| Tin tức crypto | RSS của CoinDesk, CoinTelegraph, The Block, Decrypt | Không cần | 5 phút/lần |
| Nạp/rút lớn ở ví sàn (ETH, USDT, USDC) | Etherscan V2 | `ETHERSCAN_API_KEY` (miễn phí) | 10 phút/lần |
| Giao dịch BTC rất lớn | mempool.space | Không cần | 10 phút/lần |

---

## 1. Đăng ký key SoSoValue (dòng tiền ETF)

1. Mở <https://sosovalue.com/developer/dashboard> và đăng nhập (tạo tài khoản nếu chưa có).
2. Bấm **"Apply your Key"** rồi điền mục đích sử dụng, ví dụ "personal trading dashboard".
3. **Chờ duyệt.** SoSoValue duyệt thủ công, có thể mất vài ngày. Khi được duyệt, key hiện trên trang dashboard.
4. Hạn mức miễn phí: 100.000 lần gọi/tháng, 20 lần/phút. Hệ thống chỉ dùng khoảng 8 lần mỗi ngày.

## 2. Đăng ký key Etherscan (dòng tiền ví sàn)

1. Mở <https://etherscan.io/register> để tạo tài khoản, rồi xác nhận email.
2. Vào **API Keys** (<https://etherscan.io/myapikey>) và bấm **Add** để tạo key.
3. Một key dùng được cho mọi chain qua API V2.
4. Hạn mức miễn phí: 3 lần/giây, 100.000 lần/ngày. Với 6 ví mặc định, hệ thống dùng khoảng 1.700 lần mỗi ngày.

## 3. Điền key

Thêm vào file env của môi trường đang chạy (`env/.env.dev` hoặc `env/.env.pro`), rồi **khởi động lại app**:

```env
SOSOVALUE_API_KEY=key_sosovalue_cua_ban
ETHERSCAN_API_KEY=key_etherscan_cua_ban
```

Các file này đã nằm trong `.gitignore`, nên key không bị commit lên git. Đừng điền key vào các file `*.example`. Key không bao giờ được lưu vào DB hay ghi ra log.

## 4. Kiểm tra

- **Dashboard → tab Vĩ mô:** khung "Số liệu thực tế" phải hiện `ETF/SoSoValue: có key` và `On-chain/Etherscan: có key`. Dữ liệu ETF xuất hiện sau lần làm mới đầu tiên; số của ngày gần nhất chỉ có khi đã chốt (T+1).
- **Chạy test:** `bash scripts/test_market_data_feeds.sh`. Phần gọi API thật tự chạy khi có key.

---

## 5. Danh sách ví sàn theo dõi

Mặc định hệ thống theo dõi 6 ví nóng trên Ethereum, mỗi sàn ít nhất một ví: Binance (2 ví), Coinbase, OKX, Kraken, Bybit. Danh sách nằm trong `src/integrations/market_data/feeds.py`.

- **Nên kiểm tra lại nhãn của từng địa chỉ trên etherscan.io.** Sàn thỉnh thoảng đổi ví nóng.
- Có thể thay danh sách mà không cần sửa code: **Cài đặt → Thực thi → `ONCHAIN_EXCHANGE_WALLETS`**, theo dạng gọn `Binance:0x28c6...,OKX:0x6cc5...`. Ô setting giới hạn 512 ký tự, nên tối đa khoảng 8 ví.
- Chuyển tiền giữa các ví **cùng một sàn** (ví nóng ↔ ví lạnh) được bỏ qua để tránh nhiễu.

## 6. Ý nghĩa tín hiệu on-chain

| Tín hiệu | Điều kiện (mặc định) | Mức tác động |
|---|---|---|
| `STABLECOIN_INFLOW_PUMP` | USDT/USDC **nạp vào** ví sàn ≥ $10M | MEDIUM, ≥ $50M là HIGH |
| `CEX_DEPOSIT_DUMP_RISK` | ETH **nạp vào** ví sàn ≥ $10M | MEDIUM, ≥ $50M là HIGH |
| `CEX_WITHDRAW_ACCUMULATION` | ETH **rút khỏi** ví sàn ≥ $10M | MEDIUM, ≥ $50M là HIGH |
| `WHALE_SWAP` | Giao dịch BTC chưa xác nhận ≥ 500 BTC (không biết ví sàn nào) | MEDIUM |

Các ngưỡng chỉnh được: `ONCHAIN_MIN_FLOW_USD`, `ONCHAIN_MIN_BTC_TX`.

**Giới hạn cần biết:** phương án miễn phí chỉ phủ các ví trong danh sách, chỉ theo dõi ETH và 2 stablecoin trên Ethereum, và không gắn nhãn được ví BTC. Muốn độ phủ rộng hơn, có gắn nhãn sàn sẵn, thì có Whale Alert (từ $29.95/tháng). Phương án này chưa được tích hợp.

## 7. Dữ liệu mẫu cũ

Các bản ghi mẫu cũ (ETF "Farside", cảnh báo cá voi giả, tin giả, lịch vĩ mô giả) vẫn còn trong DB cho tới khi hết hạn lưu. Chúng **bị lọc bỏ** khỏi dashboard, khỏi dự báo xu hướng và khỏi bối cảnh của kế hoạch giao dịch.
