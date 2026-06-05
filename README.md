# lemontree 🍋

텔레그램 연동 비서 (캘린더, 연락처, Bear 노트, 프로필)

Claude AI를 백엔드로 자연어로 일정 관리, 연락처 검색, Bear 노트 작성, 개인 컨텍스트 기억까지 처리하는 Telegram 개인 비서 봇.

## 기능

### 캘린더
- 일정 추가: "내일 오후 3시에 팀 미팅 추가해줘"
- 일정 조회: "이번 주 일정 보여줘" (모든 캘린더 통합 조회)
- 일정 수정·삭제: "5월 10일 회의 2시간 뒤로 미뤄줘"
- 새 이벤트는 별도 지정 없으면 기본 캘린더(primary)에 자동 등록
- 일정 관련 응답에는 Google Calendar 링크 자동 포함

### 연락처
- 연락처 검색·생성·수정: "김철수 연락처 찾아줘", "홍길동 추가해줘"
- Google 연락처와 애플(맥) 연락처 모두 지원 (애플 연락처는 한국어 이름의 성/이름 자동 분리)
- 이름/이메일/전화번호 정보 조회
- 로컬 연락처(people): Google/애플 연락처에 없는 사람을 `data/people.json`에 보조 저장
  - "강찬규 동료로 저장해줘" → 이름/관계/이메일/별칭/메모 기록
  - 호칭·조사가 붙은 이름("강찬규랑", "강찬규님")이나 별칭/영문명으로도 검색
  - 저장된 사람은 매 대화에 자동 반영 → 에이전트가 더 잘 찾음

### Bear 노트
- 노트 검색: "프로젝트 관련 노트 찾아줘"
- 노트 내용 조회 및 태그 목록 확인
- 새 노트 작성 및 기존 노트에 내용 추가

### 프로필 / 장소 기억
- 집·회사·자주 가는 곳을 라벨로 저장: "집 주소는 ~로 저장해줘"
- 이름·기본 출발지 등 개인 컨텍스트 저장: "내 이름 기억해줘"
- 저장된 정보는 매 대화에 자동 반영 → "집에서 7시 미팅" 같은 요청에 주소 자동 활용
- 텔레그램 명령으로도 관리: `/profile` 조회, `/profile 키 | 값 | 설명(선택)` 추가
- 데이터는 로컬 `data/profile.json`에 저장 (git 제외)

### 기타
- 이미지 첨부 처리 (사진 전송 시 내용 분석)
- 대화 히스토리 유지 (최근 20개 메시지)
- LLM 백엔드 선택: Claude API 또는 로컬 MLX 모델

## 요구사항

- Python 3.14+
- Telegram Bot Token (BotFather)
- Anthropic API Key (Claude 백엔드 사용 시)
- Google Calendar / Contacts API 사용 권한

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
| `CLAUDE_MODEL` | 사용할 Claude 모델 (기본값: `claude-sonnet-4-6`) |
| `LLM_BACKEND` | `claude` (기본) 또는 `local` |
| `LOCAL_MODEL` | 로컬 MLX 모델 경로 (기본값: `mlx-community/gemma-4-31b-it-4bit`) |
| `ALLOWED_USER_IDS` | 허용할 Telegram 숫자 ID (쉼표 구분, 비워두면 전체 허용) |
| `GOOGLE_CALENDAR_ID` | 기본 캘린더 ID (기본값: `primary`) |

### Google API 인증

Google Cloud Console에서 OAuth 2.0 클라이언트 ID를 발급받아
`credentials/google_credentials.json`에 저장하세요.
최초 실행 시 브라우저 인증 후 `credentials/token.json`이 자동 생성됩니다.

캘린더와 연락처 API 모두 활성화 필요:
- Google Calendar API
- Google People API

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

# 서비스 재시작
launchctl stop com.lemontree.bot && launchctl start com.lemontree.bot

# 서비스 상태 확인
launchctl list com.lemontree.bot

# 로그 확인
tail -f ~/lemontree/bot.log
tail -f ~/lemontree/bot.error.log
```

## 프로젝트 구조

```
lemontree/
├── bot.py                  # Telegram 봇 진입점
├── claude_client.py        # Claude API / 로컬 LLM 클라이언트 및 시스템 프롬프트
├── calendar_tools.py       # Google Calendar 도구 함수
├── contact_tools.py        # Google 연락처 도구 함수
├── apple_contacts_tools.py # 애플(맥) 연락처 도구 함수 (AppleScript)
├── bear_tools.py           # Bear 노트 도구 함수
├── profile_tools.py        # 사용자 프로필/장소 저장 도구 함수
├── people_tools.py         # 로컬 연락처(사람) 저장/검색 도구 함수
├── plan.md                 # 추가 검토 기능 목록
├── requirements.txt
├── .env.example
├── credentials/            # Google OAuth 인증 파일 (git 제외)
└── data/                   # 프로필/장소 저장 (git 제외)
```
