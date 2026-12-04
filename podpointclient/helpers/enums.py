"""Enum helpers"""
from enum import Enum


class StringEnum(str, Enum):
    """An Enum whose members are strings, formatting as their value.

    Stands in for enum.StrEnum, which needs Python 3.11."""

    def __str__(self):
        return str(self.value)

    def _generate_next_value_(name, *_):  # pylint: disable=no-self-argument
        return name
