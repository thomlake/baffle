from collections.abc import Iterable
from dataclasses import dataclass

import pytest

from baffle.events import Event, Rejected, Rejection, Set
from baffle.resolution import Requirement, ResolutionStatus
from baffle.rules import ApplyRule, ReactRule, RejectRule, RequireRule, Ruleset
from baffle.submission import Reaction, ResolutionRef, Trace, submit
from baffle.tracing import format_trace, walk_trace
from baffle.types import Component
from baffle.world import World


POSITION = Component[int]("position")


@dataclass(frozen=True)
class Step(Event):
    entity: str


@dataclass(frozen=True)
class Move(Event):
    entity: str


@dataclass(frozen=True)
class Marker(Event):
    name: str


def _accepted_trace() -> Trace:
    def require_move(world: World, event: Step) -> Iterable[Event]:
        yield Move(event.entity)

    def require_position(world: World, event: Move) -> Iterable[Event]:
        yield Set(event.entity, POSITION, 1)

    def mark_move(world: World, event: Move) -> Iterable[Event]:
        yield Marker("move")

    def mark_step(world: World, event: Step) -> Iterable[Event]:
        yield Marker("step")

    ruleset = Ruleset(
        [
            RequireRule("require_move", Step, require_move),
            RequireRule("require_position", Move, require_position),
            ReactRule("mark_move", Move, mark_move),
            ReactRule("mark_step", Step, mark_step),
        ]
    )

    return submit(World({"player": {}}), Step("player"), ruleset)


def _rejected_trace() -> Trace:
    def require_move(world: World, event: Step) -> Iterable[Event]:
        yield Move(event.entity)

    def reject_move(world: World, event: Move) -> Rejection:
        return Rejection("blocked")

    def mark_rejected(world: World, event: Rejected) -> Iterable[Event]:
        yield Marker("rejected")

    ruleset = Ruleset(
        [
            RequireRule("require_move", Step, require_move),
            RejectRule("reject_move", Move, reject_move),
            ReactRule("mark_rejected", Rejected, mark_rejected),
        ]
    )

    return submit(World({}), Step("player"), ruleset)


def test_resolution_ref_rejects_negative_indexes() -> None:
    with pytest.raises(ValueError, match="non-negative indexes"):
        ResolutionRef(-1)

    with pytest.raises(ValueError, match="non-negative indexes"):
        ResolutionRef(0, (0, -1))


def test_trace_resolves_nested_reference() -> None:
    trace = _accepted_trace()
    reference = ResolutionRef(0, (0, 0))

    assert trace.resolution(reference).event == Set("player", POSITION, 1)
    assert trace.observed_event(reference) == Set("player", POSITION, 1)


def test_walk_trace_visits_requirements_and_reactions_causally() -> None:
    visits = tuple(walk_trace(_accepted_trace()))

    assert [
        (visit.depth, visit.reference, visit.resolution.event)
        for visit in visits
    ] == [
        (0, ResolutionRef(0), Step("player")),
        (1, ResolutionRef(0, (0,)), Move("player")),
        (2, ResolutionRef(0, (0, 0)), Set("player", POSITION, 1)),
        (2, ResolutionRef(1), Marker("move")),
        (1, ResolutionRef(2), Marker("step")),
    ]

    assert visits[0].cause is None
    assert isinstance(visits[1].cause, Requirement)
    assert visits[1].cause.rule.name == "require_move"
    assert isinstance(visits[3].cause, Reaction)
    assert visits[3].cause.rule.name == "mark_move"
    assert visits[3].cause.source == ResolutionRef(0, (0,))


def test_walk_trace_attaches_reaction_to_direct_rejection() -> None:
    trace = _rejected_trace()
    visits = tuple(walk_trace(trace))

    assert [visit.reference for visit in visits] == [
        ResolutionRef(0),
        ResolutionRef(0, (0,)),
        ResolutionRef(1),
    ]
    assert visits[0].resolution.status is ResolutionStatus.ABORTED
    assert visits[1].resolution.status is ResolutionStatus.REJECTED
    assert isinstance(visits[2].cause, Reaction)
    assert visits[2].cause.source == ResolutionRef(0, (0,))
    assert trace.observed_event(visits[2].cause.source) == Rejected(
        root=Step("player"),
        event=Move("player"),
        rejection=Rejection("blocked"),
    )


def test_walk_trace_of_empty_trace_is_empty() -> None:
    assert tuple(walk_trace(Trace(entries=()))) == ()


def test_format_trace_formats_comprehensive_causal_tree() -> None:
    assert format_trace(_accepted_trace()) == "\n".join(
        [
            "[0] ACCEPTED Step(entity='player')",
            "  require require_move -> [0:0] ACCEPTED Move(entity='player')",
            "    require require_position -> [0:0.0] ACCEPTED "
            "Set(entity='player', component=position, value=1)",
            "    react mark_move on Move(entity='player') -> [1] ACCEPTED "
            "Marker(name='move')",
            "  react mark_step on Step(entity='player') -> [2] ACCEPTED "
            "Marker(name='step')",
        ]
    )


def test_format_trace_includes_rejection_provenance() -> None:
    assert format_trace(_rejected_trace()) == "\n".join(
        [
            "[0] ABORTED Step(entity='player')",
            "  require require_move -> [0:0] REJECTED Move(entity='player')",
            "    reject reject_move: blocked",
            "    react mark_rejected on Rejected(root=Step(entity='player'), "
            "event=Move(entity='player'), rejection=Rejection(reason='blocked')) "
            "-> [1] ACCEPTED Marker(name='rejected')",
        ]
    )


def test_format_trace_identifies_apply_rejection() -> None:
    def reject_application(world: World, event: Move) -> Rejection:
        return Rejection("blocked during application")

    trace = submit(
        World({}),
        Move("player"),
        Ruleset(
            [ApplyRule("move", Move, reject_application)]
        ),
    )

    assert format_trace(trace) == "\n".join(
        [
            "[0] REJECTED Move(entity='player')",
            "  apply move: blocked during application",
        ]
    )


def test_format_trace_accepts_object_formatter() -> None:
    def format_object(value: object) -> str:
        if isinstance(value, Event):
            return type(value).__name__

        return f"<{value}>"

    assert format_trace(
        _rejected_trace(),
        format_object=format_object,
    ) == "\n".join(
        [
            "[0] ABORTED Step",
            "  require require_move -> [0:0] REJECTED Move",
            "    reject reject_move: <blocked>",
            "    react mark_rejected on Rejected -> [1] ACCEPTED Marker",
        ]
    )


def test_format_trace_formats_empty_trace() -> None:
    assert format_trace(Trace(entries=())) == "<empty trace>"
