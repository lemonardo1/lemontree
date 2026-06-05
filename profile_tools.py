import json
from pathlib import Path

# 사용자 프로필/장소 저장 파일 (개인 데이터 — .gitignore에 data/ 포함)
PROFILE_FILE = Path("data/profile.json")


def _load() -> dict:
    """저장 파일을 읽어 {"places": {...}, "profile": {...}} 형태로 반환합니다."""
    if not PROFILE_FILE.exists():
        return {"places": {}, "profile": {}}
    try:
        data = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"places": {}, "profile": {}}
    # 키 보정 (외부 편집/구버전 대비)
    if not isinstance(data.get("places"), dict):
        data["places"] = {}
    if not isinstance(data.get("profile"), dict):
        data["profile"] = {}
    # 프로필 값 정규화: 구버전의 문자열 값 -> {"value": ...} 형태로 변환
    for k, v in list(data["profile"].items()):
        if not isinstance(v, dict):
            data["profile"][k] = {"value": v}
    return data


def _save(data: dict) -> None:
    PROFILE_FILE.parent.mkdir(parents=True, exist_ok=True)
    PROFILE_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# ── 장소 ─────────────────────────────────────────────────────────────────────

def set_place(label: str, address: str, note: str = None) -> dict:
    """장소를 라벨(집/회사 등)로 저장하거나 갱신합니다. 이미 있으면 덮어씁니다."""
    label = (label or "").strip()
    address = (address or "").strip()
    if not label:
        return {"error": "라벨(예: 집, 회사)을 지정하세요."}
    if not address:
        return {"error": "주소를 지정하세요."}

    data = _load()
    before = data["places"].get(label)
    entry = {"address": address}
    if note is not None:
        entry["note"] = note.strip()
    elif before and "note" in before:
        entry["note"] = before["note"]  # note 미지정 시 기존 메모 유지
    data["places"][label] = entry
    _save(data)

    return {
        "success": True,
        "action": "updated" if before else "created",
        "label": label,
        **entry,
    }


def get_places() -> dict:
    """저장된 모든 장소를 반환합니다."""
    data = _load()
    places = [{"label": k, **v} for k, v in data["places"].items()]
    return {"places": places, "count": len(places)}


def delete_place(label: str) -> dict:
    """라벨로 저장된 장소를 삭제합니다."""
    label = (label or "").strip()
    data = _load()
    if label not in data["places"]:
        return {"error": f"'{label}' 장소를 찾을 수 없습니다."}
    removed = data["places"].pop(label)
    _save(data)
    return {"success": True, "label": label, **removed}


# ── 자유 프로필 ───────────────────────────────────────────────────────────────

def set_profile(key: str, value: str, description: str = None) -> dict:
    """이름/기본 출발지/선호 등 임의의 프로필 항목을 key-value(-설명)로 저장합니다.
    description은 항목의 용도/맥락 설명(선택)입니다."""
    key = (key or "").strip()
    if not key:
        return {"error": "프로필 항목 이름(key)을 지정하세요."}
    data = _load()
    before = data["profile"].get(key)
    entry = {"value": value}
    if description is not None:
        entry["description"] = description.strip()
    elif before and before.get("description"):
        entry["description"] = before["description"]  # 설명 미지정 시 기존 설명 유지
    data["profile"][key] = entry
    _save(data)
    return {
        "success": True,
        "action": "updated" if before is not None else "created",
        "key": key,
        **entry,
        "before": before.get("value") if before else None,
    }


def get_profile() -> dict:
    """저장된 프로필 항목과 장소를 모두 반환합니다."""
    data = _load()
    profile = [
        {"key": k, "value": v.get("value", ""), **({"description": v["description"]} if v.get("description") else {})}
        for k, v in data["profile"].items()
    ]
    places = [{"label": k, **v} for k, v in data["places"].items()]
    return {"profile": profile, "places": places}


def delete_profile(key: str) -> dict:
    """프로필 항목을 삭제합니다."""
    key = (key or "").strip()
    data = _load()
    if key not in data["profile"]:
        return {"error": f"'{key}' 프로필 항목을 찾을 수 없습니다."}
    removed = data["profile"].pop(key)
    _save(data)
    return {"success": True, "key": key, **removed}


# ── 시스템 프롬프트 주입용 ────────────────────────────────────────────────────

def get_profile_context() -> str:
    """저장된 프로필/장소를 시스템 프롬프트에 끼워 넣을 문자열로 만듭니다.
    저장된 내용이 없으면 빈 문자열을 반환합니다."""
    data = _load()
    lines = []
    if data["profile"]:
        lines.append("프로필:")
        for k, v in data["profile"].items():
            desc = f" — {v['description']}" if v.get("description") else ""
            lines.append(f"- {k}: {v.get('value', '')}{desc}")
    if data["places"]:
        lines.append("저장된 장소:")
        for label, info in data["places"].items():
            note = f" ({info['note']})" if info.get("note") else ""
            lines.append(f"- {label}: {info.get('address', '')}{note}")
    return "\n".join(lines)


PROFILE_TOOL_DEFINITIONS = [
    {
        "name": "set_place",
        "description": (
            "사용자의 장소를 라벨로 저장/갱신합니다. 사용자가 '집은 ~야', '회사 주소는 ~로 해줘'처럼 "
            "자주 가는 곳이나 집/직장 주소를 알려주면 사용하세요. 같은 라벨이면 덮어씁니다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "label": {"type": "string", "description": "장소 라벨 (예: 집, 회사, 헬스장)"},
                "address": {"type": "string", "description": "주소 또는 위치 설명"},
                "note": {"type": "string", "description": "메모 (선택)"},
            },
            "required": ["label", "address"],
        },
    },
    {
        "name": "get_places",
        "description": "저장된 모든 장소를 조회합니다.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "delete_place",
        "description": "라벨로 저장된 장소를 삭제합니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "label": {"type": "string", "description": "삭제할 장소 라벨"},
            },
            "required": ["label"],
        },
    },
    {
        "name": "set_profile",
        "description": (
            "사용자에 대한 임의의 컨텍스트를 key-value(-설명)로 저장합니다 (예: 이름, 기본 출발지, 선호사항). "
            "사용자가 자신에 대한 정보를 알려주고 기억해달라고 하면 사용하세요. 같은 key면 덮어씁니다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "항목 이름 (예: 이름, 기본 출발지)"},
                "value": {"type": "string", "description": "값"},
                "description": {"type": "string", "description": "항목의 용도/맥락 설명 (선택)"},
            },
            "required": ["key", "value"],
        },
    },
    {
        "name": "get_profile",
        "description": "저장된 프로필 항목과 장소를 모두 조회합니다.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "delete_profile",
        "description": "프로필 항목을 key로 삭제합니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "삭제할 항목 이름"},
            },
            "required": ["key"],
        },
    },
]


def execute_profile_tool(tool_name: str, tool_input: dict) -> str:
    dispatch = {
        "set_place": set_place,
        "get_places": get_places,
        "delete_place": delete_place,
        "set_profile": set_profile,
        "get_profile": get_profile,
        "delete_profile": delete_profile,
    }
    fn = dispatch.get(tool_name)
    if not fn:
        return json.dumps({"error": f"알 수 없는 도구: {tool_name}"}, ensure_ascii=False)
    return json.dumps(fn(**tool_input), ensure_ascii=False, default=str)
