import json
from pathlib import Path

# 로컬 연락처(사람) 저장 파일 — Google/애플 연락처에서 못 찾는 사람을 보조 저장
# (개인 데이터 — .gitignore의 data/ 포함)
PEOPLE_FILE = Path("data/people.json")


def _load() -> dict:
    if not PEOPLE_FILE.exists():
        return {"people": {}}
    try:
        data = json.loads(PEOPLE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"people": {}}
    if not isinstance(data.get("people"), dict):
        data["people"] = {}
    return data


def _save(data: dict) -> None:
    PEOPLE_FILE.parent.mkdir(parents=True, exist_ok=True)
    PEOPLE_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _norm(s: str) -> str:
    """검색 비교용 정규화: 소문자화 + 한국어 호칭(님/씨) 제거 + 조사 일부 제거."""
    s = (s or "").strip().lower()
    for suf in ("님", "씨", "랑", "이랑", "하고", "과", "와"):
        if s.endswith(suf) and len(s) > len(suf):
            s = s[: -len(suf)]
            break
    return s


def _as_list(v) -> list:
    """문자열(쉼표 구분) 또는 리스트를 정리된 리스트로 변환합니다."""
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [p.strip() for p in str(v).split(",") if p.strip()]


def save_person(
    name: str,
    relation: str = None,
    email: str = None,
    phone: str = None,
    aliases=None,
    note: str = None,
) -> dict:
    """사람을 로컬 연락처에 저장/갱신합니다. name이 키이며 같은 이름이면 갱신합니다.
    지정한 필드만 갱신되고 나머지는 기존 값을 유지합니다.
    aliases는 별칭(닉네임/영문명) 목록으로, 쉼표 구분 문자열 또는 배열을 받습니다."""
    name = (name or "").strip()
    if not name:
        return {"error": "이름(name)을 지정하세요."}

    data = _load()
    before = data["people"].get(name, {})
    entry = dict(before)  # 기존 값 유지 후 지정 필드만 덮어씀

    if relation is not None:
        entry["relation"] = relation.strip()
    if email is not None:
        entry["emails"] = [email.strip()] if email.strip() else []
    if phone is not None:
        entry["phones"] = [phone.strip()] if phone.strip() else []
    if aliases is not None:
        entry["aliases"] = _as_list(aliases)
    if note is not None:
        entry["note"] = note.strip()

    # 빈 값 정리
    entry = {k: v for k, v in entry.items() if v not in (None, "", [])}
    data["people"][name] = entry
    _save(data)

    return {
        "success": True,
        "action": "updated" if before else "created",
        "name": name,
        **entry,
    }


def find_person(query: str) -> dict:
    """이름/별칭/이메일로 로컬 연락처에서 사람을 찾습니다.
    호칭·조사(님/랑 등)가 붙어 있어도 매칭되도록 정규화해 비교합니다."""
    q = _norm(query)
    if not q:
        return {"matches": [], "count": 0}
    data = _load()
    matches = []
    for name, info in data["people"].items():
        haystack = [name] + info.get("aliases", []) + info.get("emails", [])
        for h in haystack:
            hn = _norm(h)
            if hn and (q in hn or hn in q):
                matches.append({"name": name, **info})
                break
    return {"matches": matches, "count": len(matches)}


def list_people() -> dict:
    """저장된 모든 로컬 연락처를 반환합니다."""
    data = _load()
    people = [{"name": k, **v} for k, v in data["people"].items()]
    return {"people": people, "count": len(people)}


def delete_person(name: str) -> dict:
    """로컬 연락처에서 사람을 삭제합니다."""
    name = (name or "").strip()
    data = _load()
    if name not in data["people"]:
        return {"error": f"'{name}'을(를) 로컬 연락처에서 찾을 수 없습니다."}
    removed = data["people"].pop(name)
    _save(data)
    return {"success": True, "name": name, **removed}


# ── 시스템 프롬프트 주입용 ────────────────────────────────────────────────────

def get_people_context() -> str:
    """저장된 로컬 연락처를 시스템 프롬프트에 끼워 넣을 문자열로 만듭니다.
    저장된 사람이 없으면 빈 문자열을 반환합니다."""
    data = _load()
    if not data["people"]:
        return ""
    lines = ["사람(로컬 연락처):"]
    for name, info in data["people"].items():
        parts = []
        if info.get("relation"):
            parts.append(info["relation"])
        if info.get("emails"):
            parts.append(", ".join(info["emails"]))
        if info.get("phones"):
            parts.append(", ".join(info["phones"]))
        if info.get("aliases"):
            parts.append("별칭: " + ", ".join(info["aliases"]))
        extra = (" · " + " · ".join(parts)) if parts else ""
        note = f" — {info['note']}" if info.get("note") else ""
        lines.append(f"- {name}{extra}{note}")
    return "\n".join(lines)


PEOPLE_TOOL_DEFINITIONS = [
    {
        "name": "save_person",
        "description": (
            "사람을 로컬 연락처(JSON)에 저장/갱신합니다. Google·애플 연락처에 없는 사람을 "
            "보조로 기억해두는 용도입니다. 사용자가 누군가를 소개·언급하거나 저장을 요청하면, "
            "그리고 일정 참석자 등 앞으로 다시 찾을 만한 사람이면 저장하세요. 같은 이름이면 갱신됩니다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "이름 (필수, 키로 사용)"},
                "relation": {"type": "string", "description": "관계 (예: 동료, 친구, 거래처) (선택)"},
                "email": {"type": "string", "description": "이메일 (선택)"},
                "phone": {"type": "string", "description": "전화번호 (선택)"},
                "aliases": {"type": "string", "description": "별칭/닉네임/영문명, 쉼표로 구분 (선택)"},
                "note": {"type": "string", "description": "메모 (선택)"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "find_person",
        "description": (
            "로컬 연락처에서 이름/별칭/이메일로 사람을 찾습니다. Google·애플 연락처에서 사람을 "
            "찾지 못했을 때 반드시 이 도구로도 확인하세요. 호칭/조사(님, ~랑 등)가 붙어 있어도 매칭됩니다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "찾을 이름/별칭/이메일"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_people",
        "description": "저장된 모든 로컬 연락처를 조회합니다.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "delete_person",
        "description": "로컬 연락처에서 사람을 이름으로 삭제합니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "삭제할 사람 이름"},
            },
            "required": ["name"],
        },
    },
]


def execute_people_tool(tool_name: str, tool_input: dict) -> str:
    dispatch = {
        "save_person": save_person,
        "find_person": find_person,
        "list_people": list_people,
        "delete_person": delete_person,
    }
    fn = dispatch.get(tool_name)
    if not fn:
        return json.dumps({"error": f"알 수 없는 도구: {tool_name}"}, ensure_ascii=False)
    return json.dumps(fn(**tool_input), ensure_ascii=False, default=str)
