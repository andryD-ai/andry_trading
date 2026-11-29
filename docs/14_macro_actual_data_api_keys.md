# 14. Số liệu thực tế tin vĩ mô Mỹ: hướng dẫn đăng ký API key

Hệ thống lấy **số thực tế** của các tin vĩ mô Mỹ quan trọng (CPI, NFP, PCE, GDP, lãi suất Fed...) trực tiếp từ cơ quan công bố, ngay lúc tin ra. Chiến lược `MACRO_NEWS` so số thực tế với dự báo của ForexFactory để chọn cách vào lệnh.

Cần 2 key miễn phí: **BLS** và **BEA**. Fed không cần key.

---

## 1. Nguồn nào cho tin nào

| Tin trên lịch | Cơ quan | Cần key |
|---|---|---|
| CPI m/m, Core CPI m/m, CPI y/y, Core CPI y/y | BLS (Cục Thống kê Lao động Mỹ) | `BLS_API_KEY` |
| Non-Farm Employment Change, Unemployment Rate, Average Hourly Earnings m/m | BLS | `BLS_API_KEY` |
| PPI m/m | BLS | `BLS_API_KEY` |
| Core PCE Price Index m/m, PCE Price Index m/m | BEA (Cục Phân tích Kinh tế Mỹ) | `BEA_API_KEY` |
| Advance / Prelim / Final GDP q/q | BEA | `BEA_API_KEY` |
| Federal Funds Rate | Cục Dự trữ Liên bang (Fed) | Không cần |

Tin không có trong bảng (ví dụ FOMC Statement, vốn không có con số) luôn được đánh theo phản ứng giá với size nhỏ.

---

## 2. Đăng ký key BLS

1. Mở trang đăng ký: <https://data.bls.gov/registrationEngine/>
2. Điền **tên tổ chức** (tên cá nhân cũng được) và **email**, đồng ý điều khoản, rồi bấm gửi.
3. Mở email từ BLS và **bấm link kích hoạt**. Chưa kích hoạt thì key chưa dùng được.
4. Key là một chuỗi dài, ví dụ `0123456789abcdef0123456789abcdef`.

Hạn mức khi có key: **500 lần gọi mỗi ngày**. Mỗi tin hệ thống chỉ dùng khoảng 30–60 lần, nên dư dùng. Không có key thì BLS chỉ cho 25 lần mỗi ngày, không đủ để hỏi liên tục quanh giờ ra tin, nên hệ thống **không gọi BLS khi thiếu key**.

## 3. Đăng ký key BEA

1. Mở trang đăng ký: <https://apps.bea.gov/api/signup/>
2. Điền **họ tên** và **email**, rồi gửi.
3. BEA gửi email chứa **UserID**, một chuỗi 36 ký tự dạng `XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX`. Nếu email yêu cầu kích hoạt thì bấm link.

Hạn mức của BEA: tối đa 100 lần gọi mỗi phút. Hệ thống chỉ hỏi mỗi 10 giây cho từng tin.

---

## 4. Điền key vào hệ thống

Key **chỉ được để trong file env**. Không lưu vào DB, không đưa lên dashboard, không bao giờ ghi ra log.

1. Mở file env của môi trường đang chạy:
   - đang chạy dev: `env/.env.dev`
   - đang chạy pro: `env/.env.pro`
2. Thêm 2 dòng (thay bằng key thật của bạn):

   ```env
   BLS_API_KEY=key_bls_cua_ban
   BEA_API_KEY=userid_bea_cua_ban
   ```

3. **Khởi động lại app.** Key được đọc lúc khởi động.

Các file `env/.env.dev`, `env/.env.pro` và `.env` đã nằm trong `.gitignore`, nên key không bị commit lên git. **Đừng** điền key vào các file `*.example`, vì những file đó được commit.

---

## 5. Kiểm tra key hoạt động

**Cách 1: trên dashboard.** Mở tab Vĩ mô. Khung "Số liệu thực tế" phải hiện `BLS: có key` và `BEA: có key`. Sau mỗi tin, khung này hiện thêm dòng "Lần lấy gần nhất" kèm số thực tế và nguồn.

