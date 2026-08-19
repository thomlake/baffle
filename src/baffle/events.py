"""Events processed by Baffle."""

from dataclasses import dataclass, field
from typing import Any

from baffle.types import Component, ComponentDict


@dataclass(frozen=True)
class Event:
    """An occurrence that may be required, applied, or reacted to."""


@dataclass(frozen=True)
class Rejection:
    """The reason a rule rejected an event."""

    reason: str


@dataclass(frozen=True)
class Rejected(Event):
    """Report the direct rejection within a root transaction."""

    root: Event
    event: Event
    rejection: Rejection


@dataclass(frozen=True)
class Create(Event):
    """Create an entity."""

    entity: str
    components: ComponentDict = field(default_factory=dict)


@dataclass(frozen=True)
class Delete(Event):
    """Delete an entity."""

    entity: str


@dataclass(frozen=True)
class Set[T](Event):
    """Set or create a component on an existing entity."""

    entity: str
    component: Component[T]
    value: T


@dataclass(frozen=True)
class Unset(Event):
    """Remove a component from an existing entity."""

    entity: str
    component: Component[Any]
