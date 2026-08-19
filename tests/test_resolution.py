from collections.abc import Iterable
from dataclasses import dataclass

import pytest

from baffle.events import Event, Rejection, Set
from baffle.resolution import (
    ExecutionLimits,
    ResolutionLimitError,
    ResolutionStatus,
    resolve,
)
from baffle.rules import ApplyRule, ReactRule, RejectRule, RequireRule
from baffle.types import Component
from baffle.world import World


HEALTH = Component[int]("health")
POSITION = Component[tuple[int, int]]("position")


@dataclass(frozen=True)
class Move(Event):
    entity: str
    destination: tuple[int, int]


@dataclass(frozen=True)
class SpecialMove(Move):
    pass


@dataclass(frozen=True)
class Step(Event):
    entity: str
    destination: tuple[int, int]


@dataclass(frozen=True)
class Chain(Event):
    remaining: int


@dataclass(frozen=True)
class Adjust(Event):
    entity: str
    amount: int


@dataclass(frozen=True)
class SpecialAdjust(Adjust):
    pass


def test_event_applies_when_accepted() -> None:
    world = World({"player": {HEALTH: 3}})

    resolution = resolve(
        world,
        Set("player", HEALTH, 2),
    )

    assert resolution.status is ResolutionStatus.ACCEPTED
    assert resolution.accepted
    assert not resolution.rejected
    assert not resolution.aborted
    assert resolution.rejection is None
    assert resolution.rejected_by is None
    assert resolution.applied_by is not None
    assert resolution.applied_by.name == "baffle.set"
    assert world.get("player", HEALTH) == 2


def test_apply_rule_performs_atomic_check_and_write() -> None:
    def adjust_health(
        world: World,
        event: Adjust,
    ) -> Rejection | None:
        value = world.get(event.entity, HEALTH) + event.amount
        if value < 0:
            return Rejection("insufficient health")

        world.set(event.entity, HEALTH, value)
        return None

    rule = ApplyRule("adjust_health", Adjust, adjust_health)
    world = World({"player": {HEALTH: 3}})

    accepted = resolve(world, Adjust("player", -2), [rule])
    rejected = resolve(world, Adjust("player", -2), [rule])

    assert accepted.accepted
    assert rejected.rejected
    assert rejected.rejection == Rejection("insufficient health")
    assert rejected.rejected_by is rule
    assert rejected.applied_by is rule
    assert world.get("player", HEALTH) == 1


def test_apply_rejection_rolls_back_required_changes() -> None:
    def spend_health(world: World, event: Move) -> Iterable[Event]:
        yield Set(event.entity, HEALTH, 1)

    def reject_application(
        world: World,
        event: Move,
    ) -> Rejection:
        assert world.get(event.entity, HEALTH) == 1
        return Rejection("application rejected")

    apply_rule = ApplyRule("reject_application", Move, reject_application)
    world = World({"player": {HEALTH: 3}})

    resolution = resolve(
        world,
        Move("player", (1, 0)),
        [
            RequireRule("spend_health", Move, spend_health),
            apply_rule,
        ],
    )

    assert resolution.rejected
    assert resolution.rejected_by is apply_rule
    assert resolution.applied_by is apply_rule
    assert resolution.rejection == Rejection("application rejected")
    assert world.get("player", HEALTH) == 3


def test_most_specific_apply_rule_handles_subclass() -> None:
    applied: list[str] = []

    def apply_adjust(world: World, event: Adjust) -> None:
        applied.append("adjust")

    def apply_special(world: World, event: SpecialAdjust) -> None:
        applied.append("special")

    resolution = resolve(
        World({}),
        SpecialAdjust("player", 1),
        [
            ApplyRule("apply_adjust", Adjust, apply_adjust),
            ApplyRule("apply_special", SpecialAdjust, apply_special),
        ],
    )

    assert resolution.accepted
    assert resolution.applied_by is not None
    assert resolution.applied_by.name == "apply_special"
    assert applied == ["special"]


def test_supplied_apply_rule_replaces_builtin_for_same_event_type() -> None:
    def ignore_set(world: World, event: Set[object]) -> None:
        return None

    rule = ApplyRule("ignore_set", Set, ignore_set)
    world = World({"player": {HEALTH: 3}})

    resolution = resolve(
        world,
        Set("player", HEALTH, 1),
        [rule],
    )

    assert resolution.accepted
    assert resolution.applied_by is rule
    assert world.get("player", HEALTH) == 3


def test_apply_rule_must_return_rejection_or_none() -> None:
    def invalid_result(world: World, event: Move) -> object:
        return object()

    with pytest.raises(
        TypeError,
        match="must return Rejection or None",
    ):
        resolve(
            World({}),
            Move("player", (1, 0)),
            [
                ApplyRule(
                    "invalid_result",
                    Move,
                    invalid_result,  # type: ignore[arg-type]
                )
            ],
        )


