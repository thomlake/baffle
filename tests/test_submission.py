from collections.abc import Iterable
from dataclasses import dataclass

import pytest

from baffle.events import Event, Rejected, Rejection, Set
from baffle.resolution import (
    ExecutionLimits,
    ResolutionLimitError,
    ResolutionStatus,
)
from baffle.rules import ReactRule, RejectRule, RequireRule, Ruleset
from baffle.submission import (
    Reaction,
    ResolutionRef,
    SubmissionLimitError,
    Trace,
    submit,
)
from baffle.types import Component
from baffle.world import World


POSITION = Component[tuple[int, int]]("position")
HEALTH = Component[int]("health")
BLOCKED = Component[bool]("blocked")
MARKED = Component[bool]("marked")
MOVED = Component[bool]("moved")
_COUNTERS: dict[str, Component[bool]] = {}


def counter(name: str) -> Component[bool]:
    component = _COUNTERS.get(name)
    if component is None:
        component = Component[bool](name)
        _COUNTERS[name] = component

    return component


@dataclass(frozen=True)
class Move(Event):
    entity: str
    destination: tuple[int, int]


@dataclass(frozen=True)
class Step(Event):
    entity: str
    destination: tuple[int, int]


@dataclass(frozen=True)
class Marker(Event):
    name: str


def _submit(
    ruleset: Ruleset,
    world: World,
    event: Event,
    *,
    limits: ExecutionLimits | None = None,
) -> Trace:
    return submit(world, event, ruleset, limits=limits)


def test_submit_returns_trace_with_external_root_first() -> None:
    ruleset = Ruleset()
    world = World({})
    move = Move("player", (1, 0))

    trace = _submit(ruleset, world, move)

    assert isinstance(trace, Trace)
    assert len(trace.entries) == 1
    assert trace.entries[0].reaction is None
    assert trace.entries[0].resolution.event == move
    assert trace.root is trace.entries[0].resolution
    assert trace.root.status is ResolutionStatus.ACCEPTED


def test_submit_requires_ruleset() -> None:
    with pytest.raises(TypeError, match="ruleset"):
        submit(World({}), Move("player", (1, 0)))  # type: ignore[call-arg]


