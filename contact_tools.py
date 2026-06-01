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
    return {
        "name": names[0].get("displayName", "") if names else "",
        "emails": [e.get("value", "") for e in emails],
        "phones": [p.get("value", "") for p in phones],
    }


def search_contacts(query: str, max_results: int = 10) -> dict:
    """이름 또는 이메일로 연락처를 검색합니다."""
    try:
        service = get_contacts_service()
        result = service.people().searchContacts(
            query=query,
            readMask="names,emailAddresses,phoneNumbers",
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
            personFields="names,emailAddresses,phoneNumbers",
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
            if not hits:
                unresolved.append(entry)
                continue

            person = hits[0]["person"]
            emails = person.get("emailAddresses", [])
            name = (person.get("names", [{}])[0]).get("displayName", entry)

            if emails:
                resolved.append({"email": emails[0]["value"], "name": name, "source": "contacts"})
            else:
                unresolved.append(entry)

        return {"resolved": resolved, "unresolved": unresolved}
    except HttpError as e:
        return {"error": str(e)}


def create_contact(name: str, email: str = None, phone: str = None) -> dict:
    """새 Google 연락처를 생성합니다. 이름은 필수, 이메일/전화번호는 선택입니다."""
    try:
        service = get_contacts_service()
        body = {"names": [{"givenName": name}]}
        if email:
            body["emailAddresses"] = [{"value": email}]
        if phone:
            body["phoneNumbers"] = [{"value": phone}]

        created = service.people().createContact(body=body).execute()
        return {"success": True, **_format_person(created)}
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
            },
            "required": ["name"],
        },
    },
]


def execute_contact_tool(tool_name: str, tool_input: dict) -> str:
    dispatch = {
        "search_contacts": search_contacts,
        "list_contacts": list_contacts,
        "resolve_attendees": resolve_attendees,
        "create_contact": create_contact,
    }
    fn = dispatch.get(tool_name)
    if not fn:
        return json.dumps({"error": f"알 수 없는 도구: {tool_name}"}, ensure_ascii=False)
    return json.dumps(fn(**tool_input), ensure_ascii=False, default=str)
