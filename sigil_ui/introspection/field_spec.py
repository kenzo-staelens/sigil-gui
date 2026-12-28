import types
import typing
from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class FieldSpec:
    """Everything the UI needs to render one editable property."""

    key: str
    widget: str = 'json'
    label: str = ''
    help: str = ''
    default: Any = None
    options: list[Any] | None = None
    options_source: str | None = None  # name of a UI supplied option list
    nullable: bool = False
    required: bool = False
    advanced: bool = False
    # only relevant for some argparse actions; None means always
    applies_to: list[str] | None = None

    def __post_init__(self) -> None:
        if not self.label:
            self.label = self.key.replace('_', ' ').capitalize()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def split_optional(annotation: Any) -> tuple[Any, bool]:
    """``X | None`` -> (X, True); anything else -> (annotation, False)."""
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        members = [a for a in typing.get_args(annotation) if a is not type(None)]
        if len(members) == 1:
            return members[0], True
    return annotation, False


def widget_for_annotation(annotation: Any) -> str:
    inner, _ = split_optional(annotation)
    if inner is bool:
        return 'bool'
    if inner is int:
        return 'int'
    if inner is str:
        return 'text'
    if typing.get_origin(inner) is list and typing.get_args(inner) == (str,):
        return 'stringlist'
    return 'json'


def widget_for_value(value: Any) -> str:
    """Pick a widget for an argparse parameter from its default value."""
    if isinstance(value, bool):
        return 'bool'
    if isinstance(value, int):
        return 'int'
    if isinstance(value, str):
        return 'text'
    return 'any'
