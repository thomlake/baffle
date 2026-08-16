from collections.abc import Callable, Iterable
from dataclasses import dataclass

import pytest

from baffle import (
    Add,
    Component,
    ComponentNotFoundError,
    Create,
    Delete,
    EntityAlreadyExistsError,
    EntityNotFoundError,
    Event,
    ReactRule,
    RejectRule,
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
    ("state", "event", "error_type"),
    [
        (
            {"player": {}},
            Create("player", on_existing_entity=Response.REJECT),
            EntityAlreadyExistsError,
        ),
        (
            {},
            Delete("player", on_missing_entity=Response.REJECT),
            EntityNotFoundError,
        ),
        ({}, Set("player", HEALTH, 3), EntityNotFoundError),
        (
            {},
            Unset("player", HEALTH, on_missing_entity=Response.REJECT),
            EntityNotFoundError,
        ),
        (
            {"player": {}},
            Unset(
                "player",
                HEALTH,
                on_missing_component=Response.REJECT,
            ),
            ComponentNotFoundError,
        ),
        ({}, Add("player", HEALTH, 1), EntityNotFoundError),
        (
            {"player": {}},
            Add(
                "player",
                HEALTH,
                1,
                on_missing_component=Response.REJECT,
            ),
            ComponentNotFoundError,
        ),
    ],
)
def test_direct_apply_reject_response_fails_catastrophically(
    state: dict[str, dict[Component[object], object]],
    event: Event,
    error_type: type[Exception],
) -> None:
    world = World(state)
    before = world.snapshot()

    with pytest.raises(error_type):
        event.apply(world)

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
    ("state", "event", "rule_name", "reason"),
    [
        (
            {"player": {}},
            Create("player", on_existing_entity=Response.REJECT),
            "baffle.validate_create",
            "entity 'player' already exists",
        ),
        (
            {},
            Delete("player", on_missing_entity=Response.REJECT),
            "baffle.validate_delete",
            "missing entity 'player'",
        ),
        (
            {},
            Set("player", HEALTH, 3),
            "baffle.validate_set",
            "missing entity 'player'",
        ),
        (
            {},
            Unset("player", HEALTH, on_missing_entity=Response.REJECT),
            "baffle.validate_unset",
            "missing entity 'player'",
        ),
        (
            {"player": {}},
            Unset(
                "player",
                HEALTH,
                on_missing_component=Response.REJECT,
            ),
            "baffle.validate_unset",
            "entity 'player' missing component health",
        ),
        (
            {},
            Add("player", HEALTH, 1),
            "baffle.validate_add",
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
            "baffle.validate_add",
            "entity 'player' missing component health",
        ),
    ],
)
def test_core_rule_converts_reject_response_to_rejection(
    state: dict[str, dict[Component[object], object]],
    event: Event,
    rule_name: str,
    reason: str,
) -> None:
    world = World(state)
    before = world.snapshot()
    ruleset = Ruleset()

    resolution = resolve(world, event, ruleset.before_rules)

    assert resolution.rejected
    assert resolution.rejection == Rejection(reason)
    assert resolution.rejected_by is not None
    assert resolution.rejected_by.name == rule_name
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


def test_core_rules_are_visible_and_idempotent() -> None:
    core_names = (
        "baffle.validate_create",
        "baffle.validate_delete",
        "baffle.validate_set",
        "baffle.validate_unset",
        "baffle.validate_add",
    )

    ruleset = Ruleset()
    rebuilt = Ruleset(ruleset.rules)

    assert tuple(rule.name for rule in ruleset) == core_names
    assert len(ruleset) == len(core_names)
    assert rebuilt.rules == ruleset.rules


def test_core_rule_names_are_reserved() -> None:
    def allow_set(world: World, event: Set[int]) -> Rejection | None:
        return None

    rule = RejectRule("baffle.validate_set", Set, allow_set)

    with pytest.raises(ValueError, match="Reserved core rule name"):
        Ruleset([rule])


def test_application_rule_can_be_ordered_before_core_rule() -> None:
    def allow_set(world: World, event: Set[int]) -> Rejection | None:
        return None

    rule = RejectRule(
        "application.validate_set",
        Set,
        allow_set,
        before=("baffle.validate_set",),
    )

    ruleset = Ruleset([rule])
    names = tuple(item.name for item in ruleset.before_rules)

    assert names.index(rule.name) < names.index("baffle.validate_set")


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
