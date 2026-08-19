"""World state representation."""

from collections.abc import Iterator
from typing import Any, cast

from baffle.types import Component, ComponentDict, StateDict


class _Missing:
    __slots__ = ()


_MISSING = _Missing()


def _validate_component(component: object) -> None:
    if not isinstance(component, Component):
        raise TypeError(
            f"Component keys must be Component objects: {component!r}"
        )


def _copy_components(
    components: ComponentDict,
) -> dict[Component[Any], object]:
    for component in components:
        _validate_component(component)

    return dict(components)


class World:
    """Mutable world state.

    Component values are expected to be immutable. Transactions clone entity
    dictionaries, not arbitrary values stored inside them.
    """

    def __init__(self, state: StateDict | None = None) -> None:
        if state is None:
            state = {}

        self._state = {
            entity: _copy_components(components)
            for entity, components in state.items()
        }

    def has_entity(self, entity: str) -> bool:
        """Report whether an entity exists."""

        return entity in self._state

    def entities(self) -> Iterator[str]:
        """Yield every entity identifier."""

        return iter(self._state)

    def get[T](
        self,
        entity: str,
        component: Component[T],
        *,
        default: T | _Missing = _MISSING,
    ) -> T:
        _validate_component(component)

        try:
            return cast(T, self._state[entity][component])
        except KeyError:
            if default is _MISSING:
                raise

            return cast(T, default)

    def has_component(
        self,
        entity: str,
        component: Component[Any],
    ) -> bool:
        """Report whether an entity has a component."""

        _validate_component(component)
        components = self._state.get(entity)

        return components is not None and component in components

    def query(self, *components: Component[Any]) -> Iterator[str]:
        """Yield entity identifiers containing every requested component."""

        for component in components:
            _validate_component(component)

        for entity, values in self._state.items():
            if all(component in values for component in components):
                yield entity

    def create(self, entity: str, components: ComponentDict) -> None:
        if entity in self._state:
            raise ValueError(f"Entity already exists: {entity}")

        self._state[entity] = _copy_components(components)

    def delete(self, entity: str) -> None:
        del self._state[entity]

    def set[T](
        self,
        entity: str,
        component: Component[T],
        value: T,
    ) -> None:
        _validate_component(component)
        self._state[entity][component] = value

    def unset(self, entity: str, component: Component[Any]) -> None:
        """Remove a component from an existing entity."""

        _validate_component(component)
        del self._state[entity][component]

    def _copy(self) -> "World":
        """Return an independent working copy."""

        return World(self._state)

    def _replace(self, world: "World") -> None:
        """Replace state without retaining aliases to a working world."""

        self._state = {
            entity: dict(components)
            for entity, components in world._state.items()
        }

    def snapshot(self) -> dict[str, dict[Component[Any], object]]:
        """Return an independent snapshot of the entity dictionaries."""

        return {
            entity: dict(components)
            for entity, components in self._state.items()
        }
