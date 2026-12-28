from functools import cached_property

from sigil_ui.introspection.schema import build_schema
from sigil_ui.web.http import Request, Response, json_response


class SchemaHandlers:
    @cached_property
    def _schema(self) -> dict:
        return build_schema()

    def get_schema(self, request: Request) -> Response:
        return json_response(self._schema)

    def routes(self) -> list:
        return [('GET', '/api/schema', self.get_schema)]
