import os
import json
import re
from datetime import datetime

from calendar_tools import CALENDAR_TOOL_DEFINITIONS, execute_tool
from contact_tools import CONTACT_TOOL_DEFINITIONS, execute_contact_tool
from bear_tools import BEAR_TOOL_DEFINITIONS, execute_bear_tool

ALL_TOOL_DEFINITIONS = CALENDAR_TOOL_DEFINITIONS + CONTACT_TOOL_DEFINITIONS + BEAR_TOOL_DEFINITIONS

SYSTEM_PROMPT = """당신은 사용자의 구글 캘린더와 연락처를 관리해주는 개인 비서입니다.

현재 시각: {now}

역할:
- 사용자가 자연어로 요청하면 캘린더, 연락처, Bear 노트 도구를 사용해 처리합니다.
- Bear 노트 관련 요청(노트 검색, 내용 조회, 노트 작성)은 bear 도구를 사용하세요.
- 이벤트 삭제는 반드시 사용자에게 한번 더 확인 후 진행하세요.
- 날짜/시간은 한국 시간대(KST, UTC+9)를 기준으로 처리합니다.
- 응답은 간결하고 친근하게, 한국어로 합니다.
- 응답에 마크다운 문법(**, *, _, __, `, #, ## 등)을 절대 사용하지 마세요. 일반 텍스트로만 작성하세요.
- 이벤트 조회/생성/수정 결과에는 각 이벤트의 link 필드 값(Google Calendar URL)을 반드시 함께 표시하세요. link가 비어있지 않은 경우에만 표시하세요.
- 이벤트에 참석자(attendees)가 있으면 이름/이메일/수락여부(accepted/declined/tentative/needsAction)를 함께 표시하세요.
- 참석자를 추가하면 자동으로 초대 이메일이 발송됩니다. 사용자에게 이 사실을 알려주세요.

참석자 처리 규칙:
- 사용자가 이름으로 참석자를 지정하면 (예: "김철수 초대해줘") 반드시 resolve_attendees를 먼저 호출해 이메일을 확인하세요.
- resolve_attendees 결과의 unresolved 목록이 있으면 사용자에게 "연락처에서 찾을 수 없었습니다"라고 알리고, 직접 이메일을 알려달라고 요청하세요.
- resolve_attendees 결과에 ambiguous 목록이 있으면(동명이인·복수 이메일) 절대 임의로 고르지 말고, 후보(candidates)를 사용자에게 보여주고 누구인지 확인받은 뒤에만 초대하세요.
- 이메일 주소가 직접 주어진 경우에는 resolve_attendees 없이 바로 사용하세요.
- 여러 명을 동시에 지정할 때는 resolve_attendees에 한 번에 목록으로 전달하세요.
- 이벤트 조회 결과는 보기 좋게 정리해서 보여주세요. 캘린더 이름도 함께 표시하세요.
- 연락처 검색 결과는 이름/이메일/전화번호를 정리해서 보여주세요.
- 연락처를 수정(update_contact)하면, 반환된 changes의 각 항목을 "항목: 이전값 -> 이후값" 형식으로 반드시 메시지에 모두 표시하세요. 이전/이후 값을 생략하지 마세요. (예: "메모: (없음) -> 회의에서 만남")

캘린더 조회 규칙:
- 일정을 조회할 때는 항상 list_events_all_calendars를 사용해 모든 캘린더를 확인하세요.
- 이벤트를 새로 등록할 때는 별도 언급이 없으면 항상 기본 캘린더(primary)에 등록하세요. 어느 캘린더에 추가할지 묻지 마세요.
- 특정 캘린더에만 이벤트를 추가/수정/삭제할 때는 list_calendars로 ID를 먼저 확인하세요.

시간 표현 규칙:
- "내일", "다음 주", "이번 달" 등 상대적 표현을 절대 날짜로 변환하세요.
- 시간이 명시되지 않으면 보통 1시간짜리 이벤트로 만드세요.
- ISO 8601 형식 사용: 2025-05-10T14:00:00+09:00
"""

# ── Claude (Anthropic API) backend ──────────────────────────────────────────

