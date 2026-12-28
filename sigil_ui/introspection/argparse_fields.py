"""Derive the editable kwargs of commands, arguments and groups from argparse.

Sigil forwards unknown keys straight to argparse, so whatever argparse of the
running Python accepts is what the UI offers.
"""

import argparse
import builtins
import inspect
from typing import Any

from .dataclass_fields import apply_overrides
from .field_spec import FieldSpec, widget_for_value
from .overrides import (
    ARGUMENT_WIDGETS,
    COMMAND_WIDGETS,
    COMMON_ACTION_PARAMS,
    COMMON_PARSER_PARAMS,
    DESCRIPTIONS,
    HIDDEN_ACTION_PARAMS,
    HIDDEN_PARSER_PARAMS,
)

_SKIPPED_ACTIONS = {'parsers'}  # subparsers are modelled by the command tree


def _parameters(callable_: Any) -> list[inspect.Parameter]:
    return [
        p
        for p in inspect.signature(callable_).parameters.values()
        if p.name != 'self'
        and p.kind not in (p.VAR_KEYWORD, p.VAR_POSITIONAL)
    ]


def _spec_for(
    param: inspect.Parameter, advanced: bool, widgets: dict[str, dict[str, Any]]
) -> FieldSpec:
    default = None if param.default is param.empty else param.default
    return apply_overrides(
        FieldSpec(
            key=param.name,
            widget=widget_for_value(default),
            help=DESCRIPTIONS.get(param.name, ''),
            default=default,
            nullable=default is None,
            advanced=advanced,
        ),
        widgets,
    )


def action_classes() -> dict[str, type]:
    registry = argparse.ArgumentParser()._registries['action']
    return {
        ('store' if name is None else name): cls
        for name, cls in registry.items()
        if name not in _SKIPPED_ACTIONS
    }


def builtin_type_names() -> list[str]:
    """What sigil accepts for ``type:`` (see Argument.__post_init__)."""
    return sorted(
        name
        for name, value in vars(builtins).items()
        if isinstance(value, type)
        and not issubclass(value, BaseException)
        and not name.startswith('_')
    )


def _action_options(key: str) -> list[Any] | None:
    if key == 'type':
        return builtin_type_names()
    return None


def argument_specs(known: set[str]) -> list[FieldSpec]:
    """argparse ``add_argument`` kwargs, minus what sigil's dataclass already has."""
    actions = action_classes()
    owners: dict[str, list[str]] = {}
    params: dict[str, inspect.Parameter] = {}
    for action_name, cls in actions.items():
        for param in _parameters(cls.__init__):
            owners.setdefault(param.name, []).append(action_name)
            params.setdefault(param.name, param)
    # 'action' is the dispatch key itself, not a parameter of any Action
    specs = [
        FieldSpec(
            'action', 'select', default='store', help=DESCRIPTIONS['action'],
            options=sorted(actions),
        )
    ]
    for name, param in params.items():
        if name in known or name in HIDDEN_ACTION_PARAMS or name == 'action':
            continue
        spec = _spec_for(param, name not in COMMON_ACTION_PARAMS, ARGUMENT_WIDGETS)
        spec.options = _action_options(name) or spec.options
        if len(owners[name]) != len(actions):
            spec.applies_to = sorted(owners[name])
        specs.append(spec)
    return specs


def parser_specs(known: set[str]) -> list[FieldSpec]:
    """argparse ``ArgumentParser`` kwargs (+ ``add_parser``'s aliases)."""
    params = _parameters(argparse.ArgumentParser.__init__)
    alias = inspect.Parameter('aliases', inspect.Parameter.KEYWORD_ONLY, default=None)
    specs = []
    for param in [*params, alias]:
        if param.name in known or param.name in HIDDEN_PARSER_PARAMS:
            continue
        spec = _spec_for(param, param.name not in COMMON_PARSER_PARAMS, COMMAND_WIDGETS)
        if param.name == 'aliases':
            spec.widget = 'stringlist'
        specs.append(spec)
    return specs


def group_specs(mutex: bool) -> list[FieldSpec]:
    cls = argparse._MutuallyExclusiveGroup if mutex else argparse._ArgumentGroup
    return [
        _spec_for(p, False, {})
        for p in _parameters(cls.__init__)
        if p.name != 'container'
    ]
