"""Enum helpers"""
from enum import StrEnum


class StringEnum(StrEnum):
    """An Enum whose members are strings, formatting as their value."""

    @staticmethod
    def _generate_next_value_(
        name: str, *_: object
    ) -> str:
        return name
