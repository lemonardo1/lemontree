import os
import logging
from dotenv import load_dotenv

load_dotenv()  # .env를 먼저 로드해야 claude_client 모듈 초기화 시 API 키가 유효함

from telegram import Update, BotCommand
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from claude_client import ask_claude
from bear_tools import get_latest_todo, format_todo_for_telegram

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


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_allowed(update.effective_user.id):
        return
    await update.message.reply_text(
        "안녕하세요! 캘린더 & 연락처 관리 봇입니다\n\n"
        "자연어로 일정과 연락처를 관리해드려요. 예를 들어:\n"
        "• 내일 오후 3시에 팀 미팅 추가해줘\n"
        "• 이번 주 일정 보여줘\n"
        "• 5월 10일 회의 2시간 뒤로 미뤄줘\n"
        "• 김철수 전화번호 알려줘\n"
        "• 홍길동 이메일 찾아줘\n\n"
        "/clear - 대화 기록 초기화"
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


async def _schedule_query(update: Update, context: ContextTypes.DEFAULT_TYPE, query: str) -> None:
    user_id = update.effective_user.id
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")
    history = conversation_histories.get(user_id, [])
    try:
        reply = ask_claude(query, history)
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
        reply = ask_claude(user_text, history)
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


async def post_init(application: Application) -> None:
    await application.bot.set_my_commands([
        BotCommand("start", "봇 시작 및 사용법 안내"),
        BotCommand("todo", "Bear todo 리스트 보기"),
        BotCommand("today", "오늘 일정 보기"),
        BotCommand("tomorrow", "내일 일정 보기"),
        BotCommand("week", "이번 주 일정 보기"),
        BotCommand("clear", "대화 기록 초기화"),
        BotCommand("id", "내 Telegram 숫자 ID 조회"),
    ])


def main() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN 환경변수를 설정하세요.")

    app = Application.builder().token(token).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("todo", todo))
    app.add_handler(CommandHandler("today", today))
    app.add_handler(CommandHandler("tomorrow", tomorrow))
    app.add_handler(CommandHandler("week", week))
    app.add_handler(CommandHandler("id", get_id))
    app.add_handler(CommandHandler("clear", clear))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("봇 시작...")
    app.run_polling()


if __name__ == "__main__":
    main()
