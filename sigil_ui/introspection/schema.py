"""Assemble the full UI schema from sigil's dataclasses and argparse."""

import platform
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from sigil.models import Argument, ArgumentGroup, ParserConfig

from .argparse_fields import argument_specs, group_specs, parser_specs
from .dataclass_fields import specs_from_dataclass
from sigil_ui.new_sigil import script_stub

from .field_spec import FieldSpec
from .overrides import (
    ARGUMENT_WIDGETS,
    COMMAND_WIDGETS,
    HIDDEN_ARGUMENT_FIELDS,
    HIDDEN_COMMAND_FIELDS,
    HIDDEN_GROUP_FIELDS,
)

# The manifest has no dataclass in sigil (it is a plain dict, see
# schemas/manifest.v2.schema.json), so its known keys are listed here.
MANIFEST_FIELDS = [
    FieldSpec('name', 'text', required=True, help='Human readable project name.'),
    FieldSpec('description', 'textarea', nullable=True),
    FieldSpec('version', 'text', help='Version of this sigil, e.g. 1.0.0.'),
    FieldSpec('author', 'text', nullable=True),
    FieldSpec('license', 'text', nullable=True),
    FieldSpec(
        'depends',
        'dependency-list',
        help='Other sigils this one needs, by their root command name.',
    ),
    FieldSpec('manifest_version', 'text', advanced=True, help='Format version, v2.'),
    FieldSpec(
        'include',
        'stringlist',
        advanced=True,
        help='Definition files, globs allowed (yml/*.yml).',
    ),
]


def _command_fields() -> list[FieldSpec]:
    own = specs_from_dataclass(ParserConfig, HIDDEN_COMMAND_FIELDS, COMMAND_WIDGETS)
    known = {s.key for s in own} | HIDDEN_COMMAND_FIELDS
    return [*own, *parser_specs(known)]


def _argument_fields() -> list[FieldSpec]:
    own = specs_from_dataclass(Argument, HIDDEN_ARGUMENT_FIELDS, ARGUMENT_WIDGETS)
    known = {s.key for s in own} | HIDDEN_ARGUMENT_FIELDS
    return [*own, *argument_specs(known)]


def _group_fields(mutex: bool) -> list[FieldSpec]:
    # ArgumentGroup carries no user facing fields beyond argparse's own
    specs_from_dataclass(ArgumentGroup, HIDDEN_GROUP_FIELDS, {})
    return group_specs(mutex)


def _dump(specs: list[FieldSpec]) -> list[dict[str, Any]]:
    return [spec.to_dict() for spec in specs]


def _sigil_version() -> str:
    try:
        return version('sigil-cli')
    except PackageNotFoundError:
        return 'unknown'


def build_schema() -> dict[str, Any]:
    return {
        'meta': {'sigil': _sigil_version(), 'python': platform.python_version()},
        'templates': {'script': script_stub()},
        'manifest': _dump(MANIFEST_FIELDS),
        'command': _dump(_command_fields()),
        'argument': _dump(_argument_fields()),
        'group': _dump(_group_fields(mutex=False)),
        'mutex': _dump(_group_fields(mutex=True)),
    }
