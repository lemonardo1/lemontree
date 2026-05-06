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
]


def execute_contact_tool(tool_name: str, tool_input: dict) -> str:
    dispatch = {
        "search_contacts": search_contacts,
        "list_contacts": list_contacts,
    }
    fn = dispatch.get(tool_name)
    if not fn:
        return json.dumps({"error": f"알 수 없는 도구: {tool_name}"}, ensure_ascii=False)
    return json.dumps(fn(**tool_input), ensure_ascii=False, default=str)
