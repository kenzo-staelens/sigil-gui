import json
from dataclasses import dataclass, field
from typing import IO, Any

from sigil_ui.auth.models import Principal
from sigil_ui.auth.service import SESSION_COOKIE
from sigil_ui.errors import invalid


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    query: dict[str, str]
    body: bytes = b''
    params: dict[str, str] = field(default_factory=dict)
    cookies: dict[str, str] = field(default_factory=dict)
    secure: bool = False  # request came in over https (via a proxy header)
    user_agent: str = ''
    principal: Principal = Principal()

    def json(self) -> Any:
        try:
            return json.loads(self.body or b'null')
        except json.JSONDecodeError as e:
            raise invalid(f'request body is not valid json: {e}') from e


@dataclass
class Response:
    status: int = 200
    body: bytes = b''
    content_type: str = 'application/json'
    headers: dict[str, str] = field(default_factory=dict)
    file: IO[bytes] | None = None  # streamed instead of body, then closed by the server


def json_response(data: Any, status: int = 200) -> Response:
    return Response(status, json.dumps(data).encode())


def text_response(text: str, content_type: str = 'text/plain; charset=utf-8') -> Response:
    return Response(200, text.encode(), content_type)


def cookie_header(name: str, value: str, *, max_age: int, secure: bool, same_site: str = 'Strict') -> str:
    parts = [f'{name}={value}', 'Path=/', f'Max-Age={max_age}', 'HttpOnly', f'SameSite={same_site}']
    return '; '.join([*parts, 'Secure'] if secure else parts)


def signed_out_response(request: Request) -> Response:
    """Answers ok and clears the session cookie."""
    response = json_response({'ok': True})
    response.headers['Set-Cookie'] = cookie_header(SESSION_COOKIE, '', max_age=0, secure=request.secure)
    return response
