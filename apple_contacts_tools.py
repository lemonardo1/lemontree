import json
import subprocess

# AppleScript 출력 구분자 (데이터에 거의 등장하지 않는 ASCII 제어문자 사용)
_FS = chr(31)  # 레코드 내 필드 구분 (id/name/emails/phones/note)
_RS = chr(30)  # 레코드(사람) 구분
_GS = chr(29)  # 이메일/전화 다중값 구분
# update 시 "변경 안 함"을 나타내는 센티넬 (빈 문자열로 지우는 것과 구분)
# NUL(\x00)은 subprocess argv로 전달할 수 없으므로(ValueError) ESC(27)를 사용
_SKIP = "\x1b__SKIP__\x1b"

# 한 사람을 직렬화하는 공통 AppleScript 핸들러
_SERIALIZE = '''
on serializePerson(p)
  tell application "Contacts"
    set theId to id of p
    set theName to name of p
    if theName is missing value then set theName to ""
    set emailStr to ""
    repeat with e in emails of p
      set emailStr to emailStr & (value of e) & (character id 29)
    end repeat
    set phoneStr to ""
    repeat with ph in phones of p
      set phoneStr to phoneStr & (value of ph) & (character id 29)
    end repeat
    set theNote to note of p
    if theNote is missing value then set theNote to ""
  end tell
  return theId & (character id 31) & theName & (character id 31) & emailStr & (character id 31) & phoneStr & (character id 31) & theNote
end serializePerson
'''


def _run_osascript(script: str, *args) -> str:
    """osascript를 실행하고 stdout을 반환합니다. args는 AppleScript의 argv로 전달됩니다."""
    proc = subprocess.run(
        ["osascript", "-e", script, *[str(a) for a in args]],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "osascript 실행 실패")
    return proc.stdout


def _parse_people(raw: str) -> list:
    """직렬화된 문자열을 연락처 딕셔너리 목록으로 변환합니다."""
    people = []
    for rec in raw.split(_RS):
        rec = rec.strip("\n")
        if not rec:
            continue
        parts = rec.split(_FS)
        if len(parts) < 5:
            continue
        rid, name, emails, phones, note = parts[:5]
        people.append({
            "id": rid,
            "name": name,
            "emails": [v for v in emails.split(_GS) if v],
            "phones": [v for v in phones.split(_GS) if v],
            "memo": note,
        })
    return people


def _is_korean(s: str) -> bool:
    """문자열에 한글 음절이 포함되어 있는지 확인합니다."""
    return any("가" <= ch <= "힣" for ch in s)


def _split_name(name: str) -> tuple:
    """이름을 (first name, last name)으로 분리합니다.
    한국어 이름은 성이 앞에 오므로, 공백이 없으면 첫 글자를 성(last name)으로 봅니다.
    (예: "홍길동" -> first="길동", last="홍"). 공백이 있으면 첫 토큰이 성입니다.
    서양식 이름은 마지막 토큰을 성으로 봅니다 (예: "John Smith" -> first="John", last="Smith").
    """
    name = (name or "").strip()
    if not name:
        return "", ""
    if _is_korean(name):
        if " " in name:
            surname, _, given = name.partition(" ")
            return given.strip(), surname.strip()
        if len(name) >= 2:
            return name[1:], name[0]  # 첫 글자=성, 나머지=이름
        return name, ""  # 한 글자면 그대로 first name
    parts = name.split()
    if len(parts) == 1:
        return parts[0], ""
    return " ".join(parts[:-1]), parts[-1]


def apple_search_contacts(query: str, max_results: int = 10) -> dict:
    """이름으로 애플 연락처(Contacts.app)를 검색합니다."""
    script = _SERIALIZE + '''
on run argv
  set q to item 1 of argv
  set maxN to (item 2 of argv) as integer
  set out to ""
  set cnt to 0
  tell application "Contacts"
    set matches to (every person whose name contains q)
  end tell
  repeat with p in matches
    if cnt is greater than or equal to maxN then exit repeat
    set out to out & my serializePerson(p) & (character id 30)
    set cnt to cnt + 1
  end repeat
  return out
end run
'''
    try:
        raw = _run_osascript(script, query, max_results)
        contacts = _parse_people(raw)
        return {"contacts": contacts, "count": len(contacts)}
    except Exception as e:
        return {"error": str(e)}


