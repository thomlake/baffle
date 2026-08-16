from collections.abc import Callable, Iterable
from dataclasses import dataclass

import pytest

from baffle import (
    Add,
    Component,
    Create,
    Delete,
    Event,
    ReactRule,
    Rejected,
    Rejection,
    RequireRule,
    Response,
    Ruleset,
    Set,
    Unset,
    World,
    resolve,
    submit,
)


HEALTH = Component[int]("health")
LABELS = Component[tuple[str, ...]]("labels")
RECORDED = Component[bool]("recorded")
TOKENS = Component[frozenset[int]]("tokens")


@dataclass(frozen=True)
class Attempt(Event):
    event: Event


def require_attempt(world: World, event: Attempt) -> Iterable[Event]:
    yield event.event


@pytest.mark.parametrize(
    ("state", "event", "reason"),
    [
        (
            {"player": {}},
            Create("player", on_existing_entity=Response.REJECT),
            "entity 'player' already exists",
        ),
        (
            {},
            Delete("player", on_missing_entity=Response.REJECT),
            "missing entity 'player'",
        ),
        ({}, Set("player", HEALTH, 3), "missing entity 'player'"),
        (
            {},
            Unset("player", HEALTH, on_missing_entity=Response.REJECT),
            "missing entity 'player'",
        ),
        (
            {"player": {}},
            Unset(
                "player",
                HEALTH,
                on_missing_component=Response.REJECT,
            ),
            "entity 'player' missing component health",
        ),
        ({}, Add("player", HEALTH, 1), "missing entity 'player'"),
        (
            {"player": {}},
            Add(
                "player",
                HEALTH,
                1,
                on_missing_component=Response.REJECT,
            ),
            "entity 'player' missing component health",
        ),
    ],
)
def test_direct_apply_returns_configured_rejection(
    state: dict[str, dict[Component[object], object]],
    event: Event,
    reason: str,
) -> None:
    world = World(state)
    before = world.snapshot()

    rejection = event.apply(world)

    assert rejection == Rejection(reason)
    assert world.snapshot() == before


@pytest.mark.parametrize(
    ("state", "event"),
    [
        ({"player": {HEALTH: 3}}, Create("player", {HEALTH: 9})),
        ({}, Delete("player")),
        ({}, Set("player", HEALTH, 9, on_missing_entity=Response.IGNORE)),
        ({}, Unset("player", HEALTH)),
        ({"player": {}}, Unset("player", HEALTH)),
        ({}, Add("player", HEALTH, 1, on_missing_entity=Response.IGNORE)),
    ],
)
def test_ignore_response_is_noop(
    state: dict[str, dict[Component[object], object]],
    event: Event,
) -> None:
    world = World(state)
    before = world.snapshot()

    event.apply(world)

    assert world.snapshot() == before


@pytest.mark.parametrize(
    ("state", "event", "reason"),
    [
        (
            {"player": {}},
            Create("player", on_existing_entity=Response.REJECT),
            "entity 'player' already exists",
        ),
        (
            {},
            Delete("player", on_missing_entity=Response.REJECT),
            "missing entity 'player'",
        ),
        (
            {},
            Set("player", HEALTH, 3),
            "missing entity 'player'",
        ),
        (
            {},
            Unset("player", HEALTH, on_missing_entity=Response.REJECT),
            "missing entity 'player'",
        ),
        (
            {"player": {}},
            Unset(
                "player",
                HEALTH,
                on_missing_component=Response.REJECT,
            ),
            "entity 'player' missing component health",
        ),
        (
            {},
            Add("player", HEALTH, 1),
            "missing entity 'player'",
        ),
        (
            {"player": {}},
            Add(
                "player",
                HEALTH,
                1,
                on_missing_component=Response.REJECT,
            ),
            "entity 'player' missing component health",
        ),
    ],
)
def test_resolver_records_intrinsic_mutation_rejection(
    state: dict[str, dict[Component[object], object]],
    event: Event,
    reason: str,
) -> None:
    world = World(state)
    before = world.snapshot()
    ruleset = Ruleset()

    resolution = resolve(world, event, ruleset.before_rules)

    assert resolution.rejected
    assert resolution.rejection == Rejection(reason)
    assert resolution.rejected_by is None
    assert world.snapshot() == before


def test_rejected_primitive_aborts_requiring_parent() -> None:
    event = Set("missing", HEALTH, 3)
    rule = RequireRule("require_attempt", Attempt, require_attempt)
    ruleset = Ruleset([rule])
    world = World({})

    resolution = resolve(world, Attempt(event), ruleset.before_rules)

    assert resolution.aborted
    assert resolution.rejected_resolution is not None
    assert resolution.rejected_resolution.event == event
    assert world.snapshot() == {}


def test_aborted_parent_emits_rejected_child_observation() -> None:
    observed: list[Rejected] = []

    def observe_rejected(world: World, event: Rejected) -> Iterable[Event]:
        observed.append(event)
        return ()

    child = Set("missing", HEALTH, 3)
    parent = Attempt(child)
    ruleset = Ruleset(
        [
            RequireRule("require_attempt", Attempt, require_attempt),
            ReactRule("observe_rejected", Rejected, observe_rejected),
        ]
    )

    trace = submit(World({}), parent, ruleset)

    assert trace.root.aborted
    assert observed == [
        Rejected(
            root=parent,
            event=child,
            rejection=Rejection("missing entity 'missing'"),
        )
    ]


