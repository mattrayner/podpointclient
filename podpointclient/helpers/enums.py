"""Enum helpers"""
from enum import Enum


class StringEnum(str, Enum):
    """An Enum whose members are strings, formatting as their value.

    Stands in for enum.StrEnum, which needs Python 3.11."""

    def __str__(self) -> str:
        return str(self.value)

    # Not a staticmethod, which Python 3.9 enums cannot call
    def _generate_next_value_(  # type: ignore[override]  # pylint: disable=no-self-argument
        name: str, *_: object
    ) -> str:
        return name
