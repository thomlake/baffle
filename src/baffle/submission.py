"""External event submission and reaction processing."""

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from baffle.events import Event, Rejected
from baffle.resolution import (
    ExecutionLimits,
    Resolution,
    ResolutionLimitError,
    Resolver,
)
from baffle.rules import ReactRule, Ruleset
from baffle.world import World


@dataclass(frozen=True)
class ResolutionRef:
    """The location of a resolution within a trace."""

    entry: int
    path: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.entry < 0 or any(index < 0 for index in self.path):
            raise ValueError(
                "Resolution references require non-negative indexes"
            )


@dataclass(frozen=True)
class Reaction:
    """The rule and observed resolution that produced a root event."""

    rule: ReactRule[Any]
    source: ResolutionRef


@dataclass(frozen=True)
class TraceEntry:
    """One root transaction and its origin."""

    resolution: Resolution
    reaction: Reaction | None = None


@dataclass(frozen=True)
class Trace:
    """The complete result of one externally submitted event."""

    entries: tuple[TraceEntry, ...]

    @property
    def root(self) -> Resolution:
        """Return the resolution of the externally submitted event."""

        return self.entries[0].resolution

    def resolution(self, reference: ResolutionRef) -> Resolution:
        """Return the resolution at a trace reference."""

        resolution = self.entries[reference.entry].resolution

        for index in reference.path:
            resolution = resolution.requirements[index].resolution

        return resolution

    def observed_event(self, reference: ResolutionRef) -> Event:
        """Return the event a reaction observed at a trace reference."""

        root = self.entries[reference.entry].resolution
        source = self.resolution(reference)

        if root.accepted:
            return source.event

        if not source.rejected or source.rejection is None:
            raise ValueError(
                "A failed transaction reaction must reference its directly "
                "rejected resolution"
            )

        return Rejected(
            root=root.event,
            event=source.event,
            rejection=source.rejection,
        )


class SubmissionLimitError(ResolutionLimitError):
    """A submission limit error with its previously committed roots."""

    def __init__(
        self,
        cause: ResolutionLimitError,
        trace: Trace,
    ) -> None:
        super().__init__(str(cause), event=cause.event)
        self.trace = trace


def submit(
    world: World,
    event: Event,
    ruleset: Ruleset,
    *,
    limits: ExecutionLimits | None = None,
) -> Trace:
    """Submit an event and process reactions until quiescence."""

    resolver = Resolver(
        (*ruleset.before_rules, *ruleset.apply_rules),
        limits=limits,
    )
    pending: deque[tuple[Event, Reaction | None]] = deque([(event, None)])
    entries: list[TraceEntry] = []

    while pending:
        root, reaction = pending.popleft()

        # The index this root will occupy, so its reactions can point back.
        index = len(entries)

        try:
            resolution = resolver.resolve(world, root)
        except ResolutionLimitError as error:
            # Roots resolved before the limit stay committed. Report them so
            # the caller can see how the world reached its current state.
            raise SubmissionLimitError(
                error,
                Trace(entries=tuple(entries)),
            ) from error

        entries.append(
            TraceEntry(
                resolution=resolution,
                reaction=reaction,
            )
        )
        pending.extend(
            (emitted, origin)
            for emitted, origin in _collect_reactions(
                world,
                resolution,
                ruleset.react_rules,
                entry=index,
            )
        )

    return Trace(entries=tuple(entries))


def _collect_reactions(
    world: World,
    resolution: Resolution,
    rules: tuple[ReactRule[Any], ...],
    *,
    entry: int,
) -> tuple[tuple[Event, Reaction], ...]:
    if resolution.accepted:
        observed: Iterable[tuple[ResolutionRef, Event]] = _accepted_events(
            resolution,
            ResolutionRef(entry),
        )
    else:
        observed = (_rejected_event(resolution, entry=entry),)

    emitted: list[tuple[Event, Reaction]] = []

    for source_ref, source_event in observed:
        for rule in rules:
            if not isinstance(source_event, rule.event_type):
                continue

            events = tuple(rule.run(world, source_event))

            for event in events:
                emitted.append(
                    (
                        event,
                        Reaction(
                            rule=rule,
                            source=source_ref,
                        ),
                    )
                )

    return tuple(emitted)


def _accepted_events(
    resolution: Resolution,
    reference: ResolutionRef,
) -> Iterable[tuple[ResolutionRef, Event]]:
    """Yield accepted events in execution order."""

    for index, requirement in enumerate(resolution.requirements):
        yield from _accepted_events(
            requirement.resolution,
            ResolutionRef(
                reference.entry,
                reference.path + (index,),
            ),
        )

    yield reference, resolution.event


def _rejected_event(
    resolution: Resolution,
    *,
    entry: int,
) -> tuple[ResolutionRef, Rejected]:
    """Describe the direct rejection within a root resolution."""

    reference, rejected = _find_rejected_resolution(
        resolution,
        ResolutionRef(entry),
    )

    # A REJECTED resolution always carries its rejection, so this only fires
    # if an unsuccessful resolution was built without one.
    if rejected.rejection is None:
        raise ValueError("Unsuccessful resolution contains no direct rejection")

    return (
        reference,
        Rejected(
            root=resolution.event,
            event=rejected.event,
            rejection=rejected.rejection,
        ),
    )


def _find_rejected_resolution(
    resolution: Resolution,
    reference: ResolutionRef,
) -> tuple[ResolutionRef, Resolution]:
    if resolution.rejected:
        return reference, resolution

    for index, requirement in enumerate(resolution.requirements):
        if not requirement.resolution.accepted:
            return _find_rejected_resolution(
                requirement.resolution,
                ResolutionRef(
                    reference.entry,
                    reference.path + (index,),
                ),
            )

    raise ValueError("Unsuccessful resolution contains no direct rejection")
