#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
plan_file="$repo_root/affiliate_plan_brainstorm.md"

test -s "$plan_file"
grep -Fq "chưa phải tài liệu yêu cầu" "$plan_file"
grep -Fq "## II. Thêm ý tưởng chọn sản phẩm" "$plan_file"
grep -Fq "## III. Thêm ý tưởng về content" "$plan_file"
grep -Fq "## X. Các phase đang hình dung" "$plan_file"
grep -Fq "## XI. Các câu hỏi còn mở để brainstorm tiếp" "$plan_file"
grep -Fq "factory/connector" "$plan_file"
grep -Fq "Gemini free" "$plan_file"
grep -Fq "Video hoàn chỉnh bằng AI" "$plan_file"
grep -Fq "tự động từ đầu đến cuối nhưng có giám sát" "$plan_file"
grep -Fq "Ưu tiên thử với Shopee tại Việt Nam" "$plan_file"
grep -Fq "Phase 3 - Rải link affiliate có giám sát" "$plan_file"
grep -Fq "Facebook, Threads và TikTok" "$plan_file"
grep -Fq "inbox/cơ hội tập trung" "$plan_file"
grep -Fq "người trẻ, mua sắm thường xuyên" "$plan_file"
grep -Fq 'trend-to-buy' "$plan_file"
grep -Fq "hook thị giác" "$plan_file"
grep -Fq "tỷ lệ dừng ở giây đầu" "$plan_file"
grep -Fq "đường đi tới mua hàng ngắn nhất" "$plan_file"

echo "affiliate_plan_brainstorm.md: OK"