**Cách 2: chạy script test.** Phần kiểm tra API thật sẽ tự chạy khi có key:

```bash
bash scripts/test_macro_actual_data.sh
```

**Cách 3: gọi thẳng API.** Thay `KEY` bằng key của bạn, và đừng dán lệnh có key thật vào chỗ công khai:

```bash
# BLS: kết quả phải có "status": "REQUEST_SUCCEEDED"
curl -s -X POST -H 'Content-Type: application/json' \
  -d '{"seriesid":["CUSR0000SA0"],"startyear":"2025","endyear":"2026","registrationkey":"KEY"}' \
  https://api.bls.gov/publicAPI/v2/timeseries/data/

# BEA: kết quả phải là danh sách dataset, không có thông báo lỗi UserID
curl -s "https://apps.bea.gov/api/data/?UserID=KEY&method=GETDATASETLIST&ResultFormat=JSON"
```

---

## 6. Hệ thống dùng số liệu thế nào

- **Thời điểm hỏi số:** từ 5 phút trước đến 10 phút sau giờ ra tin, mỗi tin hỏi tối đa 10 giây/lần. Có số rồi thì dừng hỏi.
- **Chống lấy nhầm số cũ:** chỉ nhận số của **kỳ mà tin này công bố**: tháng trước với tin hằng tháng, quý trước với GDP. Riêng GDP bản sửa đổi (Prelim/Final), hệ thống chỉ nhận khi số khác với số trước giờ ra tin, hoặc sau 3 phút.
- **Cách tính:** CPI, PPI và lương theo giờ được tính % so với tháng trước, hoặc so với cùng kỳ năm trước với tin y/y. NFP là chênh lệch số việc làm (nghìn). Thất nghiệp, PCE và GDP lấy đúng con số công bố. Lãi suất Fed lấy mức trần của biên độ trong thông cáo FOMC. Số tự tính có thể lệch 0.1 so với số làm tròn của cơ quan công bố.
- **Cách vào lệnh** (chiến lược `MACRO_NEWS`):

| Số thực tế so với dự báo | Hành động |
|---|---|
| **Lệch mạnh** (vượt ngưỡng) và giá phá vùng tin cùng chiều số liệu | Vùng tin chỉ tính 1 phút đầu, ngưỡng phá 0.10%, size đầy đủ ($40) |
| Lệch mạnh nhưng giá chạy **ngược** số liệu | Bỏ qua tin |
| Sát dự báo, số liệu trái chiều nhau, hoặc **chưa có số** (kể cả khi thiếu key) | Đánh theo giá: chờ 3 phút, phá vùng ≥ 0.15%, **size 50% ($20)** |

Ngưỡng "lệch mạnh" mặc định: CPI/PCE/lương 0.1 điểm %, PPI 0.2, NFP 50 nghìn, thất nghiệp 0.1, GDP 0.5, lãi suất Fed 0.125. Mọi ngưỡng và tỷ lệ size đều chỉnh được trong **Cài đặt → Rủi ro** (các key `MACRO_SURPRISE_*` và `MACRO_NEWS_*`).

---

## 7. Xử lý sự cố

| Hiện tượng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| Dashboard báo "chưa có key" dù đã điền | Chưa khởi động lại app, hoặc điền nhầm file env của môi trường khác | Kiểm tra `ENVIRONMENT` đang là dev hay pro, điền đúng file, rồi restart |
| BLS trả về `REQUEST_NOT_PROCESSED` | Key chưa kích hoạt qua email, hoặc đã hết 500 lần trong ngày | Bấm link kích hoạt trong email, hoặc chờ sang ngày (giờ Mỹ) |
| BEA báo lỗi UserID | Chép thiếu ký tự, hoặc chưa kích hoạt | Chép lại đủ 36 ký tự từ email |
| Có key nhưng tin vẫn đánh theo giá | Cơ quan công bố chậm hơn vài phút, hoặc tin không nằm trong bảng ở mục 1 | Bình thường. Hệ thống vẫn chạy được, chỉ dùng size nhỏ |
