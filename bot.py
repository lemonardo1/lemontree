import os
import asyncio
import base64
import logging
from dotenv import load_dotenv

load_dotenv()  # .env를 먼저 로드해야 claude_client 모듈 초기화 시 API 키가 유효함

from telegram import Update, BotCommand
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from claude_client import ask_claude
from bear_tools import get_latest_todo, format_todo_for_telegram
from profile_tools import set_profile, get_profile

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# 허용 사용자 목록 (비어있으면 모두 허용) — 숫자 ID만 유효
_raw = os.getenv("ALLOWED_USER_IDS", "")
ALLOWED_USER_IDS = set()
for x in _raw.split(","):
    x = x.strip()
    if x.isdigit():
        ALLOWED_USER_IDS.add(int(x))
    elif x:
        logger.warning("ALLOWED_USER_IDS에 숫자가 아닌 값 무시됨: %r (숫자 ID를 사용하세요)", x)

# 사용자별 대화 히스토리 (메모리 내)
conversation_histories: dict[int, list] = {}
MAX_HISTORY = 20  # 최근 20개 메시지만 유지


def is_allowed(user_id: int) -> bool:
    return not ALLOWED_USER_IDS or user_id in ALLOWED_USER_IDS


async def get_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    await update.message.reply_text(
        f"회원님의 Telegram 숫자 ID:\n`{user.id}`\n\n"
        ".env의 ALLOWED_USER_IDS에 이 숫자를 입력하세요.",
        parse_mode="Markdown",
    )