def apple_list_contacts(max_results: int = 20) -> dict:
    """애플 연락처 전체 목록을 가져옵니다."""
    script = _SERIALIZE + '''
on run argv
  set maxN to (item 1 of argv) as integer
  set out to ""
  set cnt to 0
  tell application "Contacts"
    set ppl to people
  end tell
  repeat with p in ppl
    if cnt is greater than or equal to maxN then exit repeat
    set out to out & my serializePerson(p) & (character id 30)
    set cnt to cnt + 1
  end repeat
  return out
end run
'''
    try:
        raw = _run_osascript(script, max_results)
        contacts = _parse_people(raw)
        return {"contacts": contacts, "count": len(contacts)}
    except Exception as e:
        return {"error": str(e)}


def apple_get_contact(contact_id: str) -> dict:
    """id로 단일 애플 연락처를 조회합니다."""
    script = _SERIALIZE + '''
on run argv
  set theId to item 1 of argv
  tell application "Contacts"
    set p to person id theId
  end tell
  return my serializePerson(p)
end run
'''
    try:
        raw = _run_osascript(script, contact_id)
        people = _parse_people(raw)
        if not people:
            return {"error": "연락처를 찾을 수 없습니다."}
        return people[0]
    except Exception as e:
        return {"error": str(e)}


def apple_create_contact(name: str, email: str = None, phone: str = None, memo: str = None) -> dict:
    """새 애플 연락처를 생성합니다. 이름은 필수, 이메일/전화/메모는 선택입니다."""
    script = '''
on run argv
  set theFirst to item 1 of argv
  set theLast to item 2 of argv
  set theEmail to item 3 of argv
  set thePhone to item 4 of argv
  set theNote to item 5 of argv
  tell application "Contacts"
    set p to make new person with properties {first name:theFirst, last name:theLast}
    if theEmail is not "" then
      make new email at end of emails of p with properties {label:"work", value:theEmail}
    end if
    if thePhone is not "" then
      make new phone at end of phones of p with properties {label:"mobile", value:thePhone}
    end if
    if theNote is not "" then set note of p to theNote
    save
    return id of p
  end tell
end run
'''
    try:
        first, last = _split_name(name)
        new_id = _run_osascript(script, first, last, email or "", phone or "", memo or "").strip()
        created = apple_get_contact(new_id)
        if "error" in created:
            return {"success": True, "id": new_id, "name": name}
        return {"success": True, **created}
    except Exception as e:
        return {"error": str(e)}


def apple_update_contact(
    contact_id: str,
    name: str = None,
    email: str = None,
    phone: str = None,
    memo: str = None,
) -> dict:
    """기존 애플 연락처를 수정합니다. contact_id는 필수이며,
    apple_search_contacts/apple_list_contacts 결과의 id 값을 사용하세요.
    지정한 필드만 수정되고 나머지는 유지됩니다. 이메일/전화는 기존 값을 덮어씁니다.
    """
    try:
        before = apple_get_contact(contact_id)
        if "error" in before:
            return before

        changes = {}  # 변경된 필드별 {이전값, 이후값}
        if name is not None:
            changes["name"] = {"before": before["name"], "after": name}
        if email is not None:
            changes["email"] = {"before": ", ".join(before["emails"]), "after": email}
        if phone is not None:
            changes["phone"] = {"before": ", ".join(before["phones"]), "after": phone}
        if memo is not None:
            changes["memo"] = {"before": before["memo"], "after": memo}

        if not changes:
            return {"error": "수정할 필드가 없습니다. name/email/phone/memo 중 하나 이상을 지정하세요."}

        script = '''
on run argv
  set theId to item 1 of argv
  set theFirst to item 2 of argv
  set theLast to item 3 of argv
  set theEmail to item 4 of argv
  set thePhone to item 5 of argv
  set theNote to item 6 of argv
  set SKIP to (ASCII character 27) & "__SKIP__" & (ASCII character 27)
  tell application "Contacts"
    set p to person id theId
    if theFirst is not SKIP then set first name of p to theFirst
    if theLast is not SKIP then set last name of p to theLast
    if theEmail is not SKIP then
      delete (every email of p)
      if theEmail is not "" then
        make new email at end of emails of p with properties {label:"work", value:theEmail}
      end if
    end if
    if thePhone is not SKIP then
      delete (every phone of p)
      if thePhone is not "" then
        make new phone at end of phones of p with properties {label:"mobile", value:thePhone}
      end if
    end if
    if theNote is not SKIP then set note of p to theNote
    save
  end tell
end run
'''
        if name is not None:
            first, last = _split_name(name)
        else:
            first = last = _SKIP
        _run_osascript(
            script,
            contact_id,
            first,
            last,
            email if email is not None else _SKIP,
            phone if phone is not None else _SKIP,
            memo if memo is not None else _SKIP,
        )
        updated = apple_get_contact(contact_id)
        result = {"success": True, "changes": changes}
        if "error" not in updated:
            result.update(updated)
        return result
    except Exception as e:
        return {"error": str(e)}


