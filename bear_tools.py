import json
import sqlite3
import subprocess
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

_DB_PATH = Path.home() / "Library/Group Containers/9K33E3U3T4.net.shinyfrog.bear/Application Data/database.sqlite"
# Core Data reference date: 2001-01-01 00:00:00 UTC
_CORE_DATA_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc).timestamp()


def _cd_to_iso(ts) -> str:
    if ts is None:
        return ""
    return datetime.fromtimestamp(float(ts) + _CORE_DATA_EPOCH).strftime("%Y-%m-%d %H:%M")


def _connect():
    # immutable mode: 읽기 전용, Bear가 잠가도 안전
    uri = f"file:{_DB_PATH}?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True)


def search_notes(query: str = "", tag: str = "", max_results: int = 10) -> dict:
    """Bear 노트를 제목/본문 키워드 또는 태그로 검색합니다."""
    try:
        with _connect() as conn:
            conn.row_factory = sqlite3.Row
            if tag:
                sql = """
                    SELECT n.ZUNIQUEIDENTIFIER as id, n.ZTITLE as title,
                           n.ZSUBTITLE as subtitle, n.ZMODIFICATIONDATE as mdate
                    FROM ZSFNOTE n
                    JOIN Z_5TAGS jt ON jt.Z_5NOTES = n.Z_PK
                    JOIN ZSFNOTETAG t ON t.Z_PK = jt.Z_13TAGS
                    WHERE n.ZTRASHED = 0 AND n.ZARCHIVED = 0 AND n.ZENCRYPTED = 0
                      AND (t.ZTITLE = ? OR t.ZTITLE LIKE ?)
                """
                params = [tag, f"{tag}/%"]
                if query:
                    sql += " AND (n.ZTITLE LIKE ? OR n.ZTEXT LIKE ?)"
                    params += [f"%{query}%", f"%{query}%"]
            else:
                sql = """
                    SELECT ZUNIQUEIDENTIFIER as id, ZTITLE as title,
                           ZSUBTITLE as subtitle, ZMODIFICATIONDATE as mdate
                    FROM ZSFNOTE
                    WHERE ZTRASHED = 0 AND ZARCHIVED = 0 AND ZENCRYPTED = 0
                      AND (ZTITLE LIKE ? OR ZTEXT LIKE ?)
                """
                params = [f"%{query}%", f"%{query}%"]

            sql += " ORDER BY ZMODIFICATIONDATE DESC LIMIT ?"
            params.append(max_results)

            rows = conn.execute(sql, params).fetchall()
            notes = [
                {
                    "id": r["id"],
                    "title": r["title"] or "(제목 없음)",
                    "subtitle": r["subtitle"] or "",
                    "modified": _cd_to_iso(r["mdate"]),
                }
                for r in rows
            ]
            return {"notes": notes, "count": len(notes)}
    except Exception as e:
        return {"error": str(e)}


def get_note(title: str = "", note_id: str = "") -> dict:
    """노트 제목 또는 ID로 노트 전체 내용을 가져옵니다."""
    try:
        with _connect() as conn:
            conn.row_factory = sqlite3.Row
            if note_id:
                row = conn.execute(
                    "SELECT ZUNIQUEIDENTIFIER as id, ZTITLE as title, ZTEXT as text, "
                    "ZMODIFICATIONDATE as mdate, ZCREATIONDATE as cdate "
                    "FROM ZSFNOTE WHERE ZUNIQUEIDENTIFIER = ? AND ZENCRYPTED = 0",
                    [note_id],
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT ZUNIQUEIDENTIFIER as id, ZTITLE as title, ZTEXT as text, "
                    "ZMODIFICATIONDATE as mdate, ZCREATIONDATE as cdate "
                    "FROM ZSFNOTE WHERE ZTITLE = ? AND ZTRASHED = 0 AND ZENCRYPTED = 0 "
                    "ORDER BY ZMODIFICATIONDATE DESC LIMIT 1",
                    [title],
                ).fetchone()
            if not row:
                return {"error": "노트를 찾을 수 없습니다."}

            # 태그 조회
            tags = conn.execute(
                "SELECT t.ZTITLE FROM ZSFNOTETAG t "
                "JOIN Z_5TAGS jt ON jt.Z_13TAGS = t.Z_PK "
                "JOIN ZSFNOTE n ON n.Z_PK = jt.Z_5NOTES "
                "WHERE n.ZUNIQUEIDENTIFIER = ?",
                [row["id"]],
            ).fetchall()

            return {
                "id": row["id"],
                "title": row["title"] or "(제목 없음)",
                "text": row["text"] or "",
                "tags": [t[0] for t in tags],
                "modified": _cd_to_iso(row["mdate"]),
                "created": _cd_to_iso(row["cdate"]),
            }
    except Exception as e:
        return {"error": str(e)}


def list_tags() -> dict:
    """Bear의 모든 태그 목록을 반환합니다."""
    try:
        with _connect() as conn:
            rows = conn.execute(
                "SELECT ZTITLE FROM ZSFNOTETAG ORDER BY ZTITLE"
            ).fetchall()
            return {"tags": [r[0] for r in rows], "count": len(rows)}
    except Exception as e:
        return {"error": str(e)}


def create_note(title: str, text: str = "", tags: str = "") -> dict:
    """Bear에 새 노트를 생성합니다."""
    try:
        params = {"title": title, "text": text, "show_window": "no"}
        if tags:
            params["tags"] = tags
        url = "bear://x-callback-url/create?" + urllib.parse.urlencode(params)
        subprocess.run(["open", url], check=True)
        return {"success": True, "title": title}
    except Exception as e:
        return {"error": str(e)}


