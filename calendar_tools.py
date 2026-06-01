import os
import json
from datetime import datetime, timezone
from pathlib import Path
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/contacts",
]
CREDENTIALS_FILE = Path("credentials/google_credentials.json")
TOKEN_FILE = Path("credentials/token.json")
CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "primary")


def get_google_credentials() -> Credentials:
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDENTIALS_FILE.exists():
                raise FileNotFoundError(
                    "credentials/google_credentials.json 파일이 없습니다. "
                    "Google Cloud Console에서 OAuth 2.0 자격증명을 다운로드하세요."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)

        TOKEN_FILE.parent.mkdir(exist_ok=True)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())

    return creds


def get_calendar_service():
    return build("calendar", "v3", credentials=get_google_credentials())


def list_calendars() -> dict:
    """사용자의 구글 캘린더 목록을 가져옵니다."""
    try:
        service = get_calendar_service()
        result = service.calendarList().list().execute()
        calendars = result.get("items", [])
        formatted = [
            {
                "id": c["id"],
                "name": c.get("summary", ""),
                "primary": c.get("primary", False),
                "access_role": c.get("accessRole", ""),
            }
            for c in calendars
        ]
        return {"calendars": formatted, "count": len(formatted)}
    except HttpError as e:
        return {"error": str(e)}


def list_events(max_results: int = 10, time_min: str = None, time_max: str = None, query: str = None, calendar_id: str = None) -> dict:
    """앞으로 예정된 이벤트 목록을 가져옵니다."""
    try:
        service = get_calendar_service()
        now = datetime.now(timezone.utc).isoformat()
        params = {
            "calendarId": calendar_id or CALENDAR_ID,
            "maxResults": min(max_results, 50),
            "singleEvents": True,
            "orderBy": "startTime",
            "timeMin": time_min or now,
        }
        if time_max:
            params["timeMax"] = time_max
        if query:
            params["q"] = query

        result = service.events().list(**params).execute()
        events = result.get("items", [])

        formatted = []
        for e in events:
            start = e["start"].get("dateTime", e["start"].get("date", ""))
            end = e["end"].get("dateTime", e["end"].get("date", ""))
            formatted.append({
                "id": e["id"],
                "title": e.get("summary", "(제목 없음)"),
                "start": start,
                "end": end,
                "location": e.get("location", ""),
                "description": e.get("description", ""),
                "link": e.get("htmlLink", ""),
            })
        return {"events": formatted, "count": len(formatted)}
    except HttpError as e:
        return {"error": str(e)}


def create_event(
    title: str,
    start_datetime: str,
    end_datetime: str,
    description: str = "",
    location: str = "",
    all_day: bool = False,
    attendees: list = None,
    calendar_id: str = None,
) -> dict:
    """새 이벤트를 생성합니다."""
    try:
        service = get_calendar_service()
        cal_id = calendar_id or CALENDAR_ID
        if all_day:
            event = {
                "summary": title,
                "description": description,
                "location": location,
                "start": {"date": start_datetime[:10]},
                "end": {"date": end_datetime[:10]},
            }
        else:
            event = {
                "summary": title,
                "description": description,
                "location": location,
                "start": {"dateTime": start_datetime, "timeZone": "Asia/Seoul"},
                "end": {"dateTime": end_datetime, "timeZone": "Asia/Seoul"},
            }

        if attendees:
            event["attendees"] = [
                {"email": a} if isinstance(a, str) else {"email": a["email"], **({"displayName": a["name"]} if "name" in a else {})}
                for a in attendees
            ]

        send_updates = "all" if attendees else "none"
        created = service.events().insert(calendarId=cal_id, body=event, sendUpdates=send_updates).execute()
        return {
            "success": True,
            "id": created["id"],
            "title": created.get("summary"),
            "start": created["start"].get("dateTime", created["start"].get("date")),
            "end": created["end"].get("dateTime", created["end"].get("date")),
            "link": created.get("htmlLink", ""),
            "attendees": [a.get("email") for a in created.get("attendees", [])],
        }
    except HttpError as e:
        return {"error": str(e)}


def update_event(
    event_id: str,
    title: str = None,
    start_datetime: str = None,
    end_datetime: str = None,
    description: str = None,
    location: str = None,
    attendees: list = None,
    calendar_id: str = None,
) -> dict:
    """기존 이벤트를 수정합니다."""
    try:
        service = get_calendar_service()
        cal_id = calendar_id or CALENDAR_ID
        event = service.events().get(calendarId=cal_id, eventId=event_id).execute()

        if title is not None:
            event["summary"] = title
        if description is not None:
            event["description"] = description
        if location is not None:
            event["location"] = location
        if start_datetime is not None:
            if "dateTime" in event["start"]:
                event["start"]["dateTime"] = start_datetime
            else:
                event["start"]["date"] = start_datetime[:10]
        if end_datetime is not None:
            if "dateTime" in event["end"]:
                event["end"]["dateTime"] = end_datetime
            else:
                event["end"]["date"] = end_datetime[:10]
        if attendees is not None:
            event["attendees"] = [
                {"email": a} if isinstance(a, str) else {"email": a["email"], **({"displayName": a["name"]} if "name" in a else {})}
                for a in attendees
            ]

        send_updates = "all" if attendees is not None else "none"
        updated = service.events().update(
            calendarId=cal_id, eventId=event_id, body=event, sendUpdates=send_updates
        ).execute()
        return {
            "success": True,
            "id": updated["id"],
            "title": updated.get("summary"),
            "start": updated["start"].get("dateTime", updated["start"].get("date")),
            "attendees": [a.get("email") for a in updated.get("attendees", [])],
        }
    except HttpError as e:
        return {"error": str(e)}


