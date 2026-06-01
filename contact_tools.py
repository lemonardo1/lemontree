import json
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from calendar_tools import get_google_credentials


def get_contacts_service():
    return build("people", "v1", credentials=get_google_credentials())


def _format_person(person: dict) -> dict:
    names = person.get("names", [])
    emails = person.get("emailAddresses", [])
    phones = person.get("phoneNumbers", [])
    bios = person.get("biographies", [])
    return {
        "resource_name": person.get("resourceName", ""),
        "name": names[0].get("displayName", "") if names else "",
        "emails": [e.get("value", "") for e in emails],
        "phones": [p.get("value", "") for p in phones],
        "memo": bios[0].get("value", "") if bios else "",
    }


def search_contacts(query: str, max_results: int = 10) -> dict:
    """이름 또는 이메일로 연락처를 검색합니다."""
    try:
        service = get_contacts_service()
        result = service.people().searchContacts(
            query=query,
            readMask="names,emailAddresses,phoneNumbers,biographies",
            pageSize=min(max_results, 30),
        ).execute()
        contacts = [_format_person(r["person"]) for r in result.get("results", [])]
        return {"contacts": contacts, "count": len(contacts)}
    except HttpError as e:
        return {"error": str(e)}


def list_contacts(max_results: int = 20) -> dict:
    """전체 연락처 목록을 가져옵니다."""
    try:
        service = get_contacts_service()
        result = service.people().connections().list(
            resourceName="people/me",
            pageSize=min(max_results, 50),
            personFields="names,emailAddresses,phoneNumbers,biographies",
            sortOrder="FIRST_NAME_ASCENDING",
        ).execute()
        contacts = [_format_person(p) for p in result.get("connections", [])]
        return {"contacts": contacts, "count": len(contacts)}
    except HttpError as e:
        return {"error": str(e)}


def resolve_attendees(names: list) -> dict:
    """이름 또는 이메일 목록을 받아 연락처에서 이메일을 조회합니다.
    이미 이메일 형식이면 그대로 사용하고, 이름이면 연락처를 검색합니다.
    """
    try:
        service = get_contacts_service()
        resolved = []
        unresolved = []
        ambiguous = []

        for entry in names:
            if "@" in entry:
                resolved.append({"email": entry, "name": "", "source": "direct"})
                continue

            result = service.people().searchContacts(
                query=entry,
                readMask="names,emailAddresses",
                pageSize=5,
            ).execute()

            hits = result.get("results", [])

            # 이메일이 있는 후보만 추림 (한 사람이 여러 이메일이면 각각을 후보로)
            candidates = []
            for hit in hits:
                person = hit.get("person", {})
                cand_name = ((person.get("names") or [{}])[0]).get("displayName", entry)
                for e in person.get("emailAddresses", []):
                    if e.get("value"):
                        candidates.append({"email": e["value"], "name": cand_name})

            if not candidates:
                unresolved.append(entry)
            elif len(candidates) == 1:
                resolved.append({**candidates[0], "source": "contacts"})
            else:
                # 후보가 여럿이면 임의 선택하지 않고 사용자 확인을 받도록 넘긴다
                ambiguous.append({"query": entry, "candidates": candidates})

        return {"resolved": resolved, "unresolved": unresolved, "ambiguous": ambiguous}
    except HttpError as e:
        return {"error": str(e)}


def create_contact(name: str, email: str = None, phone: str = None, memo: str = None) -> dict:
    """새 Google 연락처를 생성합니다. 이름은 필수, 이메일/전화번호/메모는 선택입니다."""
    try:
        service = get_contacts_service()
        body = {"names": [{"givenName": name}]}
        if email:
            body["emailAddresses"] = [{"value": email}]
        if phone:
            body["phoneNumbers"] = [{"value": phone}]
        if memo:
            body["biographies"] = [{"value": memo, "contentType": "TEXT_PLAIN"}]

        created = service.people().createContact(body=body).execute()
        return {"success": True, **_format_person(created)}
    except HttpError as e:
        return {"error": str(e)}