def add_text_to_note(text: str, title: str = "", note_id: str = "", mode: str = "append") -> dict:
    """Bear 노트에 텍스트를 추가합니다. mode: append / prepend / replace_all"""
    try:
        params = {"text": text, "mode": mode, "new_line": "yes", "show_window": "no"}
        if note_id:
            params["id"] = note_id
        elif title:
            params["title"] = title
        else:
            return {"error": "title 또는 note_id가 필요합니다."}
        url = "bear://x-callback-url/add-text?" + urllib.parse.urlencode(params)
        subprocess.run(["open", url], check=True)
        return {"success": True}
    except Exception as e:
        return {"error": str(e)}


def get_latest_todo() -> dict:
    """todo 태그의 가장 최근 노트를 가져와 텔레그램용으로 포맷합니다."""
    try:
        with _connect() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT n.ZUNIQUEIDENTIFIER as id, n.ZTITLE as title, n.ZTEXT as text,
                       n.ZMODIFICATIONDATE as mdate
                FROM ZSFNOTE n
                JOIN Z_5TAGS jt ON jt.Z_5NOTES = n.Z_PK
                JOIN ZSFNOTETAG t ON t.Z_PK = jt.Z_13TAGS
                WHERE n.ZTRASHED = 0 AND n.ZARCHIVED = 0 AND n.ZENCRYPTED = 0
                  AND t.ZTITLE = 'todo'
                ORDER BY n.ZMODIFICATIONDATE DESC
                LIMIT 1
                """,
            ).fetchone()
            if not row:
                return {"error": "todo 태그 노트를 찾을 수 없습니다."}
            return {
                "id": row["id"],
                "title": row["title"] or "(제목 없음)",
                "text": row["text"] or "",
                "modified": _cd_to_iso(row["mdate"]),
            }
    except Exception as e:
        return {"error": str(e)}


def format_todo_for_telegram(title: str, text: str, modified: str) -> str:
    """Bear 마크다운 체크박스를 텔레그램 텍스트로 변환합니다."""
    lines = text.split("\n")
    out = [f"📋 *{title}*", f"_수정: {modified}_", ""]

    for line in lines:
        stripped = line.rstrip()
        # 제목 줄(노트 제목과 동일) 스킵
        if stripped == title:
            continue
        # 태그 줄 스킵 (#todo 등)
        if stripped.startswith("#") and len(stripped.split()) == 1:
            continue
        # 미완료 체크박스
        if stripped.lstrip().startswith("- [ ]"):
            indent = len(stripped) - len(stripped.lstrip())
            item = stripped.lstrip()[5:].strip()
            prefix = "  " * (indent // 2)
            out.append(f"{prefix}☐ {item}")
        # 완료 체크박스
        elif stripped.lstrip().startswith("- [x]") or stripped.lstrip().startswith("- [X]"):
            indent = len(stripped) - len(stripped.lstrip())
            item = stripped.lstrip()[5:].strip()
            prefix = "  " * (indent // 2)
            out.append(f"{prefix}✔ ~{item}~")
        # 빈 줄 (그룹 구분)
        elif stripped == "":
            out.append("")
        # 나머지 일반 텍스트는 스킵 (태그, 메타 등)

    # 연속 빈 줄 정리
    result = []
    prev_blank = False
    for line in out:
        if line == "":
            if not prev_blank:
                result.append(line)
            prev_blank = True
        else:
            result.append(line)
            prev_blank = False

    return "\n".join(result).strip()


BEAR_TOOL_DEFINITIONS = [
    {
        "name": "search_bear_notes",
        "description": "Bear 노트를 키워드 또는 태그로 검색합니다. 노트 목록(제목, 수정일)을 반환합니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "제목/본문 검색어. 생략하면 전체"},
                "tag": {"type": "string", "description": "태그 이름으로 필터링 (예: work, project/alpha)"},
                "max_results": {"type": "integer", "description": "최대 결과 수 (기본 10)", "default": 10},
            },
        },
    },
    {
        "name": "get_bear_note",
        "description": "Bear 노트의 전체 내용을 가져옵니다. title 또는 note_id 중 하나를 전달하세요.",
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "노트 제목"},
                "note_id": {"type": "string", "description": "노트 고유 ID (search_bear_notes 결과의 id)"},
            },
        },
    },
    {
        "name": "list_bear_tags",
        "description": "Bear의 모든 태그 목록을 반환합니다.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "create_bear_note",
        "description": "Bear에 새 노트를 생성합니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "노트 제목"},
                "text": {"type": "string", "description": "노트 본문 (마크다운 지원)"},
                "tags": {"type": "string", "description": "쉼표로 구분된 태그 (예: work,project/alpha)"},
            },
            "required": ["title"],
        },
    },
    {
        "name": "add_text_to_bear_note",
        "description": "Bear 노트에 텍스트를 추가하거나 교체합니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "추가할 텍스트"},
                "title": {"type": "string", "description": "노트 제목"},
                "note_id": {"type": "string", "description": "노트 고유 ID"},
                "mode": {"type": "string", "description": "append(기본) / prepend / replace_all", "default": "append"},
            },
            "required": ["text"],
        },
    },
]


def execute_bear_tool(tool_name: str, tool_input: dict) -> str:
    dispatch = {
        "search_bear_notes": search_notes,
        "get_bear_note": get_note,
        "list_bear_tags": list_tags,
        "create_bear_note": create_note,
        "add_text_to_bear_note": add_text_to_note,
    }
    fn = dispatch.get(tool_name)
    if not fn:
        return json.dumps({"error": f"알 수 없는 도구: {tool_name}"}, ensure_ascii=False)
    result = fn(**tool_input)
    return json.dumps(result, ensure_ascii=False, default=str)