def delete_event(event_id: str, calendar_id: str = None) -> dict:
    """이벤트를 삭제합니다."""
    try:
        service = get_calendar_service()
        service.events().delete(calendarId=calendar_id or CALENDAR_ID, eventId=event_id).execute()
        return {"success": True, "deleted_id": event_id}
    except HttpError as e:
        return {"error": str(e)}


def get_event(event_id: str, calendar_id: str = None) -> dict:
    """특정 이벤트의 상세 정보를 가져옵니다."""
    try:
        service = get_calendar_service()
        event = service.events().get(calendarId=calendar_id or CALENDAR_ID, eventId=event_id).execute()
        return {
            "id": event["id"],
            "title": event.get("summary", "(제목 없음)"),
            "start": event["start"].get("dateTime", event["start"].get("date")),
            "end": event["end"].get("dateTime", event["end"].get("date")),
            "location": event.get("location", ""),
            "description": event.get("description", ""),
            "link": event.get("htmlLink", ""),
            "attendees": [
                {"email": a.get("email"), "name": a.get("displayName", ""), "status": a.get("responseStatus", "")}
                for a in event.get("attendees", [])
            ],
        }
    except HttpError as e:
        return {"error": str(e)}


# Claude tool use를 위한 tool 정의 목록
CALENDAR_TOOL_DEFINITIONS = [
    {
        "name": "list_calendars",
        "description": "사용자의 구글 캘린더 목록을 가져옵니다. calendar_id를 알고 싶을 때 먼저 호출하세요.",
        "input_schema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "list_events_all_calendars",
        "description": "모든 캘린더의 이벤트를 합쳐서 가져옵니다. 사용자가 일정을 물어볼 때 기본으로 사용하세요. 각 이벤트에 calendar_name이 포함됩니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "max_results": {"type": "integer", "description": "가져올 최대 이벤트 수 (기본값 20)", "default": 20},
                "time_min": {"type": "string", "description": "시작 시간 필터 (ISO 8601). 생략하면 현재 시각"},
                "time_max": {"type": "string", "description": "종료 시간 필터 (ISO 8601)"},
                "query": {"type": "string", "description": "이벤트 제목/설명 검색어"},
            },
        },
    },
    {
        "name": "list_events",
        "description": "특정 캘린더 하나에서만 이벤트를 가져옵니다. 캘린더를 지정해야 할 때만 사용하세요. 기본 일정 조회는 list_events_all_calendars를 사용하세요.",
        "input_schema": {
            "type": "object",
            "properties": {
                "max_results": {"type": "integer", "description": "가져올 최대 이벤트 수 (기본값 10, 최대 50)", "default": 10},
                "time_min": {"type": "string", "description": "시작 시간 필터 (ISO 8601, 예: 2025-05-01T00:00:00+09:00). 생략하면 현재 시각"},
                "time_max": {"type": "string", "description": "종료 시간 필터 (ISO 8601)"},
                "query": {"type": "string", "description": "이벤트 제목/설명 검색어"},
                "calendar_id": {"type": "string", "description": "조회할 캘린더 ID (예: primary, ceo@essentialcitronnier.com). 생략하면 기본 캘린더"},
            },
        },
    },
    {
        "name": "create_event",
        "description": "구글 캘린더에 새 이벤트를 만듭니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "이벤트 제목"},
                "start_datetime": {"type": "string", "description": "시작 시각 (ISO 8601, 예: 2025-05-10T14:00:00+09:00) 또는 날짜 (2025-05-10)"},
                "end_datetime": {"type": "string", "description": "종료 시각 (ISO 8601) 또는 날짜"},
                "description": {"type": "string", "description": "이벤트 설명"},
                "location": {"type": "string", "description": "장소"},
                "all_day": {"type": "boolean", "description": "하루 종일 이벤트 여부 (기본값 false)", "default": False},
                "attendees": {
                    "type": "array",
                    "description": "참석자 목록. 이메일 문자열 배열 또는 {email, name} 객체 배열",
                    "items": {
                        "oneOf": [
                            {"type": "string", "description": "참석자 이메일"},
                            {
                                "type": "object",
                                "properties": {
                                    "email": {"type": "string", "description": "참석자 이메일"},
                                    "name": {"type": "string", "description": "참석자 이름 (선택)"},
                                },
                                "required": ["email"],
                            },
                        ]
                    },
                },
                "calendar_id": {"type": "string", "description": "추가할 캘린더 ID. 생략하면 기본 캘린더"},
            },
            "required": ["title", "start_datetime", "end_datetime"],
        },
    },
    {
        "name": "update_event",
        "description": "기존 이벤트를 수정합니다. event_id는 list_events로 먼저 조회하세요.",
        "input_schema": {
            "type": "object",
            "properties": {
                "event_id": {"type": "string", "description": "수정할 이벤트의 ID"},
                "title": {"type": "string", "description": "새 제목"},
                "start_datetime": {"type": "string", "description": "새 시작 시각 (ISO 8601)"},
                "end_datetime": {"type": "string", "description": "새 종료 시각 (ISO 8601)"},
                "description": {"type": "string", "description": "새 설명"},
                "location": {"type": "string", "description": "새 장소"},
                "attendees": {
                    "type": "array",
                    "description": "참석자 목록 (덮어씀). 이메일 문자열 배열 또는 {email, name} 객체 배열. 기존 참석자를 유지하려면 생략하세요.",
                    "items": {
                        "oneOf": [
                            {"type": "string", "description": "참석자 이메일"},
                            {
                                "type": "object",
                                "properties": {
                                    "email": {"type": "string", "description": "참석자 이메일"},
                                    "name": {"type": "string", "description": "참석자 이름 (선택)"},
                                },
                                "required": ["email"],
                            },
                        ]
                    },
                },
                "calendar_id": {"type": "string", "description": "이벤트가 속한 캘린더 ID. 생략하면 기본 캘린더"},
            },
            "required": ["event_id"],
        },
    },
    {
        "name": "delete_event",
        "description": "이벤트를 삭제합니다. 삭제 전 반드시 사용자에게 확인받으세요.",
        "input_schema": {
            "type": "object",
            "properties": {
                "event_id": {"type": "string", "description": "삭제할 이벤트의 ID"},
                "calendar_id": {"type": "string", "description": "이벤트가 속한 캘린더 ID. 생략하면 기본 캘린더"},
            },
            "required": ["event_id"],
        },
    },
    {
        "name": "get_event",
        "description": "특정 이벤트의 상세 정보를 가져옵니다.",
        "input_schema": {
            "type": "object",
            "properties": {
                "event_id": {"type": "string", "description": "조회할 이벤트의 ID"},
                "calendar_id": {"type": "string", "description": "이벤트가 속한 캘린더 ID. 생략하면 기본 캘린더"},
            },
            "required": ["event_id"],
        },
    },
]


