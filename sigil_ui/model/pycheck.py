"""Syntax check of python scripts (compile only, nothing is ever executed)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SyntaxProblem:
    line: int
    message: str


def syntax_problem(text: str, filename: str = '<script>') -> SyntaxProblem | None:
    try:
        compile(text, filename, 'exec', dont_inherit=True)
    except SyntaxError as e:
        return SyntaxProblem(e.lineno or 1, e.msg)
    except (ValueError, RecursionError, MemoryError) as e:  # null bytes, absurdly nested source
        return SyntaxProblem(1, f'{type(e).__name__}: {e}')
    return None
