"""Events processed by Baffle."""

import operator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal, cast

from baffle.errors import (
    ComponentNotFoundError,
    EntityAlreadyExistsError,
    EntityNotFoundError,
)
from baffle.types import Component, ComponentDict
from baffle.world import World


@dataclass(frozen=True)
class Rejection:
    """The reason a rule or event rejected an event."""

    reason: str


@dataclass(frozen=True)
class Event:
    """An occurrence that may be required or reacted to."""

    def apply(self, world: World) -> Rejection | None:
        """Apply this event's direct state transformation.

        Most higher-level events are signals whose behavior is expressed through
        required child events, so the default transformation is a no-op.
        """

        return None


@dataclass(frozen=True)
class Rejected(Event):
    """Report the direct rejection within a root transaction."""

    root: Event
    event: Event
    rejection: Rejection


class Response(StrEnum):
    """How a mutation responds when its target state is unexpected."""

    REJECT = "reject"
    IGNORE = "ignore"
    INITIALIZE = "initialize"
    CLAMP = "clamp"


def _validate_response(
    owner: object,
    field_name: str,
    allowed: tuple[Response, ...],
) -> None:
    value = getattr(owner, field_name)

    if value not in allowed:
        choices = ", ".join(repr(item.value) for item in allowed)
        raise ValueError(
            f"{type(owner).__name__}.{field_name} must be one of: "
            f"{choices}; got {value!r}"
        )


@dataclass(frozen=True)
class Limit[T]:
    """A value boundary and the response to crossing it."""

    value: T
    response: Response

    def __post_init__(self) -> None:
        _validate_response(
            self,
            "response",
            (Response.REJECT, Response.CLAMP),
        )


@dataclass(frozen=True)
class Create(Event):
    """Create an entity."""

    entity: str
    components: ComponentDict = field(default_factory=dict)
    on_existing_entity: Response = field(
        default=Response.IGNORE,
        kw_only=True,
    )

    def __post_init__(self) -> None:
        _validate_response(
            self,
            "on_existing_entity",
            (Response.REJECT, Response.IGNORE),
        )

    def apply(self, world: World) -> Rejection | None:
        try:
            world.create(self.entity, self.components)
        except EntityAlreadyExistsError as error:
            if self.on_existing_entity == Response.REJECT:
                return Rejection(error.reason)

        return None


@dataclass(frozen=True)
class Delete(Event):
    """Delete an entity."""

    entity: str
    on_missing_entity: Response = field(
        default=Response.IGNORE,
        kw_only=True,
    )

    def __post_init__(self) -> None:
        _validate_response(
            self,
            "on_missing_entity",
            (Response.REJECT, Response.IGNORE),
        )

    def apply(self, world: World) -> Rejection | None:
        try:
            world.delete(self.entity)
        except EntityNotFoundError as error:
            if self.on_missing_entity == Response.REJECT:
                return Rejection(error.reason)

        return None


@dataclass(frozen=True)
class Set[T](Event):
    """Set or create a component on an existing entity."""

    entity: str
    component: Component[T]
    value: T
    on_missing_entity: Response = field(
        default=Response.REJECT,
        kw_only=True,
    )

    def __post_init__(self) -> None:
        _validate_response(
            self,
            "on_missing_entity",
            (Response.REJECT, Response.IGNORE),
        )

    def apply(self, world: World) -> Rejection | None:
        try:
            world.set(self.entity, self.component, self.value)
        except EntityNotFoundError as error:
            if self.on_missing_entity == Response.REJECT:
                return Rejection(error.reason)

        return None


@dataclass(frozen=True)
class Unset(Event):
    """Remove a component from an existing entity."""

    entity: str
    component: Component[Any]
    on_missing_entity: Response = field(
        default=Response.IGNORE,
        kw_only=True,
    )
    on_missing_component: Response = field(
        default=Response.IGNORE,
        kw_only=True,
    )

    def __post_init__(self) -> None:
        _validate_response(
            self,
            "on_missing_entity",
            (Response.REJECT, Response.IGNORE),
        )
        _validate_response(
            self,
            "on_missing_component",
            (Response.REJECT, Response.IGNORE),
        )

    def apply(self, world: World) -> Rejection | None:
        try:
            world.unset(self.entity, self.component)
        except EntityNotFoundError as error:
            if self.on_missing_entity == Response.REJECT:
                return Rejection(error.reason)
        except ComponentNotFoundError as error:
            if self.on_missing_component == Response.REJECT:
                return Rejection(error.reason)

        return None


@dataclass(frozen=True)
class Add[T](Event):
    """Atomically add an amount to a component value."""

    entity: str
    component: Component[T]
    amount: T
    minimum: Limit[T] | None = field(default=None, kw_only=True)
    maximum: Limit[T] | None = field(default=None, kw_only=True)
    on_missing_entity: Response = field(
        default=Response.REJECT,
        kw_only=True,
    )
    on_missing_component: Response = field(
        default=Response.INITIALIZE,
        kw_only=True,
    )

    def __post_init__(self) -> None:
        _validate_response(
            self,
            "on_missing_entity",
            (Response.REJECT, Response.IGNORE),
        )
        _validate_response(
            self,
            "on_missing_component",
            (Response.REJECT, Response.INITIALIZE),
        )

        for field_name in ("minimum", "maximum"):
            limit = getattr(self, field_name)
            if limit is not None and not isinstance(limit, Limit):
                raise TypeError(
                    f"Add.{field_name} must be a Limit or None; "
                    f"got {type(limit).__name__}"
                )

        if self.minimum is not None and self.maximum is not None:
            try:
                reversed_limits = operator.gt(
                    cast(Any, self.minimum.value),
                    cast(Any, self.maximum.value), 
                )
            except TypeError:
                raise TypeError(
                    "Add limits must be mutually comparable"
                ) from None

            if reversed_limits:
                raise ValueError("Add minimum must not exceed maximum")

    def apply(self, world: World) -> Rejection | None:
        try:
            current = world.get(self.entity, self.component)
        except EntityNotFoundError as error:
            if self.on_missing_entity == Response.REJECT:
                return Rejection(error.reason)

            return None
        except ComponentNotFoundError as error:
            if self.on_missing_component == Response.REJECT:
                return Rejection(error.reason)

            value = self.amount
        else:
            value = cast(T, operator.add(cast(Any, current), self.amount))

        value, rejection = self._apply_limits(value)
        if rejection is not None:
            return rejection

        world.set(self.entity, self.component, value)

        return None

    def _apply_limits(self, value: T) -> tuple[T, Rejection | None]:
        if (
            self.minimum is not None
            and operator.lt(cast(Any, value), cast(Any, self.minimum.value))
        ):
            if self.minimum.response == Response.REJECT:
                return (
                    value,
                    Rejection(
                        f"entity {self.entity!r} component "
                        f"{self.component!r} would be {value!r}, below "
                        f"minimum {self.minimum.value!r}"
                    ),
                )

            value = self.minimum.value

        if (
            self.maximum is not None
            and operator.gt(cast(Any, value), cast(Any, self.maximum.value))
        ):
            if self.maximum.response == Response.REJECT:
                return (
                    value,
                    Rejection(
                        f"entity {self.entity!r} component "
                        f"{self.component!r} would be {value!r}, above "
                        f"maximum {self.maximum.value!r}"
                    ),
                )

            value = self.maximum.value

        return value, None
