from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Component[T]:
    """A name-based component key carrying its value type annotation."""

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


# A component's type parameter guides static analysis; its name is its runtime
# identity, just as a typed dictionary key's annotation is not part of the key.
type ComponentDict = Mapping[Component[Any], object]
type StateDict = Mapping[str, ComponentDict]