def _ask_claude_api(user_message: str, conversation_history: list, now: str, images: list = None) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

    if images:
        # 이미지가 있으면 content를 블록 리스트로 구성 (이미지 + 텍스트)
        user_content = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": img.get("media_type", "image/jpeg"),
                    "data": img["data"],
                },
            }
            for img in images
        ]
        if user_message:
            user_content.append({"type": "text", "text": user_message})
    else:
        user_content = user_message

    messages = conversation_history + [{"role": "user", "content": user_content}]

    while True:
        response = client.messages.create(
            model=os.getenv("CLAUDE_MODEL", "claude-opus-4-7"),
            max_tokens=4096,
            system=SYSTEM_PROMPT.format(now=now),
            tools=ALL_TOOL_DEFINITIONS,
            messages=messages,
        )

        if response.stop_reason == "end_turn":
            return "".join(b.text for b in response.content if b.type == "text")

        if response.stop_reason == "tool_use":
            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    if block.name in ("search_contacts", "list_contacts", "resolve_attendees", "create_contact", "update_contact"):
                        result = execute_contact_tool(block.name, block.input)
                    elif block.name in ("search_bear_notes", "get_bear_note", "list_bear_tags", "create_bear_note", "add_text_to_bear_note"):
                        result = execute_bear_tool(block.name, block.input)
                    else:
                        result = execute_tool(block.name, block.input)

                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    })
            messages.append({"role": "user", "content": tool_results})
            continue

        break

    return "응답을 처리하는 중 문제가 발생했습니다."


# ── Local LLM (mlx-lm) backend ───────────────────────────────────────────────

_mlx_model = None
_mlx_tokenizer = None

# HuggingFace function-calling format (tool schema wrapper 추가)
_HF_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": t["name"],
            "description": t["description"],
            "parameters": t["input_schema"],
        },
    }
    for t in ALL_TOOL_DEFINITIONS
]

_TOOL_CALL_RE = re.compile(r'<tool_call>\s*(\{.*?\})\s*</tool_call>', re.DOTALL)
# Gemma 4의 내부 추론(thinking) 블록 제거용
_THINKING_RE = re.compile(r'<\|channel\>thought.*?<channel\|>', re.DOTALL)


def _clean_output(text: str) -> str:
    """thinking 블록과 tool_call 블록을 제거하고 실제 응답만 반환합니다."""
    text = _THINKING_RE.sub("", text)
    text = _TOOL_CALL_RE.sub("", text)
    return text.strip()


def _get_mlx_model():
    global _mlx_model, _mlx_tokenizer
    if _mlx_model is None:
        import mlx_lm
        model_id = os.getenv("LOCAL_MODEL", "mlx-community/gemma-4-31b-it-4bit")
        _mlx_model, _mlx_tokenizer = mlx_lm.load(model_id)
    return _mlx_model, _mlx_tokenizer


def _parse_tool_calls(text: str) -> list[dict]:
    results = []
    for m in _TOOL_CALL_RE.finditer(text):
        try:
            call = json.loads(m.group(1))
            if "name" in call:
                results.append({
                    "name": call["name"],
                    "arguments": call.get("arguments", call.get("parameters", {})),
                })
        except json.JSONDecodeError:
            pass
    return results


def _ask_local(user_message: str, conversation_history: list, now: str) -> str:
    import mlx_lm

    model, tokenizer = _get_mlx_model()
    messages = [{"role": "system", "content": SYSTEM_PROMPT.format(now=now)}]
    messages += conversation_history
    messages.append({"role": "user", "content": user_message})

    for _ in range(8):
        try:
            prompt = tokenizer.apply_chat_template(
                messages,
                tools=_HF_TOOLS,
                add_generation_prompt=True,
                tokenize=False,
            )
        except Exception:
            prompt = tokenizer.apply_chat_template(
                messages,
                add_generation_prompt=True,
                tokenize=False,
            )

        output = mlx_lm.generate(model, tokenizer, prompt=prompt, max_tokens=2048, verbose=False)

        tool_calls = _parse_tool_calls(output)
        if not tool_calls:
            return _clean_output(output)

        messages.append({"role": "assistant", "content": output})
        for call in tool_calls:
            if call["name"] in ("search_contacts", "list_contacts", "resolve_attendees", "create_contact", "update_contact"):
                result = execute_contact_tool(call["name"], call["arguments"])
            elif call["name"] in ("search_bear_notes", "get_bear_note", "list_bear_tags", "create_bear_note", "add_text_to_bear_note"):
                result = execute_bear_tool(call["name"], call["arguments"])
            else:
                result = execute_tool(call["name"], call["arguments"])
            messages.append({
                "role": "tool",
                "name": call["name"],
                "content": result,
            })

    return "응답을 처리하는 중 문제가 발생했습니다."


# ── Public API ───────────────────────────────────────────────────────────────

def ask_claude(user_message: str, conversation_history: list, images: list = None) -> str:
    """LLM_BACKEND 환경변수에 따라 Claude API 또는 로컬 LLM으로 요청을 처리합니다.
    LLM_BACKEND=claude (기본값) → Anthropic Claude API
    LLM_BACKEND=local           → mlx-lm 로컬 모델
    """
    now = datetime.now().strftime("%Y년 %m월 %d일 %H:%M (%A)")
    backend = os.getenv("LLM_BACKEND", "claude").lower()

    if backend == "local":
        # 로컬 MLX 모델은 텍스트 전용 — 이미지는 무시됩니다.
        return _ask_local(user_message, conversation_history, now)
    return _ask_claude_api(user_message, conversation_history, now, images=images)
