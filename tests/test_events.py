from dataclasses import FrozenInstanceError, dataclass

import pytest

from baffle.events import (
    Create,
    Delete,
    Event,
    Rejected,
    Rejection,
    Set,
    Unset,
)
from baffle.resolution import resolve
from baffle.types import Component
from baffle.world import World


@dataclass(frozen=True)
class Move(Event):
    entity: str
    destination: tuple[int, int]


HEALTH = Component[int]("health")
POSITION = Component[tuple[int, int]]("position")
SOLID = Component[bool]("solid")


def test_events_are_values() -> None:
    move = Move("player", (2, 1))

    assert move == Move("player", (2, 1))
    assert hash(move) == hash(Move("player", (2, 1)))


def test_events_are_immutable() -> None:
    move = Move("player", (2, 1))

    with pytest.raises(FrozenInstanceError):
        move.entity = "crate"  # type: ignore[misc]


def test_rejection_retains_reason() -> None:
    rejection = Rejection("blocked")

    assert rejection.reason == "blocked"


def test_rejected_retains_root_event_and_rejection() -> None:
    root = Move("player", (2, 1))
    event = Set("player", POSITION, (2, 1))
    rejection = Rejection("blocked")

    rejected = Rejected(
        root=root,
        event=event,
        rejection=rejection,
    )

    assert rejected.root is root
    assert rejected.event is event
    assert rejected.rejection is rejection


def test_rejected_does_not_change_world() -> None:
    world = World({"player": {HEALTH: 3}})

    resolve(
        world,
        Rejected(
            root=Move("player", (2, 1)),
            event=Set("player", POSITION, (2, 1)),
            rejection=Rejection("blocked"),
        ),
    )

    assert world.snapshot() == {
        "player": {
            HEALTH: 3,
        }
    }


def test_create_applies_to_world() -> None:
    world = World({})

    resolve(
        world,
        Create(
            entity="player",
            components={
                HEALTH: 3,
                POSITION: (1, 2),
            },
        ),
    )

    assert world.snapshot() == {
        "player": {
            HEALTH: 3,
            POSITION: (1, 2),
        }
    }


def test_delete_applies_to_world() -> None:
    world = World({"player": {HEALTH: 3}})

    resolve(world, Delete("player"))

    assert world.snapshot() == {}


def test_set_applies_to_world() -> None:
    world = World({"player": {HEALTH: 3}})

    resolve(world, Set("player", HEALTH, 2))

    assert world.get("player", HEALTH) == 2


def test_unset_applies_to_world() -> None:
    world = World({"player": {SOLID: True}})

    resolve(world, Unset("player", SOLID))

    assert not world.has_component("player", SOLID)
