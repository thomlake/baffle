from typing import assert_type

import pytest

from baffle.types import Component
from baffle.world import World


HEALTH = Component[int]("health")
POSITION = Component[tuple[int, int]]("position")
SOLID = Component[bool]("solid")


def test_world_defaults_to_empty() -> None:
    world = World()

    assert list(world.entities()) == []


def test_component_requires_a_name() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        Component[int]("")


def test_component_name_is_explicit() -> None:
    component = Component[int]("health")

    assert component.name == "health"
    assert repr(component) == "Component(name='health')"
    assert str(component) == "Component(name='health')"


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


def test_entities_returns_entities_with_every_component() -> None:
    world = World(
        {
            "player": {POSITION: (1, 2), SOLID: True},
            "ghost": {POSITION: (1, 2)},
            "wall": {SOLID: True},
        }
    )

    assert list(world.entities(POSITION, SOLID)) == ["player"]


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

    with pytest.raises(KeyError):
        world.get("player", HEALTH)


def test_get_raises_for_missing_entity() -> None:
    world = World({})

    with pytest.raises(KeyError):
        world.get("player", HEALTH)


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

    with pytest.raises(ValueError, match="Entity already exists: player"):
        world.create("player", {HEALTH: 3})


def test_create_rejects_string_component_keys() -> None:
    world = World()

    with pytest.raises(TypeError, match="must be Component objects"):
        world.create("player", {"health": 3})  # type: ignore[dict-item]


def test_delete_removes_entity() -> None:
    world = World({"player": {HEALTH: 3}})

    world.delete("player")

    with pytest.raises(KeyError):
        world.get("player", HEALTH)


def test_delete_rejects_missing_entity() -> None:
    world = World({})

    with pytest.raises(KeyError):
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

    with pytest.raises(KeyError):
        world.set("player", HEALTH, 3)


def test_set_rejects_string_component_keys() -> None:
    world = World({"player": {}})

    with pytest.raises(TypeError, match="must be Component objects"):
        world.set("player", "health", 3)  # type: ignore[arg-type]


def test_unset_removes_component() -> None:
    world = World({"player": {HEALTH: 3, SOLID: True}})

    world.unset("player", SOLID)

    assert not world.has_component("player", SOLID)
    assert world.get("player", HEALTH) == 3


def test_has_entity_reports_entity_presence() -> None:
    world = World({"player": {}})

    assert world.has_entity("player")
    assert not world.has_entity("door")


def test_entities_without_components_yields_every_entity() -> None:
    world = World({"player": {}, "door": {}})

    assert list(world.entities()) == ["player", "door"]


def test_has_component_reports_component_presence() -> None:
    world = World({"player": {HEALTH: 3}})

    assert world.has_component("player", HEALTH)
    assert not world.has_component("player", POSITION)
    assert not world.has_component("door", HEALTH)


def test_replace_replaces_world_state() -> None:
    world = World({"player": {HEALTH: 3}})

    world_copy = world.copy()
    world_copy.set("player", HEALTH, 1)
    assert world.get("player", HEALTH) == 3

    world.replace(world_copy)
    assert world.get("player", HEALTH) == 1