APPLE_CONTACT_TOOL_DEFINITIONS = [
    {
        "name": "apple_search_contacts",
        "description": "이름으로 애플 연락처(macOS Contacts.app)를 검색합니다. Google 연락처가 아닌 맥 로컬 연락처를 찾을 때 사용하세요.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "검색할 이름"},
                "max_results": {"type": "integer", "description": "최대 결과 수 (기본 10)", "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "apple_list_contacts",
        "description": "애플 연락처 전체 목록을 가져옵니다. 연락처가 많으면 apple_search_contacts를 권장합니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "max_results": {"type": "integer", "description": "최대 결과 수 (기본 20)", "default": 20},
            },
        },
    },
    {
        "name": "apple_create_contact",
        "description": "새 애플 연락처를 생성합니다. 사용자가 맥 연락처에 추가/저장을 요청할 때 사용하세요.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "연락처 이름 (필수)"},
                "email": {"type": "string", "description": "이메일 주소 (선택)"},
                "phone": {"type": "string", "description": "전화번호 (선택)"},
                "memo": {"type": "string", "description": "메모/비고 (선택)"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "apple_update_contact",
        "description": (
            "기존 애플 연락처를 수정합니다. 사용자가 맥 연락처 수정/변경을 요청할 때 사용하세요. "
            "먼저 apple_search_contacts로 대상을 찾아 id를 확보한 뒤 호출하세요. "
            "지정한 필드만 수정되고 나머지는 유지됩니다. 이메일/전화는 기존 값을 덮어씁니다. "
            "반환되는 changes 필드에는 변경된 각 항목의 before/after 값이 들어 있으며, "
            "응답 메시지에 반드시 '항목: 이전값 -> 이후값' 형식으로 모두 보여줘야 합니다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "contact_id": {"type": "string", "description": "수정할 연락처의 id (apple_search_contacts 결과값, 필수)"},
                "name": {"type": "string", "description": "변경할 이름 (선택)"},
                "email": {"type": "string", "description": "변경할 이메일 주소 (선택)"},
                "phone": {"type": "string", "description": "변경할 전화번호 (선택)"},
                "memo": {"type": "string", "description": "변경할 메모/비고 (선택)"},
            },
            "required": ["contact_id"],
        },
    },
]


def execute_apple_contact_tool(tool_name: str, tool_input: dict) -> str:
    dispatch = {
        "apple_search_contacts": apple_search_contacts,
        "apple_list_contacts": apple_list_contacts,
        "apple_create_contact": apple_create_contact,
        "apple_update_contact": apple_update_contact,
    }
    fn = dispatch.get(tool_name)
    if not fn:
        return json.dumps({"error": f"알 수 없는 도구: {tool_name}"}, ensure_ascii=False)
    return json.dumps(fn(**tool_input), ensure_ascii=False, default=str)