async def clear(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed(update.effective_user.id):
        return
    conversation_histories.pop(update.effective_user.id, None)
    await update.message.reply_text("대화 기록을 초기화했습니다.")


async def today(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed(update.effective_user.id):
        return
    await _schedule_query(update, context, "오늘 일정 알려줘")


async def tomorrow(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed(update.effective_user.id):
        return
    await _schedule_query(update, context, "내일 일정 알려줘")


async def week(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed(update.effective_user.id):
        return
    await _schedule_query(update, context, "이번 주 일정 알려줘")


async def todo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed(update.effective_user.id):
        return
    result = get_latest_todo()
    if "error" in result:
        await update.message.reply_text(f"오류: {result['error']}")
        return
    text = format_todo_for_telegram(result["title"], result["text"], result["modified"])
    await update.message.reply_text(text, parse_mode="Markdown")


async def profile_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed(update.effective_user.id):
        return

    arg = (update.message.text or "").partition(" ")[2].strip()

    # 인자 없으면 현재 프로필/장소 조회
    if not arg:
        data = get_profile()
        lines = []
        if data["profile"]:
            lines.append("프로필:")
            for p in data["profile"]:
                d = f" — {p['description']}" if p.get("description") else ""
                lines.append(f"• {p['key']}: {p['value']}{d}")
        if data["places"]:
            if lines:
                lines.append("")
            lines.append("장소:")
            for pl in data["places"]:
                note = f" ({pl['note']})" if pl.get("note") else ""
                lines.append(f"• {pl['label']}: {pl.get('address', '')}{note}")
        if not lines:
            lines.append("저장된 프로필이 없습니다.")
        lines.append("\n추가: /profile 키 | 값 | 설명(선택)")
        await update.message.reply_text("\n".join(lines))
        return

    # "키 | 값 | 설명" 형식 파싱 (| 구분 — 값/설명에 공백 허용)
    parts = [p.strip() for p in arg.split("|")]
    key = parts[0]
    value = parts[1] if len(parts) > 1 else ""
    desc = parts[2] if len(parts) > 2 and parts[2] else None
    if not key or not value:
        await update.message.reply_text(
            "형식: /profile 키 | 값 | 설명(선택)\n"
            "예: /profile 이름 | 김대성\n"
            "예: /profile 기본 출발지 | 집 | 길찾기 기본 출발지"
        )
        return

    set_profile(key, value, desc)
    msg = f"프로필 저장: {key} = {value}"
    if desc:
        msg += f" ({desc})"
    await update.message.reply_text(msg)


async def _schedule_query(update: Update, context: ContextTypes.DEFAULT_TYPE, query: str) -> None:
    user_id = update.effective_user.id
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")
    history = conversation_histories.get(user_id, [])
    try:
        reply = await asyncio.to_thread(ask_claude, query, history)
    except Exception as e:
        logger.exception("Claude 오류")
        await update.message.reply_text(f"오류가 발생했습니다: {e}")
        return
    history.append({"role": "user", "content": query})
    history.append({"role": "assistant", "content": reply})
    conversation_histories[user_id] = history[-MAX_HISTORY:]
    await update.message.reply_text(reply)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    if not is_allowed(user_id):
        await update.message.reply_text("접근 권한이 없습니다.")
        return

    user_text = update.message.text
    if not user_text:
        return

    # 타이핑 표시
    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id, action="typing"
    )

    history = conversation_histories.get(user_id, [])

    try:
        reply = await asyncio.to_thread(ask_claude, user_text, history)
    except Exception as e:
        logger.exception("Claude 오류")
        await update.message.reply_text(f"오류가 발생했습니다: {e}")
        return

    # 대화 히스토리 업데이트 (user + assistant 쌍으로)
    history.append({"role": "user", "content": user_text})
    history.append({"role": "assistant", "content": reply})
    # 최근 N개만 유지
    conversation_histories[user_id] = history[-MAX_HISTORY:]

    await update.message.reply_text(reply)


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    if not is_allowed(user_id):
        await update.message.reply_text("접근 권한이 없습니다.")
        return

    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id, action="typing"
    )

    caption = update.message.caption or "이 이미지를 보고 내용을 처리해줘."
    history = conversation_histories.get(user_id, [])

    try:
        # 가장 큰 해상도의 사진을 다운로드 (텔레그램 사진은 JPEG)
        photo = update.message.photo[-1]
        tg_file = await photo.get_file()
        buf = await tg_file.download_as_bytearray()
        b64 = base64.standard_b64encode(bytes(buf)).decode()
        images = [{"media_type": "image/jpeg", "data": b64}]

        reply = await asyncio.to_thread(ask_claude, caption, history, images=images)
    except Exception as e:
        logger.exception("이미지 처리 오류")
        await update.message.reply_text(f"오류가 발생했습니다: {e}")
        return

    # 히스토리에는 이미지 원본 대신 텍스트 플레이스홀더만 저장 (용량 절약)
    history.append({"role": "user", "content": f"[이미지 첨부] {caption}"})
    history.append({"role": "assistant", "content": reply})
    conversation_histories[user_id] = history[-MAX_HISTORY:]

    await update.message.reply_text(reply)


async def post_init(application: Application) -> None:
    await application.bot.set_my_commands([
        BotCommand("todo", "Bear todo 리스트 보기"),
        BotCommand("today", "오늘 일정 보기"),
        BotCommand("tomorrow", "내일 일정 보기"),
        BotCommand("week", "이번 주 일정 보기"),
        BotCommand("profile", "프로필 조회/추가 (키 | 값 | 설명)"),
        BotCommand("clear", "대화 기록 초기화"),
        BotCommand("id", "내 Telegram 숫자 ID 조회"),
    ])


def main() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN 환경변수를 설정하세요.")

    app = Application.builder().token(token).post_init(post_init).build()
    app.add_handler(CommandHandler("todo", todo))
    app.add_handler(CommandHandler("today", today))
    app.add_handler(CommandHandler("tomorrow", tomorrow))
    app.add_handler(CommandHandler("week", week))
    app.add_handler(CommandHandler("profile", profile_cmd))
    app.add_handler(CommandHandler("id", get_id))
    app.add_handler(CommandHandler("clear", clear))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("봇 시작...")
    app.run_polling()


if __name__ == "__main__":
    main()
