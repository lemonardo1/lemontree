# 추가해볼만한 기능 / 개선 (plan)

앞으로 검토·구현할 후보 목록. 우선순위는 대략 위에서 아래 순.

## 1. 이메일(Gmail) 발송 기능

현재 봇에는 메일을 직접 보내는 기능이 없음. (참석자 추가 시 Google 캘린더가 자동 발송하는 초대 메일이 유일)

구현 시:
- OAuth 스코프에 `https://www.googleapis.com/auth/gmail.send` 추가 → **재인증 필요**
  (`credentials/token.json` 삭제 후 브라우저 재동의)
- `gmail_tools.py` 신규: `send_email(to, subject, body, cc=None)`
  - Gmail API `users.messages.send`, MIME(`email.mime`) 메시지 구성 후 base64url 인코딩
- `claude_client.py`의 `ALL_TOOL_DEFINITIONS` / `_TOOL_EXECUTORS`에 등록
- 메일 발송은 되돌릴 수 없는 외부 작업 → 시스템 프롬프트에
  "발송 전 반드시 수신자/제목/본문을 사용자에게 보여주고 확인받기" 규칙 추가
- (확장) 저장된 연락처/프로필과 연계: "김철수한테 메일 보내줘" → resolve_attendees로 주소 확인
- (확장) `users.messages.list`/`get`으로 메일 읽기·요약 (`gmail.readonly` 스코프)

## 2. 프롬프트 캐싱으로 입력 토큰 절감

도구 정의 + 시스템 프롬프트가 매 요청 ~7.4k 입력 토큰을 차지하고, 현재 캐싱 미사용.
- 변하지 않는 부분(도구 정의, 시스템 프롬프트의 고정 영역)을 앞쪽에 두고
  `cache_control` 적용 → 캐시 읽기는 ~0.1배 비용
- 단, 현재 시스템 프롬프트는 `현재 시각: {now}`가 매번 바뀌어 캐시가 깨짐.
  → `now`와 저장 프로필을 시스템 프롬프트 **뒤쪽**(마지막 캐시 분기점 이후)이나
    별도 user 메시지로 옮겨야 효과가 남
- 절감 추정: 고정 prefix(~7k 토큰) 캐시 적중 시 입력 비용 대부분 절감

## 3. 응답 길이/품질 관련

- `max_tokens`가 4096으로 고정 → 긴 응답이 잘릴 수 있음.
  필요 시 상향(스트리밍 동반) 검토
- `stop_reason == "refusal"` 등 특수 케이스 사용자 안내 메시지 개선

## 4. 한국어 두 글자 성씨 대응

`apple_contacts_tools._split_name`은 한글 이름의 첫 글자를 성으로 분리.
남궁/황보/선우/제갈 등 복성은 자동 인식 불가(예: "남궁민수" → 성 "남"으로 처리).
- 복성 화이트리스트를 두어 두 글자 성 우선 매칭

## 5. 저장된 장소 활용 확장

- 저장된 집/회사 주소를 기반으로 길찾기/이동시간 안내(지도 API 연동)
- 일정 생성 시 위치 자동 채움 정교화