def test_required_events_record_rule_provenance() -> None:
    def require_move(
        world: World,
        event: Step,
    ) -> Iterable[Event]:
        yield Move(event.entity, event.destination)

    def require_position(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Set(
            event.entity,
            POSITION,
            event.destination,
        )

    step_rule = RequireRule("require_move", Step, require_move)
    move_rule = RequireRule("require_position", Move, require_position)

    world = World(
        {
            "player": {
                POSITION: (0, 0),
            }
        }
    )

    step = Step("player", (1, 0))
    move = Move("player", (1, 0))
    set_position = Set("player", POSITION, (1, 0))

    resolution = resolve(
        world,
        step,
        [step_rule, move_rule],
    )

    assert resolution.status is ResolutionStatus.ACCEPTED
    assert world.get("player", POSITION) == (1, 0)

    move_requirement = resolution.requirements[0]

    assert move_requirement.rule is step_rule
    assert move_requirement.resolution.event == move

    position_requirement = (
        move_requirement.resolution.requirements[0]
    )

    assert position_requirement.rule is move_rule
    assert position_requirement.resolution.event == set_position
    assert (
        position_requirement.resolution.status
        is ResolutionStatus.ACCEPTED
    )


def test_later_rules_see_previous_required_events() -> None:
    def update_position(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Set(
            event.entity,
            POSITION,
            event.destination,
        )

    def reject_wrong_position(
        world: World,
        event: Move,
    ) -> Rejection | None:
        if world.get(event.entity, POSITION) != event.destination:
            return Rejection("position_not_updated")

        return None

    world = World(
        {
            "player": {
                POSITION: (0, 0),
            }
        }
    )

    resolution = resolve(
        world,
        Move("player", (1, 0)),
        [
            RequireRule("update_position", Move, update_position),
            RejectRule("reject_wrong_position", Move, reject_wrong_position),
        ],
    )

    assert resolution.status is ResolutionStatus.ACCEPTED
    assert world.get("player", POSITION) == (1, 0)


def test_rule_order_is_shared_across_require_and_reject() -> None:
    def reject_wrong_position(
        world: World,
        event: Move,
    ) -> Rejection | None:
        if world.get(event.entity, POSITION) != event.destination:
            return Rejection("position_not_updated")

        return None

    def update_position(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Set(
            event.entity,
            POSITION,
            event.destination,
        )

    rejection_rule = RejectRule(
        "reject_wrong_position",
        Move,
        reject_wrong_position,
    )
    initial = {"player": {POSITION: (0, 0)}}
    world = World(initial)

    resolution = resolve(
        world,
        Move("player", (1, 0)),
        [
            rejection_rule,
            RequireRule("update_position", Move, update_position),
        ],
    )

    assert resolution.status is ResolutionStatus.REJECTED
    assert resolution.rejected
    assert resolution.rejection == Rejection(
        "position_not_updated"
    )
    assert resolution.rejected_by is rejection_rule
    assert resolution.requirements == ()
    assert world.snapshot() == initial


def test_one_rule_observes_one_world_version() -> None:
    observations: list[int] = []

    def update_health(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        health = world.get(event.entity, HEALTH)
        assert isinstance(health, int)
        observations.append(health)

        yield Set(event.entity, HEALTH, 2)

        health = world.get(event.entity, HEALTH)
        assert isinstance(health, int)
        observations.append(health)

        yield Set(event.entity, HEALTH, 1)

    world = World({"player": {HEALTH: 3}})

    resolution = resolve(
        world,
        Move("player", (1, 0)),
        [RequireRule("update_health", Move, update_health)],
    )

    assert resolution.status is ResolutionStatus.ACCEPTED
    assert observations == [3, 3]
    assert world.get("player", HEALTH) == 1


def test_direct_rejection_discards_required_changes() -> None:
    def spend_health(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Set(event.entity, HEALTH, 2)

    def reject_move(
        world: World,
        event: Move,
    ) -> Rejection:
        return Rejection("blocked")

    require_rule = RequireRule("spend_health", Move, spend_health)
    reject_rule = RejectRule("reject_move", Move, reject_move)

    initial = {"player": {HEALTH: 3}}
    world = World(initial)
    move = Move("player", (1, 0))

    resolution = resolve(
        world,
        move,
        [require_rule, reject_rule],
    )

    assert resolution.status is ResolutionStatus.REJECTED
    assert resolution.rejection == Rejection("blocked")
    assert resolution.rejected_by is reject_rule
    assert world.snapshot() == initial
    assert len(resolution.requirements) == 1
    requirement = resolution.requirements[0]
    assert requirement.rule is require_rule
    assert requirement.resolution.event == Set("player", HEALTH, 2)
    assert requirement.resolution.accepted
    assert requirement.resolution.applied_by is not None
    assert requirement.resolution.applied_by.name == "baffle.set"


def test_child_rejection_aborts_parent() -> None:
    def require_move(
        world: World,
        event: Step,
    ) -> Iterable[Event]:
        yield Move(event.entity, event.destination)

    def reject_move(
        world: World,
        event: Move,
    ) -> Rejection:
        return Rejection("blocked")

    require_rule = RequireRule("require_move", Step, require_move)
    reject_rule = RejectRule("reject_move", Move, reject_move)

    initial = {"player": {}}
    world = World(initial)

    step = Step("player", (1, 0))
    move = Move("player", (1, 0))

    resolution = resolve(
        world,
        step,
        [require_rule, reject_rule],
    )

    assert resolution.status is ResolutionStatus.ABORTED
    assert resolution.aborted
    assert not resolution.rejected
    assert resolution.rejection is None
    assert resolution.rejected_by is None
    assert world.snapshot() == initial

    requirement = resolution.requirements[0]
    child = requirement.resolution

    assert requirement.rule is require_rule
    assert child.event == move
    assert child.status is ResolutionStatus.REJECTED
    assert child.rejection == Rejection("blocked")
    assert child.rejected_by is reject_rule


def test_requirements_after_rejection_are_not_attempted() -> None:
    attempted: list[Event] = []

    @dataclass(frozen=True)
    class First(Event):
        pass

    @dataclass(frozen=True)
    class Second(Event):
        pass

    def require_children(
        world: World,
        event: Step,
    ) -> Iterable[Event]:
        yield First()
        yield Second()

    def reject_first(
        world: World,
        event: First,
    ) -> Rejection:
        attempted.append(event)
        return Rejection("blocked")

    def observe_second(
        world: World,
        event: Second,
    ) -> Iterable[Event]:
        attempted.append(event)
        return ()

    world = World({})

    resolution = resolve(
        world,
        Step("player", (1, 0)),
        [
            RequireRule("require_children", Step, require_children),
            RejectRule("reject_first", First, reject_first),
            RequireRule("observe_second", Second, observe_second),
        ],
    )

    assert resolution.status is ResolutionStatus.ABORTED
    assert attempted == [First()]
    assert [
        requirement.resolution.event
        for requirement in resolution.requirements
    ] == [First()]


def test_rules_match_event_subclasses() -> None:
    called: list[Move] = []

    def observe_move(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        called.append(event)
        return ()

    world = World({"player": {}})
    event = SpecialMove("player", (1, 0))

    resolution = resolve(
        world,
        event,
        [RequireRule("observe_move", Move, observe_move)],
    )

    assert resolution.status is ResolutionStatus.ACCEPTED
    assert called == [event]


def test_apply_exception_propagates_without_committing() -> None:
    world = World({})

    with pytest.raises(KeyError):
        resolve(
            world,
            Set("missing", HEALTH, 3),
        )

    assert world.snapshot() == {}


def test_resolve_rejects_react_rules() -> None:
    def react(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        return ()

    with pytest.raises(
        TypeError,
        match="accepts only RequireRule, RejectRule, and ApplyRule",
    ):
        resolve(
            World({}),
            Move("player", (1, 0)),
            [ReactRule("react", Move, react)],  # type: ignore[list-item]
        )


def test_execution_limits_have_defaults() -> None:
    limits = ExecutionLimits()

    assert limits.max_depth == 100
    assert limits.max_events == 1_000


def test_resolve_uses_default_limits_when_none() -> None:
    world = World({"player": {HEALTH: 3}})

    resolution = resolve(
        world,
        Set("player", HEALTH, 2),
        limits=None,
    )

    assert resolution.status is ResolutionStatus.ACCEPTED


def test_max_depth_zero_allows_root_event() -> None:
    world = World({"player": {HEALTH: 3}})

    resolution = resolve(
        world,
        Set("player", HEALTH, 2),
        limits=ExecutionLimits(max_depth=0),
    )

    assert resolution.status is ResolutionStatus.ACCEPTED


def test_max_depth_zero_rejects_required_child() -> None:
    def require_position(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Set(
            event.entity,
            POSITION,
            event.destination,
        )

    initial = {"player": {POSITION: (0, 0)}}
    world = World(initial)

    with pytest.raises(
        ResolutionLimitError,
        match="Maximum requirement depth exceeded: 0",
    ):
        resolve(
            world,
            Move("player", (1, 0)),
            [RequireRule("require_position", Move, require_position)],
            limits=ExecutionLimits(max_depth=0),
        )

    assert world.snapshot() == initial


def test_max_depth_allows_event_at_configured_depth() -> None:
    def require_chain(
        world: World,
        event: Chain,
    ) -> Iterable[Event]:
        if event.remaining > 0:
            yield Chain(event.remaining - 1)

    world = World({})

    resolution = resolve(
        world,
        Chain(2),
        [RequireRule("require_chain", Chain, require_chain)],
        limits=ExecutionLimits(max_depth=2),
    )

    assert resolution.status is ResolutionStatus.ACCEPTED

    child = resolution.requirements[0].resolution
    grandchild = child.requirements[0].resolution

    assert child.event == Chain(1)
    assert grandchild.event == Chain(0)


def test_max_events_counts_required_events() -> None:
    def require_position(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Set(
            event.entity,
            POSITION,
            event.destination,
        )

    initial = {"player": {POSITION: (0, 0)}}
    world = World(initial)

    with pytest.raises(
        ResolutionLimitError,
        match="Maximum event count exceeded: 1",
    ) as error:
        resolve(
            world,
            Move("player", (1, 0)),
            [RequireRule("require_position", Move, require_position)],
            limits=ExecutionLimits(max_events=1),
        )

    assert not hasattr(error.value, "trace")
    assert world.snapshot() == initial


def test_resolve_uses_fresh_event_budget() -> None:
    world = World({"player": {HEALTH: 3}})
    limits = ExecutionLimits(max_events=1)

    first = resolve(
        world,
        Set("player", HEALTH, 2),
        limits=limits,
    )
    second = resolve(
        world,
        Set("player", HEALTH, 1),
        limits=limits,
    )

    assert first.status is ResolutionStatus.ACCEPTED
    assert second.status is ResolutionStatus.ACCEPTED


@pytest.mark.parametrize("max_depth", [-1, -10])
def test_execution_limits_reject_negative_max_depth(
    max_depth: int,
) -> None:
    with pytest.raises(
        ValueError,
        match="max_depth must be non-negative",
    ):
        ExecutionLimits(max_depth=max_depth)


@pytest.mark.parametrize("max_events", [0, -1])
def test_execution_limits_reject_non_positive_max_events(
    max_events: int,
) -> None:
    with pytest.raises(
        ValueError,
        match="max_events must be positive",
    ):
        ExecutionLimits(max_events=max_events)


def test_accepted_resolution_has_no_rejected_resolution() -> None:
    resolution = resolve(World({}), Move("player", (1, 0)))

    assert resolution.accepted
    assert resolution.applied_by is None
    assert resolution.rejected_resolution is None


def test_directly_rejected_resolution_is_its_own_rejected_resolution() -> None:
    def reject_move(world: World, event: Move) -> Rejection:
        return Rejection("blocked")

    rule = RejectRule("reject_move", Move, reject_move)
    resolution = resolve(
        World({}),
        Move("player", (1, 0)),
        [rule],
    )

    assert resolution.rejected_resolution is not None
    assert resolution.rejected_resolution is resolution
    assert resolution.rejected_resolution.rejection == Rejection("blocked")
    assert resolution.rejected_resolution.rejected_by is rule


def test_aborted_resolution_points_at_rejected_requirement() -> None:
    def require_step(world: World, event: Move) -> Iterable[Event]:
        yield Step(event.entity, event.destination)

    def reject_step(world: World, event: Step) -> Rejection:
        return Rejection("solid")

    reject_rule = RejectRule("reject_step", Step, reject_step)
    move = Move("player", (1, 0))
    step = Step("player", (1, 0))

    resolution = resolve(
        World({}),
        move,
        [RequireRule("require_step", Move, require_step), reject_rule],
    )

    rejected = resolution.rejected_resolution

    assert resolution.aborted
    assert rejected is not None
    assert rejected.event == step
    assert rejected.rejection == Rejection("solid")
    assert rejected.rejected_by is reject_rule


def test_rejected_resolution_descends_through_nested_aborts() -> None:
    def require_move(world: World, event: Step) -> Iterable[Event]:
        yield Move(event.entity, event.destination)

    def require_set(world: World, event: Move) -> Iterable[Event]:
        yield Set(event.entity, POSITION, event.destination)

    def reject_set(world: World, event: Set) -> Rejection:
        return Rejection("frozen")

    resolution = resolve(
        World({"player": {}}),
        Step("player", (1, 0)),
        [
            RequireRule("require_move", Step, require_move),
            RequireRule("require_set", Move, require_set),
            RejectRule("reject_set", Set, reject_set),
        ],
    )

    rejected = resolution.rejected_resolution

    assert rejected is not None
    assert rejected.event == Set("player", POSITION, (1, 0))
    assert rejected.rejection == Rejection("frozen")

    # Every ancestor reports the same direct rejection.
    middle = resolution.requirements[0].resolution
    assert middle.rejected_resolution is rejected
