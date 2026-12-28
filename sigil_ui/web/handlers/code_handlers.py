from sigil_ui.errors import invalid
from sigil_ui.model.code import code_to_view, view_to_code
from sigil_ui.model.pycheck import syntax_problem
from sigil_ui.web.http import Request, Response, json_response


class CodeHandlers:
    """Convert between the structured view and its yaml text (stateless)."""

    def render(self, request: Request) -> Response:
        view = request.json()
        if not isinstance(view, dict):
            raise invalid('a sigil view is required')
        return json_response({'text': view_to_code(view)})

    def parse(self, request: Request) -> Response:
        text = (request.json() or {}).get('text')
        if not isinstance(text, str):
            raise invalid('"text" is required')
        return json_response(code_to_view(text))

    def check_python(self, request: Request) -> Response:
        text = (request.json() or {}).get('text')
        if not isinstance(text, str):
            raise invalid('"text" is required')
        problem = syntax_problem(text)
        return json_response(problem and {'line': problem.line, 'message': problem.message})

    def routes(self) -> list:
        return [
            ('POST', '/api/code/render', self.render),
            ('POST', '/api/code/parse', self.parse),
            ('POST', '/api/check/python', self.check_python),
        ]
