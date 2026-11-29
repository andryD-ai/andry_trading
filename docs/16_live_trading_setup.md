# 16. Bật giao dịch live (Bybit / OKX)

Hệ thống giao dịch live trên **Bybit** (tài khoản Spot + Margin) và **OKX** (tài khoản Meme). Logic rủi ro dùng chung với paper. Đợt này **chỉ Long trên spot**; Short cần margin (Đợt C).

> Hãy làm theo đúng thứ tự: **testnet/demo → CANARY với tiền thật nhỏ → FULL_LIVE**. Đừng bỏ bước.

---

## 1. Tạo API key

**Bybit**
- Testnet: tạo tài khoản tại <https://testnet.bybit.com>, vào **API Management** và tạo key.
- Tài khoản thật: <https://www.bybit.com/app/user/api-management>.
- Quyền: chỉ bật **Spot Trade** (sau này thêm Margin nếu dùng Đợt C). **Không bật Withdraw.** Nên giới hạn key theo IP máy chạy bot.
- Tài khoản phải là Unified Trading Account (UTA).

**OKX**
- Demo trading: vào **Trade → Demo Trading** trên okx.com, rồi tạo **Demo API key** (có cả passphrase).
- Tài khoản thật: **Profile → API** để tạo key mới, chỉ quyền **Trade**, **không Withdraw**, giới hạn IP.

## 2. Lưu key vào hệ thống

Dashboard → **Admin → Exchange accounts**:
- Nhóm **STABLE_MARGIN**: sàn **BYBIT**, nhập key và secret.
- Nhóm **MEME**: sàn **OKX**, nhập key, secret và **passphrase**.
- Với key testnet/demo, đánh dấu **Testnet**.
- Bấm **Test** để kiểm tra kết nối.

Key được mã hóa trước khi lưu vào DB.

## 3. Kiểm tra trên testnet / demo

```bash
bash scripts/test_live_exchange_smoke.sh          # chỉ đọc: quy định lệnh, phí, số dư
bash scripts/test_live_exchange_smoke.sh --run    # đặt rồi hủy lệnh thử nhỏ
```

Script **từ chối** chạy với tài khoản không phải testnet. Nó kiểm chứng những điểm tài liệu sàn chưa nói rõ:
- lệnh post-only kèm TP/SL được chấp nhận và nằm chờ;
- lệnh post-only đặt cao hơn giá thị trường bị sàn hủy.

Sau đó nên để hệ thống chạy CANARY trên testnet vài ngày, rồi xem các tình huống: khớp đủ, khớp một phần, dời SL, chốt một phần, kill switch.

## 4. Bật CANARY với tiền thật nhỏ

1. Đổi key sang tài khoản thật và bỏ đánh dấu Testnet.
2. **Điền `KILL_SWITCH_PROTECTED_ASSETS`** (ví dụ `BTC,ETH`), tức các coin bạn giữ dài hạn. Kill switch live bán **mọi coin khác stablecoin**, trừ danh sách này.
3. Cài đặt → Thực thi: `DEFAULT_EXECUTION_MODE = CANARY`.
4. Admin → Exchange accounts: bật **Live execution** cho tài khoản muốn chạy.

Giới hạn ở CANARY (chỉnh trong Cài đặt → Thực thi):
- `LIVE_CANARY_MAX_ORDER_USD`: mặc định **$15** mỗi lệnh vào.
- `LIVE_CANARY_MAX_ORDERS_PER_DAY`: mặc định **5** lệnh/ngày.

Kế hoạch nào đã bắt đầu trên paper thì vẫn ở paper; chỉ kế hoạch mới mới đi live.

## 5. Bot làm gì trên sàn

- **Vào lệnh:** đặt lệnh post-only (maker) kèm TP và SL gắn sẵn. Chia 50/50 nếu mỗi phần đủ mức tối thiểu của sàn.
- **Khớp một phần:** sàn chỉ kích hoạt TP/SL khi lệnh khớp **toàn bộ**. Nếu khớp dở quá `LIVE_PARTIAL_FILL_MAX_SECONDS` (60 giây), bot hủy phần còn lại rồi đặt SL cho phần đã khớp. Không đặt được thì **bán ngay**.
- **Dời SL** (hòa vốn, trailing): sửa lệnh SL trên sàn. Sửa không được thì hủy rồi đặt lại; vẫn không được thì **bán ngay**.
- **Chốt một phần ở TP1:** bot bán phần cần chốt rồi đặt lại SL cho phần còn lại. Nếu TP của sàn đã bán hết thì ghi nhận đóng toàn bộ.
- **Đối soát mỗi 30 giây:** so lệnh và số coin trên sàn với sổ lệnh. Lệch thì **tạm dừng coin đó** và báo Telegram. Gỡ bằng `/cb reset` sau khi kiểm tra.
- **Kill switch:** hủy mọi lệnh (kể cả TP/SL) trên các tài khoản đã bật live, rồi bán hết, trừ stablecoin và `KILL_SWITCH_PROTECTED_ASSETS`.

## 6. Những điểm cần kiểm tra trên testnet trước khi tăng vốn

Tài liệu của sàn chưa xác nhận các điểm sau, và code đã xử lý theo hướng phòng thủ:
- Bybit: TP/SL gắn kèm khi lệnh vào chỉ khớp một phần; sửa SL sau khi đã khớp.
- OKX: TP/SL gắn kèm khi lệnh vào khớp một phần rồi bị hủy.
- Phí thật theo cấp tài khoản của bạn. Bot đọc phí từ tài khoản, còn paper dùng `BYBIT_*_FEE_PCT` / `OKX_*_FEE_PCT`.

## 7. FULL_LIVE

Chỉ chuyển sang `DEFAULT_EXECUTION_MODE = FULL_LIVE` khi CANARY đã chạy ổn **vài tuần**, đối soát không báo lệch, và kết quả khớp với paper. Ở FULL_LIVE, size lệnh theo đúng cấu hình rủi ro (0.5% vốn mỗi lệnh), không còn trần $15.
