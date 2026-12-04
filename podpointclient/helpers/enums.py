"""Enum helpers"""
from enum import Enum


class StrEnum(str, Enum):
    """An Enum whose members are strings, formatting as their value.

    Stands in for enum.StrEnum, which needs Python 3.11."""

    def __str__(self):
        return str(self.value)
