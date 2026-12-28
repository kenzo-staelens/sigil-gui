import re
from collections.abc import Callable
from dataclasses import dataclass, replace

from .http import Request, Response

Handler = Callable[[Request], Response]

_PARAM = re.compile(r'\{(\w+)(:path)?\}')


def _compile(pattern: str) -> re.Pattern[str]:
    def to_group(match: re.Match[str]) -> str:
        return f'(?P<{match[1]}>{".+" if match[2] else "[^/]+"})'

    return re.compile('^' + _PARAM.sub(to_group, pattern) + '$')


@dataclass(frozen=True)
class Route:
    method: str
    pattern: re.Pattern[str]
    handler: Handler


class Router:
    def __init__(self) -> None:
        self._routes: list[Route] = []

    def add(self, method: str, pattern: str, handler: Handler) -> None:
        self._routes.append(Route(method, _compile(pattern), handler))

    def add_all(self, routes: list[tuple[str, str, Handler]]) -> None:
        for method, pattern, handler in routes:
            self.add(method, pattern, handler)

    def resolve(self, request: Request) -> tuple[Handler, Request] | None:
        """Find the route for a request; returns its handler and the request
        with path params filled in."""
        for route in self._routes:
            found = route.pattern.match(request.path)
            if found and route.method == request.method:
                return route.handler, replace(request, params=found.groupdict())
        return None
