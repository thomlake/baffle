"""Events processed by Baffle."""

from dataclasses import dataclass, field
from typing import Any

from baffle.types import Component, ComponentDict
from baffle.world import World


@dataclass(frozen=True)
class Event:
    """An occurrence that may be required or reacted to."""

    def apply(self, world: World) -> None:
        """Apply this event's direct state transformation.

        Most higher-level events are signals whose behavior is expressed through
        required child events, so the default transformation is a no-op.
        """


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

    def apply(self, world: World) -> None:
        world.create(self.entity, self.components)


@dataclass(frozen=True)
class Delete(Event):
    """Delete an entity."""

    entity: str

    def apply(self, world: World) -> None:
        world.delete(self.entity)


@dataclass(frozen=True)
class Set[T](Event):
    """Set or create a component on an existing entity."""

    entity: str
    component: Component[T]
    value: T

    def apply(self, world: World) -> None:
        world.set(self.entity, self.component, self.value)


@dataclass(frozen=True)
class Unset(Event):
    """Remove a component from an existing entity."""

    entity: str
    component: Component[Any]

    def apply(self, world: World) -> None:
        world.unset(self.entity, self.component)