def test_reaction_event_records_rule_and_source() -> None:
    def mark_moved(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Set(event.entity, MOVED, True)

    reaction_rule = ReactRule("mark_moved", Move, mark_moved)
    ruleset = Ruleset([reaction_rule])
    world = World({"player": {}})
    move = Move("player", (1, 0))

    trace = _submit(ruleset, world, move)

    assert len(trace.entries) == 2

    reaction_entry = trace.entries[1]

    assert reaction_entry.resolution.event == Set(
        "player",
        MOVED,
        True,
    )
    assert reaction_entry.reaction == Reaction(
        rule=reaction_rule,
        source=ResolutionRef(0),
    )
    assert trace.observed_event(ResolutionRef(0)) == move


def test_accepted_events_react_child_before_parent() -> None:
    observed: list[Event] = []

    def require_move(
        world: World,
        event: Step,
    ) -> Iterable[Event]:
        yield Move(event.entity, event.destination)

    def require_position(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Set(event.entity, POSITION, event.destination)

    def observe(
        world: World,
        event: Event,
    ) -> Iterable[Event]:
        observed.append(event)
        return ()

    ruleset = Ruleset(
        [
            RequireRule("require_move", Step, require_move),
            RequireRule("require_position", Move, require_position),
            ReactRule("observe", Event, observe),
        ]
    )
    world = World({"player": {POSITION: (0, 0)}})

    step = Step("player", (1, 0))
    move = Move("player", (1, 0))
    set_position = Set("player", POSITION, (1, 0))

    _submit(ruleset, world, step)

    assert observed == [
        set_position,
        move,
        step,
    ]


def test_reactions_observe_committed_state() -> None:
    observations: list[tuple[int, int]] = []

    def require_position(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Set(event.entity, POSITION, event.destination)

    def observe(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        position = world.get(event.entity, POSITION)
        assert isinstance(position, tuple)
        observations.append(position)
        return ()

    ruleset = Ruleset(
        [
            RequireRule("require_position", Move, require_position),
            ReactRule("observe", Move, observe),
        ]
    )
    world = World({"player": {POSITION: (0, 0)}})

    _submit(
        ruleset,
        world,
        Move("player", (1, 0)),
    )

    assert observations == [(1, 0)]


def test_rejection_emits_one_rejected_event_with_root_and_cause() -> None:
    observed: list[Rejected] = []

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

    def observe(
        world: World,
        event: Rejected,
    ) -> Iterable[Event]:
        observed.append(event)
        return ()

    ruleset = Ruleset(
        [
            RequireRule("require_move", Step, require_move),
            RejectRule("reject_move", Move, reject_move),
            ReactRule("observe", Rejected, observe),
        ]
    )
    world = World({"player": {}})

    step = Step("player", (1, 0))
    move = Move("player", (1, 0))

    trace = _submit(ruleset, world, step)

    assert trace.root.status is ResolutionStatus.ABORTED
    assert observed == [
        Rejected(
            root=step,
            event=move,
            rejection=Rejection("blocked"),
        )
    ]


def test_directly_rejected_root_has_rejected_status() -> None:
    def reject_move(
        world: World,
        event: Move,
    ) -> Rejection:
        return Rejection("blocked")

    ruleset = Ruleset(
        [
            RejectRule("reject_move", Move, reject_move),
        ]
    )
    world = World({"player": {}})
    move = Move("player", (1, 0))

    trace = _submit(ruleset, world, move)

    assert trace.root.status is ResolutionStatus.REJECTED
    assert trace.root.rejection == Rejection("blocked")


def test_rejected_reaction_records_rejected_as_source() -> None:
    def reject_move(
        world: World,
        event: Move,
    ) -> Rejection:
        return Rejection("blocked")

    def mark_blocked(
        world: World,
        event: Rejected,
    ) -> Iterable[Event]:
        yield Set("player", BLOCKED, True)

    reaction_rule = ReactRule("mark_blocked", Rejected, mark_blocked)
    ruleset = Ruleset(
        [
            RejectRule("reject_move", Move, reject_move),
            reaction_rule,
        ]
    )
    world = World({"player": {}})
    move = Move("player", (1, 0))

    trace = _submit(ruleset, world, move)

    expected_source = Rejected(
        root=move,
        event=move,
        rejection=Rejection("blocked"),
    )

    assert trace.entries[1].reaction == Reaction(
        rule=reaction_rule,
        source=ResolutionRef(0),
    )
    assert trace.observed_event(ResolutionRef(0)) == expected_source
    assert world.get("player", BLOCKED) is True


def test_rejection_reactions_observe_rolled_back_state() -> None:
    observations: list[int] = []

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

    def observe(
        world: World,
        event: Rejected,
    ) -> Iterable[Event]:
        health = world.get("player", HEALTH)
        assert isinstance(health, int)
        observations.append(health)
        return ()

    ruleset = Ruleset(
        [
            RequireRule("spend_health", Move, spend_health),
            RejectRule("reject_move", Move, reject_move),
            ReactRule("observe", Rejected, observe),
        ]
    )
    world = World({"player": {HEALTH: 3}})

    _submit(
        ruleset,
        world,
        Move("player", (1, 0)),
    )

    assert observations == [3]
    assert world.get("player", HEALTH) == 3


def test_rolled_back_events_do_not_trigger_accepted_reactions() -> None:
    observed: list[Set] = []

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

    def observe_set(
        world: World,
        event: Set,
    ) -> Iterable[Event]:
        observed.append(event)
        return ()

    ruleset = Ruleset(
        [
            RequireRule("spend_health", Move, spend_health),
            RejectRule("reject_move", Move, reject_move),
            ReactRule("observe_set", Set, observe_set),
        ]
    )
    world = World({"player": {HEALTH: 3}})

    _submit(
        ruleset,
        world,
        Move("player", (1, 0)),
    )

    assert observed == []


def test_reaction_roots_are_processed_fifo() -> None:
    def emit_siblings(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Marker("a")
        yield Marker("b")

    def emit_child(
        world: World,
        event: Marker,
    ) -> Iterable[Event]:
        if event.name == "a":
            yield Marker("c")

    ruleset = Ruleset(
        [
            ReactRule("emit_siblings", Move, emit_siblings),
            ReactRule("emit_child", Marker, emit_child),
        ]
    )
    world = World({})
    move = Move("player", (1, 0))

    trace = _submit(ruleset, world, move)

    assert [
        entry.resolution.event
        for entry in trace.entries
    ] == [
        move,
        Marker("a"),
        Marker("b"),
        Marker("c"),
    ]


def test_all_reactions_to_one_resolution_observe_same_state() -> None:
    observations: list[bool] = []

    def first(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        observations.append(
            bool(world.get("player", MARKED, default=False))
        )
        yield Set("player", MARKED, True)

    def second(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        observations.append(
            bool(world.get("player", MARKED, default=False))
        )
        return ()

    ruleset = Ruleset(
        [
            ReactRule("first", Move, first),
            ReactRule("second", Move, second),
        ]
    )
    world = World({"player": {}})

    _submit(
        ruleset,
        world,
        Move("player", (1, 0)),
    )

    assert observations == [False, False]
    assert world.get("player", MARKED) is True


def test_submission_event_budget_spans_reaction_roots() -> None:
    def emit_marker(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Marker("reaction")

    ruleset = Ruleset([ReactRule("emit_marker", Move, emit_marker)])
    world = World({})
    move = Move("player", (1, 0))

    with pytest.raises(
        SubmissionLimitError,
        match="Maximum event count exceeded: 1",
    ):
        _submit(
            ruleset,
            world,
            move,
            limits=ExecutionLimits(max_events=1),
        )


def test_submit_gets_fresh_budget_for_each_submission() -> None:
    ruleset = Ruleset()
    world = World({})
    limits = ExecutionLimits(max_events=1)

    first = _submit(ruleset, world, Marker("first"), limits=limits)
    second = _submit(ruleset, world, Marker("second"), limits=limits)

    assert first.root.status is ResolutionStatus.ACCEPTED
    assert second.root.status is ResolutionStatus.ACCEPTED


def test_ruleset_rejects_unknown_rule_at_construction() -> None:
    with pytest.raises(TypeError, match="Unknown rule type"):
        Ruleset([object()])  # type: ignore[list-item]


def test_external_root_has_no_reaction() -> None:
    ruleset = Ruleset()
    world = World({})

    trace = _submit(ruleset, world, Move("player", (1, 0)))

    assert trace.entries[0].reaction is None


def test_reaction_roots_reference_source_entry() -> None:
    def emit_siblings(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Marker("a")
        yield Marker("b")

    def emit_child(
        world: World,
        event: Marker,
    ) -> Iterable[Event]:
        if event.name == "a":
            yield Marker("c")

    ruleset = Ruleset(
        [
            ReactRule("emit_siblings", Move, emit_siblings),
            ReactRule("emit_child", Marker, emit_child),
        ]
    )
    world = World({})

    trace = _submit(ruleset, world, Move("player", (1, 0)))

    # move -> [a, b], a -> [c]
    assert [
        None if entry.reaction is None else entry.reaction.source
        for entry in trace.entries
    ] == [
        None,
        ResolutionRef(0),
        ResolutionRef(0),
        ResolutionRef(1),
    ]


def test_source_reference_disambiguates_equal_events() -> None:
    def emit_marker(
        world: World,
        event: Move,
    ) -> Iterable[Event]:
        yield Marker("shared")

    def emit_move(
        world: World,
        event: Step,
    ) -> Iterable[Event]:
        yield Move(event.entity, event.destination)

    ruleset = Ruleset(
        [
            ReactRule("emit_move", Step, emit_move),
            ReactRule("emit_marker", Move, emit_marker),
        ]
    )
    world = World({})

    trace = _submit(ruleset, world, Step("player", (1, 0)))

    # The source reference identifies the exact producing transaction even
    # when events compare equal.
    assert [entry.resolution.event for entry in trace.entries] == [
        Step("player", (1, 0)),
        Move("player", (1, 0)),
        Marker("shared"),
    ]
    assert [
        None if entry.reaction is None else entry.reaction.source
        for entry in trace.entries
    ] == [None, ResolutionRef(0), ResolutionRef(1)]


def test_limit_error_carries_committed_roots_and_failing_event() -> None:
    def cascade(
        world: World,
        event: Marker,
    ) -> Iterable[Event]:
        yield Marker(event.name + "!")

    ruleset = Ruleset([ReactRule("cascade", Marker, cascade)])
    world = World({})

    with pytest.raises(SubmissionLimitError) as error:
        _submit(
            ruleset,
            world,
            Marker("a"),
            limits=ExecutionLimits(max_events=3),
        )

    assert error.value.event == Marker("a!!!")
    assert isinstance(error.value, ResolutionLimitError)

    trace = error.value.trace
    assert trace is not None
    assert [entry.resolution.event for entry in trace.entries] == [
        Marker("a"),
        Marker("a!"),
        Marker("a!!"),
    ]


def test_limit_error_trace_reflects_committed_state() -> None:
    def cascade(
        world: World,
        event: Marker,
    ) -> Iterable[Event]:
        yield Set("counter", counter(event.name), True)
        yield Marker(event.name + "!")

    ruleset = Ruleset([ReactRule("cascade", Marker, cascade)])
    world = World({"counter": {}})

    with pytest.raises(SubmissionLimitError) as error:
        _submit(
            ruleset,
            world,
            Marker("a"),
            limits=ExecutionLimits(max_events=4),
        )

    trace = error.value.trace
    assert trace is not None

    committed = {
        entry.resolution.event
        for entry in trace.entries
        if isinstance(entry.resolution.event, Set)
    }

    # Every committed change is accounted for by an entry in the trace.
    assert committed == {
        Set("counter", counter("a"), True),
        Set("counter", counter("a!"), True),
    }
    assert world.snapshot() == {
        "counter": {
            counter("a"): True,
            counter("a!"): True,
        }
    }


def test_ruleset_rejects_require_rule_on_rejected() -> None:
    def require_anything(
        world: World,
        event: Rejected,
    ) -> Iterable[Event]:
        return ()

    with pytest.raises(TypeError, match="Rejected is observation-only"):
        Ruleset([RequireRule("require_anything", Rejected, require_anything)])


def test_ruleset_rejects_reject_rule_on_rejected() -> None:
    def reject_anything(
        world: World,
        event: Rejected,
    ) -> Rejection | None:
        return None

    with pytest.raises(TypeError, match="Rejected is observation-only"):
        Ruleset([RejectRule("reject_anything", Rejected, reject_anything)])


def test_ruleset_rejects_before_rule_on_rejected_subclass() -> None:
    @dataclass(frozen=True)
    class Vetoed(Rejected):
        pass

    def require_anything(
        world: World,
        event: Vetoed,
    ) -> Iterable[Event]:
        return ()

    with pytest.raises(TypeError, match="Rejected is observation-only"):
        Ruleset([RequireRule("require_anything", Vetoed, require_anything)])


def test_ruleset_allows_react_rule_on_rejected() -> None:
    observed: list[Rejected] = []

    def reject_move(
        world: World,
        event: Move,
    ) -> Rejection:
        return Rejection("blocked")

    def observe(
        world: World,
        event: Rejected,
    ) -> Iterable[Event]:
        observed.append(event)
        return ()

    ruleset = Ruleset(
        [
            RejectRule("reject_move", Move, reject_move),
            ReactRule("observe", Rejected, observe),
        ]
    )
    move = Move("player", (1, 0))

    _submit(ruleset, World({}), move)

    assert observed == [
        Rejected(
            root=move,
            event=move,
            rejection=Rejection("blocked"),
        )
    ]


def test_ruleset_allows_catch_all_before_rule() -> None:
    """Event is not a subclass of Rejected, so catch-alls are not dead."""

    observed: list[Event] = []

    def observe(
        world: World,
        event: Event,
    ) -> Iterable[Event]:
        observed.append(event)
        return ()

    ruleset = Ruleset([RequireRule("observe", Event, observe)])
    move = Move("player", (1, 0))

    _submit(ruleset, World({}), move)

    assert observed == [move]
