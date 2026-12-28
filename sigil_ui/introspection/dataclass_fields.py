import dataclasses
import typing
from typing import Any

from .field_spec import FieldSpec, split_optional, widget_for_annotation
from .overrides import COMMON_WIDGETS, DESCRIPTIONS


def _default_of(field: dataclasses.Field) -> Any:
    if field.default is not dataclasses.MISSING:
        return field.default
    if field.default_factory is not dataclasses.MISSING:
        return field.default_factory()
    return None


def _is_required(field: dataclasses.Field) -> bool:
    return (
        field.default is dataclasses.MISSING
        and field.default_factory is dataclasses.MISSING
    )


def specs_from_dataclass(
    cls: type, hidden: set[str], widgets: dict[str, dict[str, Any]]
) -> list[FieldSpec]:
    hints = typing.get_type_hints(cls)
    specs = []
    for field in dataclasses.fields(cls):
        if field.name in hidden:
            continue
        annotation = hints[field.name]
        _, nullable = split_optional(annotation)
        specs.append(
            FieldSpec(
                key=field.name,
                widget=widget_for_annotation(annotation),
                help=DESCRIPTIONS.get(field.name, ''),
                default=_default_of(field),
                nullable=nullable,
                required=_is_required(field),
            )
        )
    return [apply_overrides(spec, widgets) for spec in specs]


def apply_overrides(
    spec: FieldSpec, section_widgets: dict[str, dict[str, Any]]
) -> FieldSpec:
    for table in (COMMON_WIDGETS, section_widgets):
        for attribute, value in table.get(spec.key, {}).items():
            setattr(spec, attribute, value)
    return spec