def test_set_creates_missing_component() -> None:
    world = World({"player": {}})

    Set("player", HEALTH, 3).apply(world)

    assert world.get("player", HEALTH) == 3


def test_add_initializes_missing_component_to_amount() -> None:
    world = World({"player": {}})

    Add("player", HEALTH, 3).apply(world)
    Add("player", LABELS, ("new",)).apply(world)

    assert world.get("player", HEALTH) == 3
    assert world.get("player", LABELS) == ("new",)


def test_add_uses_generic_plus_operation() -> None:
    world = World({"player": {HEALTH: 3, LABELS: ("old",)}})

    Add("player", HEALTH, 2).apply(world)
    Add("player", LABELS, ("new",)).apply(world)

    assert world.get("player", HEALTH) == 5
    assert world.get("player", LABELS) == ("old", "new")


def test_add_propagates_unsupported_addition() -> None:
    tokens = frozenset({1})
    world = World({"player": {TOKENS: tokens}})

    with pytest.raises(TypeError):
        Add("player", TOKENS, frozenset({2})).apply(world)

    assert world.get("player", TOKENS) is tokens


def test_ignored_event_is_accepted_and_triggers_reactions() -> None:
    event = Delete("missing")

    def record_delete(world: World, event: Delete) -> Iterable[Event]:
        yield Set("audit", RECORDED, True)

    ruleset = Ruleset([ReactRule("record_delete", Delete, record_delete)])
    world = World({"audit": {RECORDED: False}})

    trace = submit(world, event, ruleset)

    assert trace.root.accepted
    assert world.get("audit", RECORDED)


@pytest.mark.parametrize(
    ("state", "event", "expected"),
    [
        (
            {"player": {HEALTH: 3}},
            Create("player", {HEALTH: 9}, on_existing_entity="ignore"),
            {"player": {HEALTH: 3}},
        ),
        ({}, Delete("player", on_missing_entity="ignore"), {}),
        ({}, Set("player", HEALTH, 1, on_missing_entity="ignore"), {}),
        (
            {"player": {}},
            Unset("player", HEALTH, on_missing_component="ignore"),
            {"player": {}},
        ),
        (
            {"player": {}},
            Add(
                "player",
                HEALTH,
                1,
                on_missing_component="initialize",
            ),
            {"player": {HEALTH: 1}},
        ),
    ],
)
def test_valid_string_responses_follow_strenum_equality(
    state: dict[str, dict[Component[object], object]],
    event: Event,
    expected: dict[str, dict[Component[object], object]],
) -> None:
    world = World(state)

    event.apply(world)

    assert world.snapshot() == expected


def test_string_reject_response_is_used_by_core_rule() -> None:
    ruleset = Ruleset()

    resolution = resolve(
        World({}),
        Set("player", HEALTH, 1, on_missing_entity="reject"),
        ruleset.before_rules,
    )

    assert resolution.rejected


@pytest.mark.parametrize(
    "build",
    [
        lambda: Create("player", on_existing_entity="invalid"),
        lambda: Create(
            "player",
            on_existing_entity=Response.INITIALIZE,
        ),
        lambda: Set(
            "player",
            HEALTH,
            1,
            on_missing_entity=Response.INITIALIZE,
        ),
        lambda: Unset(
            "player",
            HEALTH,
            on_missing_component=Response.INITIALIZE,
        ),
        lambda: Add(
            "player",
            HEALTH,
            1,
            on_missing_component=Response.IGNORE,
        ),
    ],
)
def test_response_fields_reject_invalid_values(
    build: Callable[[], Event],
) -> None:
    with pytest.raises(ValueError):
        build()


def test_invalid_response_identifies_event_and_field() -> None:
    with pytest.raises(
        ValueError,
        match=r"Add\.on_missing_component .* got <Response\.IGNORE",
    ):
        Add(
            "player",
            HEALTH,
            1,
            on_missing_component=Response.IGNORE,
        )


def test_response_fields_appear_in_event_representation() -> None:
    ignored = Delete("player")
    rejected = Delete("player", on_missing_entity=Response.REJECT)

    assert "on_missing_entity=<Response.IGNORE" in repr(ignored)
    assert "on_missing_entity=<Response.REJECT" in repr(rejected)
    assert repr(ignored) != repr(rejected)


def test_requirement_can_establish_mutation_precondition() -> None:
    def create_missing_entity(
        world: World,
        event: Set[int],
    ) -> Iterable[Event]:
        if event.entity not in world:
            yield Create(event.entity)

    rule = RequireRule("create_missing_entity", Set, create_missing_entity)
    world = World({})

    resolution = resolve(
        world,
        Set("player", HEALTH, 3),
        [rule],
    )

    assert resolution.accepted
    assert world.get("player", HEALTH) == 3


def test_rejected_primitive_emits_synthetic_rejected_event() -> None:
    observed: list[Rejected] = []

    def observe_rejected(world: World, event: Rejected) -> Iterable[Event]:
        observed.append(event)
        return ()

    event = Delete("missing", on_missing_entity=Response.REJECT)
    ruleset = Ruleset(
        [ReactRule("observe_rejected", Rejected, observe_rejected)]
    )

    submit(World({}), event, ruleset)

    assert len(observed) == 1
    assert observed[0].root == event
    assert observed[0].event == event
    assert observed[0].rejection == Rejection("missing entity 'missing'")
