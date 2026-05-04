# lemontree 🍋

Claude AI + Google Calendar를 연동한 Telegram 캘린더 관리 봇.
자연어로 일정을 추가·조회·수정·삭제할 수 있습니다.

## 기능

- 자연어로 일정 추가: "내일 오후 3시에 팀 미팅 추가해줘"
- 일정 조회: "이번 주 일정 보여줘"
- 일정 수정·삭제: "5월 10일 회의 2시간 뒤로 미뤄줘"
- 대화 히스토리 유지 (최근 20개 메시지)
- LLM 백엔드 선택: Claude API 또는 로컬 MLX 모델

## 요구사항

- Python 3.14+
- Telegram Bot Token (BotFather)
- Anthropic API Key (Claude 백엔드 사용 시)
- Google Calendar API 사용 권한

## 설치

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 설정

`.env.example`을 복사해 `.env`를 만들고 값을 채워주세요.

```bash
cp .env.example .env
```

| 변수 | 설명 |
|------|------|
| `TELEGRAM_BOT_TOKEN` | BotFather에서 발급받은 토큰 |
| `ANTHROPIC_API_KEY` | Anthropic API 키 |
| `LLM_BACKEND` | `claude` (기본) 또는 `local` |
| `LOCAL_MODEL` | 로컬 MLX 모델 경로 |
| `ALLOWED_USER_IDS` | 허용할 Telegram 숫자 ID (쉼표 구분, 비워두면 전체 허용) |
| `GOOGLE_CALENDAR_ID` | Google Calendar ID (기본값: `primary`) |

### Google Calendar 인증

Google Cloud Console에서 OAuth 2.0 클라이언트 ID를 발급받아
`credentials/google_credentials.json`에 저장하세요.
최초 실행 시 브라우저 인증 후 `credentials/token.json`이 자동 생성됩니다.

## 실행

```bash
source .venv/bin/activate
python bot.py
```

### 백그라운드 자동 실행 (macOS)

launchd를 사용해 로그인 시 자동으로 백그라운드에서 실행됩니다.

```bash
# 서비스 등록 (최초 1회)
launchctl load ~/Library/LaunchAgents/com.lemontree.bot.plist

# 서비스 중지
launchctl unload ~/Library/LaunchAgents/com.lemontree.bot.plist

# 로그 확인
tail -f ~/lemontree/bot.log
tail -f ~/lemontree/bot.error.log
```

## 프로젝트 구조

```
lemontree/
├── bot.py              # Telegram 봇 진입점
├── claude_client.py    # Claude API / 로컬 LLM 클라이언트
├── calendar_tools.py   # Google Calendar 도구 함수
├── requirements.txt
├── .env.example
└── credentials/        # Google OAuth 인증 파일 (git 제외)
```
