# 02. Cách Đánh & Chiến Lược Vào/Thoát Lệnh

## 1. Triết lý: Free-Roll Scaling (Ăn chắc, không chết chùm)
- **Ưu tiên giữ mạng trước khi tối đa hóa lợi nhuận:** Không rải nhiều lệnh cùng chiều cùng lúc. Nếu lệnh đầu tiên chưa an toàn (chưa dời SL về hòa vốn), tuyệt đối không mở thêm rủi ro mới cùng chiều.
- **Lệnh chờ (`WAITING_ENTRY`) = Lệnh thật trên sổ:** Trong giao dịch thật, `WAITING_ENTRY` là lệnh Limit đã đặt lên sàn. Vì vậy mọi `WAITING_ENTRY` đều chiếm **slot** và **hạn mức cùng chiều** ngang với lệnh `OPEN`.

---

## 2. Thiết lập Entry, Stop Loss & Take Profit (`ScenarioSynthesizer`)
- **Điểm vào (`Entry Zone` & `ENTRY_SPLIT_ENABLED = true`):**
  - Chờ hồi kỹ thuật về vùng kháng cự (`SWING_SHORT`) hoặc hỗ trợ (`SWING_TRADE`).
  - Mặc định chia **2 nhịp (50/50)**: nhịp 1 đặt tại **mép gần** của vùng entry (`entry_high` với Long / `entry_low` với Short), nhịp 2 đặt tại **giữa vùng entry** (`entry_mid`).
  - Nếu chia đôi mà mỗi nhịp nhỏ hơn ngưỡng tối thiểu của sàn/backend, hệ thống **tự động gộp thành 1 entry duy nhất** tại mép gần để đảm bảo khớp gọn.
- **Stop Loss (`SL`):**
  - Tính tự nhiên theo độ biến động: `SL = 2.0 × ATR`.
  - Khi `MARGIN_LEVERAGE > 1`, kẹp chặt trong **`[MARGIN_SL_MIN_PCT, MARGIN_SL_MAX_PCT]` = `[1.50%, 4.50%]`** giá:
    - Sàn `1.50%`: tránh bị râu nến 1H quét oan và tránh phí khứ hồi ăn mòn R:R.
    - Trần `4.50%`: luôn cách ngưỡng thanh lý cô lập (`~9.5%` ở `10x`) hơn gấp đôi.
- **Take Profit động theo từng coin (`_compute_dynamic_tp_levels`):** Không cố định một mức `R:R` cứng cho mọi coin, mà tính riêng dựa trên cấu trúc nến & động lượng của từng mã:
  - **Theo trạng thái & lực nến:**
    - `TRENDING` + breakout/volume spike (`>= 1.5x`): nới mục tiêu `TP1` lên **`2.4 × SL`** để ăn trọn sóng.
    - `RANGING / CHOPPY` (đi ngang dễ dội cản): thu gọn `TP1` về **`1.8 × SL`** để chốt nhanh.
    - Bình thường: **`2.0 × SL`**.
  - **Neo theo kháng cự / hỗ trợ thực tế (`rolling_high_20`, `rolling_low_20`, `ema_50`, `ema_200`):** Nếu chưa breakout và có vùng cản mạnh nằm phía trước trong tầm TP, `TP1` tự động lùi về **ngay trước vùng cản đó** (trừ đệm `0.15 × ATR`, vẫn giữ tối thiểu `ADVISORY_MIN_RR_RATIO = 1.8`) để tránh chạm cản dội ngược.
  - `TP2 = 1.75 × TP1`, `TP3 = 2.6 × TP1`.

---

## 3. Cơ chế thoát lệnh động khi đang chạy (`PlanTrackingService`)
Bot **không chờ thụ động** ở TP/SL cứng ban đầu, mà tự động xử lý theo diễn biến nến & tin tức:
1. **Thoát sớm khi đảo chiều (`EARLY_EXIT_REVERSAL`):** Liên tục kiểm tra xu hướng + `RSI(14)`; nếu cấu trúc nến đảo chiều ngược với lệnh đang giữ thì chủ động đóng sớm.
2. **Chốt từng phần + Trailing SL (`TP1_PARTIAL`):** Chạm `TP1` chốt một phần lợi nhuận; khi giá đi quá `50%` quãng đường từ `TP1` tới `TP2`, tự động khóa SL lên hẳn `TP1`.
3. **Thoát theo tin vĩ mô (`MACRO_NEWS_TIME_STOP`):** Với kèo theo tin (CPI/NFP/FOMC), nếu sau `60` phút (`MACRO_NEWS_TIME_STOP_MINUTES`) giá không chạy đúng kỳ vọng thì đóng luôn.
4. **Thoát theo chi phí giữ Margin:** Nếu giữ quá lâu (`72h`) hoặc lãi vay ăn mòn quá `50%` lợi nhuận mở thì tự động chốt bảo toàn lãi.

---

## 4. Quy trình duyệt lệnh & Mở khóa gối đầu

1. **Bước 1 — Kiểm duyệt vào hàng chờ (`evaluate_capital_and_replace_if_needed`):**
   - Đếm `committed_dirs = (lệnh OPEN/ACTIVE chưa hòa vốn) + (tất cả WAITING_ENTRY)`.
   - Nếu `tổng committed >= MAX_OPEN_POSITIONS_NORMAL (3)` hoặc `cùng chiều >= MAX_SAME_DIRECTION_POSITIONS (1)`:
     - **Chặn thêm mới.**
     - Chỉ cho phép **thay thế** một `WAITING_ENTRY` yếu hơn nếu kèo mới có điểm an toàn cao hơn ít nhất **`+5` điểm** (cùng chiều nếu đang đụng trần chiều).
2. **Bước 2 — Chạy lệnh & dời SL về hòa vốn (`+1R`):**
   - Khi giá đi đúng hướng đạt **`MARGIN_BREAKEVEN_R_TRIGGER = 1.0`** (tức `+1R`, bằng `50%` quãng đường tới TP1), `PlanTrackingService` tự động kéo SL về **hòa vốn đã trừ phí khứ hồi + lãi vay**.
3. **Bước 3 — Tự động mở khóa slot tiếp theo (`is_risk_free_position`):**
   - Ngay khi SL đã nằm ở mức hòa vốn trừ phí, lệnh đó được đánh dấu **phi rủi ro** (`is_risk_free_position == True`) và **được miễn khỏi bộ đếm slot & cùng chiều**.
   - Lúc này hệ thống tự động mở khóa để tìm/đặt kèo cùng chiều tiếp theo (gối đầu theo sóng mà rủi ro thực tế vẫn chỉ bằng 1 lệnh).