def list_events_all_calendars(
    max_results: int = 20,
    time_min: str = None,
    time_max: str = None,
    query: str = None,
) -> dict:
    """모든 캘린더의 이벤트를 합쳐서 가져옵니다. 일정 조회 시 기본으로 사용하세요."""
    try:
        service = get_calendar_service()
        now = datetime.now(timezone.utc).isoformat()

        cal_result = service.calendarList().list().execute()
        calendars = cal_result.get("items", [])

        all_events = []
        for cal in calendars:
            cal_id = cal["id"]
            cal_name = cal.get("summary", cal_id)
            try:
                params = {
                    "calendarId": cal_id,
                    "maxResults": min(max_results, 50),
                    "singleEvents": True,
                    "orderBy": "startTime",
                    "timeMin": time_min or now,
                }
                if time_max:
                    params["timeMax"] = time_max
                if query:
                    params["q"] = query

                result = service.events().list(**params).execute()
                for e in result.get("items", []):
                    start = e["start"].get("dateTime", e["start"].get("date", ""))
                    end = e["end"].get("dateTime", e["end"].get("date", ""))
                    all_events.append({
                        "id": e["id"],
                        "title": e.get("summary", "(제목 없음)"),
                        "start": start,
                        "end": end,
                        "location": e.get("location", ""),
                        "description": e.get("description", ""),
                        "calendar_name": cal_name,
                        "calendar_id": cal_id,
                        "link": e.get("htmlLink", ""),
                    })
            except HttpError:
                continue

        all_events.sort(key=lambda e: e["start"])
        return {"events": all_events[:max_results], "count": len(all_events)}
    except HttpError as e:
        return {"error": str(e)}


def execute_tool(tool_name: str, tool_input: dict) -> str:
    """Claude가 호출한 tool을 실행하고 결과를 반환합니다."""
    dispatch = {
        "list_calendars": list_calendars,
        "list_events_all_calendars": list_events_all_calendars,
        "list_events": list_events,
        "create_event": create_event,
        "update_event": update_event,
        "delete_event": delete_event,
        "get_event": get_event,
    }
    fn = dispatch.get(tool_name)
    if not fn:
        return json.dumps({"error": f"알 수 없는 도구: {tool_name}"}, ensure_ascii=False)
    result = fn(**tool_input)
    return json.dumps(result, ensure_ascii=False, default=str)
