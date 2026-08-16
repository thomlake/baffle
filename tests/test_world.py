from typing import assert_type

import pytest

from baffle.errors import (
    ComponentNotFoundError,
    EntityAlreadyExistsError,
    EntityNotFoundError,
    WorldError,
)
from baffle.types import Component
from baffle.world import World


HEALTH = Component[int]("health")
POSITION = Component[tuple[int, int]]("position")
SOLID = Component[bool]("solid")


def test_component_requires_a_name() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        Component[int]("")


def test_components_are_name_based_keys() -> None:
    first = Component[int]("value")
    second = Component[str]("value")

    assert first == second
    assert hash(first) == hash(second)


def test_world_lookup_accepts_reconstructed_component() -> None:
    original = Component[int]("value")
    reconstructed = Component[int]("value")
    world = World({"entity": {original: 3}})

    assert world.get("entity", reconstructed) == 3


def test_world_rejects_string_component_keys() -> None:
    with pytest.raises(TypeError, match="must be Component objects"):
        World({"player": {"health": 3}})  # type: ignore[dict-item]


def test_typed_component_lookup() -> None:
    world = World({"player": {HEALTH: 3}})

    assert assert_type(world.get("player", HEALTH), int) == 3


def test_query_returns_entities_with_every_component() -> None:
    world = World(
        {
            "player": {POSITION: (1, 2), SOLID: True},
            "ghost": {POSITION: (1, 2)},
            "wall": {SOLID: True},
        }
    )

    assert list(world.query(POSITION, SOLID)) == ["player"]


def test_world_copies_input_state() -> None:
    state = {
        "player": {
            HEALTH: 3,
            POSITION: (1, 2),
        }
    }

    world = World(state)

    state["player"][HEALTH] = 1

    assert world.get("player", HEALTH) == 3


def test_snapshot_copies_world_state() -> None:
    world = World(
        {
            "player": {
                HEALTH: 3,
                POSITION: (1, 2),
            }
        }
    )

    snapshot = world.snapshot()
    snapshot["player"][HEALTH] = 1

    assert world.get("player", HEALTH) == 3


def test_get_returns_component() -> None:
    world = World({"player": {HEALTH: 3}})

    assert world.get("player", HEALTH) == 3


def test_get_raises_for_missing_component() -> None:
    world = World({"player": {}})

    with pytest.raises(ComponentNotFoundError) as raised:
        world.get("player", HEALTH)

    assert raised.value.entity == "player"
    assert raised.value.component == HEALTH
    assert str(raised.value) == "Entity 'player' missing component health"


def test_get_raises_for_missing_entity() -> None:
    world = World({})

    with pytest.raises(EntityNotFoundError) as raised:
        world.get("player", HEALTH)

    assert raised.value.entity == "player"
    assert str(raised.value) == "Entity not found: 'player'"


def test_get_returns_default_for_missing_component() -> None:
    world = World({"player": {}})

    assert world.get("player", HEALTH, default=0) == 0


def test_get_returns_default_for_missing_entity() -> None:
    world = World({})

    assert world.get("player", HEALTH, default=0) == 0


def test_create_adds_entity() -> None:
    world = World({})

    world.create(
        "player",
        {
            HEALTH: 3,
            POSITION: (1, 2),
        },
    )

    assert world.get("player", HEALTH) == 3
    assert world.get("player", POSITION) == (1, 2)


def test_create_copies_components() -> None:
    components = {HEALTH: 3}
    world = World({})

    world.create("player", components)
    components[HEALTH] = 1

    assert world.get("player", HEALTH) == 3


def test_create_rejects_existing_entity() -> None:
    world = World({"player": {}})

    with pytest.raises(EntityAlreadyExistsError) as raised:
        world.create("player", {HEALTH: 3})

    assert raised.value.entity == "player"
    assert str(raised.value) == "Entity already exists: 'player'"


def test_delete_removes_entity() -> None:
    world = World({"player": {HEALTH: 3}})

    world.delete("player")

    with pytest.raises(EntityNotFoundError):
        world.get("player", HEALTH)


def test_delete_rejects_missing_entity() -> None:
    world = World({})

    with pytest.raises(EntityNotFoundError):
        world.delete("player")


def test_set_replaces_component() -> None:
    world = World({"player": {HEALTH: 3}})

    world.set("player", HEALTH, 2)

    assert world.get("player", HEALTH) == 2


def test_set_creates_component() -> None:
    world = World({"player": {}})

    world.set("player", HEALTH, 3)

    assert world.get("player", HEALTH) == 3


def test_set_rejects_missing_entity() -> None:
    world = World({})

    with pytest.raises(EntityNotFoundError):
        world.set("player", HEALTH, 3)


def test_unset_removes_component() -> None:
    world = World({"player": {HEALTH: 3, SOLID: True}})

    world.unset("player", SOLID)

    assert not world.has("player", SOLID)
    assert world.get("player", HEALTH) == 3


def test_unset_reports_missing_entity() -> None:
    world = World({})

    with pytest.raises(EntityNotFoundError):
        world.unset("player", HEALTH)


def test_unset_reports_missing_component() -> None:
    world = World({"player": {}})

    with pytest.raises(ComponentNotFoundError):
        world.unset("player", HEALTH)


def test_world_errors_share_a_base_type() -> None:
    errors = (
        EntityNotFoundError("player"),
        EntityAlreadyExistsError("player"),
        ComponentNotFoundError("player", HEALTH),
    )

    assert all(isinstance(error, WorldError) for error in errors)


def test_contains_reports_entity_presence() -> None:
    world = World({"player": {}})

    assert "player" in world
    assert "door" not in world


def test_iteration_yields_entities() -> None:
    world = World({"player": {}, "door": {}})

    assert list(world) == ["player", "door"]
    assert len(world) == 2


def test_has_reports_component_presence() -> None:
    world = World({"player": {HEALTH: 3}})

    assert world.has("player", HEALTH)
    assert not world.has("player", POSITION)
    assert not world.has("door", HEALTH)


def test_replace_replaces_world_state() -> None:
    world = World({"player": {HEALTH: 3}})

    world_copy = world.copy()
    world_copy.set("player", HEALTH, 1)
    assert world.get("player", HEALTH) == 3

    world.replace(world_copy)
    assert world.get("player", HEALTH) == 1
