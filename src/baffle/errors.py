"""Errors raised by world-state operations."""

from typing import Any

from baffle.types import Component


class WorldError(Exception):
    """Base class for invalid world-state operations."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class EntityNotFoundError(WorldError):
    """An operation required an entity that is not in the world."""

    def __init__(self, entity: str) -> None:
        self.entity = entity
        super().__init__(f"missing entity {entity!r}")


class EntityAlreadyExistsError(WorldError):
    """An operation attempted to create an existing entity."""

    def __init__(self, entity: str) -> None:
        self.entity = entity
        super().__init__(f"entity {entity!r} already exists")


class ComponentNotFoundError(WorldError):
    """An operation required a component that an entity does not have."""

    def __init__(self, entity: str, component: Component[Any]) -> None:
        self.entity = entity
        self.component = component
        super().__init__(f"entity {entity!r} missing component {component!r}")
