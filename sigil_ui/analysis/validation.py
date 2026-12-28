"""Validate a sigil with sigil's own pipeline (parse, resolve, build).

Mirrors ``sigil validate`` but reads from memory and resolves dependencies from
the repository instead of ``~/.sigil/registry``.
"""

from collections.abc import Callable

from sigil import Builder, Parser, Resolver
from sigil.models import ExitCodes, ParserConfig

from sigil_ui.model.paths import manifest_path
from sigil_ui.model.pycheck import syntax_problem
from sigil_ui.model.scripts import is_helper
from sigil_ui.model.projection import Files

from .bundle_source import BundleSource
from .diagnostic import Diagnostic
from .log_capture import capture_sigil_logs

FilesLookup = Callable[[str], Files | None]


def _load_raw(files: Files) -> tuple[Parser, dict, dict[str, ParserConfig]]:
    parser = Parser(BundleSource(files))
    manifest = parser.get_manifest('', manifest_path(files) or 'manifest.yml')
    return parser, manifest, parser.load('', manifest)


def _effective_script_dir(raw: dict[str, ParserConfig], key: str) -> str | None:
    seen: set[str] = set()
    while key in raw and key not in seen:
        seen.add(key)
        if raw[key].script_dir:
            return raw[key].script_dir
        parent = raw[key].parent
        if not parent:
            break
        key = parent
    return None


def _check_scripts(raw: dict[str, ParserConfig], files: Files) -> list[Diagnostic]:
    found = []
    for key, command in raw.items():
        if not command.script:
            continue
        script_dir = _effective_script_dir(raw, key)
        if not script_dir:
            found.append(Diagnostic('warning', f'"{key}" has a script but no script_dir'))
        elif (path := f'{script_dir}/{command.script}.py') not in files:
            found.append(
                Diagnostic('warning', f'script "{path}" of "{key}" does not exist')
            )
        elif is_helper(files[path]):
            found.append(
                Diagnostic('warning', f'script "{path}" of "{key}" is marked as a helper, not a command')
            )
    return found


def _check_syntax(files: Files) -> list[Diagnostic]:
    found = []
    for path, text in sorted(files.items()):
        if path.endswith('.py') and (problem := syntax_problem(text, path)):
            found.append(Diagnostic('error', f'{path}:{problem.line}: {problem.message}'))
    return found


def _dependency_parsers(
    names: list[str], lookup: FilesLookup, trail: tuple[str, ...] = ()
) -> tuple[dict, list[Diagnostic]]:
    """Resolve dependencies and, recursively, theirs. ``trail`` stops cycles."""
    parsers, problems = {}, []
    for name in names:
        if name in trail:
            problems.append(Diagnostic('error', f'circular dependency: {" → ".join((*trail, name))}'))
            continue
        files = lookup(name)
        if files is None:
            problems.append(Diagnostic('error', f'dependency "{name}" is not in the repository'))
            continue
        parser, manifest, raw = _load_raw(files)
        if 'root' not in raw or raw['root'].name != name:
            problems.append(
                Diagnostic('error', f'dependency "{name}" has a different root command name')
            )
            continue
        nested, nested_problems = _dependency_parsers(
            list(parser.get_dependencies(manifest)), lookup, (*trail, name)
        )
        problems.extend(Diagnostic(p.level, f'{name}: {p.message}') for p in nested_problems)
        resolved = Resolver.resolve_inheritance(raw, nested)
        parsers[name] = (resolved, Builder.build_parent(resolved), f'repository:{name}')
    return parsers, problems


def _run_pipeline(files: Files, lookup: FilesLookup) -> list[Diagnostic]:
    parser, manifest, raw = _load_raw(files)
    dependencies, problems = _dependency_parsers(list(parser.get_dependencies(manifest)), lookup)
    resolved = Resolver.resolve_inheritance(raw, dependencies)
    Builder.build(resolved)
    return [*problems, *_check_scripts(raw, files), *_check_syntax(files)]


def _exit_message(code: object) -> str:
    try:
        return f'sigil stopped: {ExitCodes(code).name}'
    except ValueError:
        return f'sigil stopped with exit code {code}'


def validate_files(files: Files, lookup: FilesLookup) -> list[Diagnostic]:
    extra: list[Diagnostic] = []
    with capture_sigil_logs() as logged:
        try:
            extra = _run_pipeline(files, lookup)
        except SystemExit as e:
            extra = [Diagnostic('error', _exit_message(e.code))]
        except Exception as e:
            extra = [Diagnostic('error', f'{type(e).__name__}: {e}')]
    return [*logged, *extra]