def update_contact(
    resource_name: str,
    name: str = None,
    email: str = None,
    phone: str = None,
    memo: str = None,
) -> dict:
    """기존 Google 연락처를 수정합니다. resource_name은 필수이며,
    search_contacts/list_contacts 결과의 resource_name 값을 사용하세요.
    지정한 필드만 수정되며, 비워두면 기존 값이 유지됩니다.
    """
    try:
        service = get_contacts_service()

        # updateContact는 최신 etag가 필요하므로 먼저 조회합니다.
        existing = service.people().get(
            resourceName=resource_name,
            personFields="names,emailAddresses,phoneNumbers,biographies",
        ).execute()
        before = _format_person(existing)

        body = {"etag": existing["etag"]}
        update_fields = []
        changes = {}  # 변경된 필드별 {이전값, 이후값}

        if name is not None:
            body["names"] = [{"givenName": name}]
            update_fields.append("names")
            changes["name"] = {"before": before["name"], "after": name}
        if email is not None:
            body["emailAddresses"] = [{"value": email}]
            update_fields.append("emailAddresses")
            changes["email"] = {"before": ", ".join(before["emails"]), "after": email}
        if phone is not None:
            body["phoneNumbers"] = [{"value": phone}]
            update_fields.append("phoneNumbers")
            changes["phone"] = {"before": ", ".join(before["phones"]), "after": phone}
        if memo is not None:
            body["biographies"] = [{"value": memo, "contentType": "TEXT_PLAIN"}]
            update_fields.append("biographies")
            changes["memo"] = {"before": before["memo"], "after": memo}

        if not update_fields:
            return {"error": "수정할 필드가 없습니다. name/email/phone/memo 중 하나 이상을 지정하세요."}

        updated = service.people().updateContact(
            resourceName=resource_name,
            updatePersonFields=",".join(update_fields),
            body=body,
        ).execute()
        return {"success": True, "changes": changes, **_format_person(updated)}
    except HttpError as e:
        return {"error": str(e)}


CONTACT_TOOL_DEFINITIONS = [
    {
        "name": "search_contacts",
        "description": "이름 또는 이메일로 Google 연락처를 검색합니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "검색할 이름 또는 이메일"},
                "max_results": {"type": "integer", "description": "최대 결과 수 (기본값 10)", "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_contacts",
        "description": "Google 연락처 전체 목록을 가져옵니다. 연락처 수가 많으면 search_contacts를 권장합니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "max_results": {"type": "integer", "description": "최대 결과 수 (기본값 20)", "default": 20},
            },
        },
    },
    {
        "name": "resolve_attendees",
        "description": "이름 또는 이메일 목록을 받아 Google 연락처에서 이메일을 일괄 조회합니다. 이벤트 참석자를 이름으로 지정할 때 반드시 이 도구로 먼저 이메일을 확인한 뒤 create_event/update_event를 호출하세요.",
        "input_schema": {
            "type": "object",
            "properties": {
                "names": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "조회할 이름 또는 이메일 주소 목록 (예: [\"김철수\", \"alice@example.com\"])",
                },
            },
            "required": ["names"],
        },
    },
    {
        "name": "create_contact",
        "description": "새 Google 연락처를 생성합니다. 사용자가 연락처 추가/저장을 요청할 때 사용하세요.",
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
        "name": "update_contact",
        "description": (
            "기존 Google 연락처를 수정합니다. 사용자가 연락처 수정/변경을 요청할 때 사용하세요. "
            "먼저 search_contacts로 대상 연락처를 찾아 resource_name을 확보한 뒤 호출하세요. "
            "지정한 필드만 수정되고 나머지는 그대로 유지됩니다. "
            "반환되는 changes 필드에는 변경된 각 항목의 before/after 값이 들어 있으며, "
            "응답 메시지에 반드시 '항목: 이전값 -> 이후값' 형식으로 모두 보여줘야 합니다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "resource_name": {"type": "string", "description": "수정할 연락처의 resource_name (search_contacts 결과값, 필수)"},
                "name": {"type": "string", "description": "변경할 이름 (선택)"},
                "email": {"type": "string", "description": "변경할 이메일 주소 (선택)"},
                "phone": {"type": "string", "description": "변경할 전화번호 (선택)"},
                "memo": {"type": "string", "description": "변경할 메모/비고 (선택)"},
            },
            "required": ["resource_name"],
        },
    },
]


def execute_contact_tool(tool_name: str, tool_input: dict) -> str:
    dispatch = {
        "search_contacts": search_contacts,
        "list_contacts": list_contacts,
        "resolve_attendees": resolve_attendees,
        "create_contact": create_contact,
        "update_contact": update_contact,
    }
    fn = dispatch.get(tool_name)
    if not fn:
        return json.dumps({"error": f"알 수 없는 도구: {tool_name}"}, ensure_ascii=False)
    return json.dumps(fn(**tool_input), ensure_ascii=False, default=str)
