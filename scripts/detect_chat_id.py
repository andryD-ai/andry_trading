#!/bin/sh
"exec" "`dirname $0`/../.venv/bin/python" "$0" "$@"
"""Interactive utility to listen for incoming Telegram messages and detect Admin Chat ID."""
import asyncio
import sys
from pathlib import Path
import httpx

# Add project root to sys.path
root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir))

from src.core.config import settings

async def main():
    token = settings.telegram_bot_token
    if not token or token.startswith("123456789:"):
        print("❌ Lỗi: TELEGRAM_BOT_TOKEN chưa được cấu hình hợp lệ trong env/.env.dev!")
        sys.exit(1)

    print("==========================================================")
    print("🤖 TELEGRAM BOT CHAT ID DETECTOR & LIVE VERIFIER")
    print("==========================================================")

    async with httpx.AsyncClient(timeout=35.0) as client:
        # 1. Verify Bot Identity
        me_resp = await client.get(f"https://api.telegram.org/bot{token}/getMe")
        me_data = me_resp.json()
        if not me_data.get("ok"):
            print(f"❌ Không thể kết nối với Telegram API: {me_data.get('description')}")
            sys.exit(1)

        bot_info = me_data["result"]
        username = bot_info.get("username", "UnknownBot")
        name = bot_info.get("first_name", "Bot")
        bot_id = bot_info.get("id")

        print(f"✅ Kết nối thành công tới Bot:")
        print(f"   • Tên bot: {name}")
        print(f"   • Username: @{username}")
        print(f"   • Bot ID: {bot_id}")
        print(f"   • Link mở trực tiếp: https://t.me/{username}")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

        # 2. Check existing updates in queue
        up_resp = await client.get(f"https://api.telegram.org/bot{token}/getUpdates")
        up_data = up_resp.json()
        updates = up_data.get("result", [])

        if not updates:
            print(f"⏳ Hàng đợi tin nhắn đang trống.")
            print(f"👉 Vui lòng mở Telegram, vào bot @{username} và bấm 'START' (hoặc nhắn /start hoặc bất kỳ tin nhắn nào).")
            print("Đang lắng nghe trong 30 giây...")

            try:
                poll_resp = await client.post(
                    f"https://api.telegram.org/bot{token}/getUpdates",
                    json={"timeout": 25, "allowed_updates": ["message", "callback_query"]},
                )
                updates = poll_resp.json().get("result", [])
            except Exception as exc:
                print(f"Lỗi khi polling: {exc}")

        if not updates:
            print("⚠️ Chưa nhận được tin nhắn nào trong thời gian chờ.")
            print(f"Vui lòng đảm bảo bạn đã gửi tin nhắn tới @{username} rồi chạy lại script này: ./scripts/detect_chat_id.py")
            return

        # 3. Extract Chat ID from the latest update
        latest_update = updates[-1]
        msg = latest_update.get("message") or latest_update.get("edited_message") or {}
        chat = msg.get("chat", {})
        user = msg.get("from", {})

        chat_id = chat.get("id")
        user_id = user.get("id")
        uname = user.get("username", "Không có")
        first_name = user.get("first_name", "User")
        text = msg.get("text", "")

        print("\n🎉 ĐÃ PHÁT HIỆN NGƯỜI DÙNG CHAT TỚI BOT!")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"🆔 CHAT ID:    {chat_id}")
        print(f"👤 User ID:    {user_id}")
        print(f"🏷️ Username:   @{uname}")
        print(f"📛 Họ tên:     {first_name}")
        print(f"💬 Tin nhắn:   '{text}'")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

        # 4. Automatically offer or save to env/.env.dev
        dev_env = root_dir / "env" / ".env.dev"
        if dev_env.exists():
            content = dev_env.read_text(encoding="utf-8")
            if "TELEGRAM_ADMIN_CHAT_ID=" in content:
                # Update line
                import re
                new_content = re.sub(
                    r"TELEGRAM_ADMIN_CHAT_ID=.*",
                    f"TELEGRAM_ADMIN_CHAT_ID={chat_id}",
                    content,
                )
                dev_env.write_text(new_content, encoding="utf-8")
                print(f"💾 Đã tự động cập nhật TELEGRAM_ADMIN_CHAT_ID={chat_id} vào file env/.env.dev!")

        # 5. Send confirmation message back to Telegram user
        confirm_text = (
            f"🎉 <b>KẾT NỐI THÀNH CÔNG VỚI TRADING-WARNING PLATFORM!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Chào <b>{first_name}</b> (@{uname})!\n"
            f"Hệ thống đã nhận diện tài khoản của bạn là <b>Admin Quản Trị</b>.\n"
            f"🆔 <b>Chat ID của bạn:</b> <code>{chat_id}</code>\n\n"
            f"💡 <i>Gõ / để mở menu các lệnh điều khiển, hoặc gửi <code>/analyze BTC/USDT</code> để thử nghiệm dự báo kịch bản kép ngay!</i>"
        )
        try:
            send_resp = await client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": confirm_text,
                    "parse_mode": "HTML",
                },
            )
            if send_resp.json().get("ok"):
                print("📨 Đã gửi tin nhắn chào mừng và xác nhận trực tiếp tới Telegram của bạn!")
        except Exception as exc:
            print(f"Lỗi gửi tin nhắn xác nhận: {exc}")

if __name__ == "__main__":
    asyncio.run(main())
