from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, eq=False)
class Component[T]:
    """A component key carrying the type of its associated value."""

    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            raise TypeError("Component names must be strings")

        if not self.name:
            raise ValueError("Component names must not be empty")

    def __str__(self) -> str:
        return self.name

    def __repr__(self) -> str:
        return self.name


# Components are nominal keys shared by the rules that define a vocabulary.
type ComponentDict = Mapping[Component[Any], object]
type StateDict = Mapping[str, ComponentDict]
