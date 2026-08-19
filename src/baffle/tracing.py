"""Causal trace traversal and formatting."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass

from baffle.resolution import Requirement, Resolution
from baffle.rules import ApplyRule
from baffle.submission import Reaction, ResolutionRef, Trace


type TraceCause = Requirement | Reaction | None


@dataclass(frozen=True)
class TraceVisit:
    """One resolution encountered during a causal trace walk."""

    depth: int
    reference: ResolutionRef
    resolution: Resolution
    cause: TraceCause


def walk_trace(trace: Trace) -> Iterator[TraceVisit]:
    """Walk a trace in causal preorder."""

    if not trace.entries:
        return

    reactions: dict[ResolutionRef, list[int]] = {}

    for entry_index, entry in enumerate(trace.entries):
        if entry.reaction is None:
            continue

        reactions.setdefault(entry.reaction.source, []).append(entry_index)

    yield from _walk_resolution(
        trace,
        ResolutionRef(0),
        cause=None,
        depth=0,
        reactions=reactions,
    )


def _walk_resolution(
    trace: Trace,
    reference: ResolutionRef,
    *,
    cause: TraceCause,
    depth: int,
    reactions: dict[ResolutionRef, list[int]],
) -> Iterator[TraceVisit]:
    resolution = trace.resolution(reference)

    yield TraceVisit(
        depth=depth,
        reference=reference,
        resolution=resolution,
        cause=cause,
    )

    for index, requirement in enumerate(resolution.requirements):
        yield from _walk_resolution(
            trace,
            ResolutionRef(
                reference.entry,
                reference.path + (index,),
            ),
            cause=requirement,
            depth=depth + 1,
            reactions=reactions,
        )

    for entry_index in reactions.get(reference, ()):
        reaction = trace.entries[entry_index].reaction

        # The lookup table only contains entries with reactions.
        if reaction is None:
            raise ValueError("Reaction index points to a submitted trace entry")

        yield from _walk_resolution(
            trace,
            ResolutionRef(entry_index),
            cause=reaction,
            depth=depth + 1,
            reactions=reactions,
        )


def format_trace(
    trace: Trace,
    *,
    format_object: Callable[[object], str] = str,
) -> str:
    """Format a comprehensive causal view of a trace."""

    lines: list[str] = []

    for visit in walk_trace(trace):
        indentation = "  " * visit.depth
        reference = _format_reference(visit.reference)
        status = visit.resolution.status.value.upper()
        event = format_object(visit.resolution.event)

        if visit.cause is None:
            description = f"{reference} {status} {event}"
        elif isinstance(visit.cause, Requirement):
            description = (
                f"require {visit.cause.rule.name} -> "
                f"{reference} {status} {event}"
            )
        elif isinstance(visit.cause, Reaction):
            source = format_object(trace.observed_event(visit.cause.source))
            description = (
                f"react {visit.cause.rule.name} on {source} -> "
                f"{reference} {status} {event}"
            )
        else:
            raise TypeError(f"Unknown trace cause: {type(visit.cause).__name__}")

        lines.append(indentation + description)

        if visit.resolution.rejected:
            rejection = visit.resolution.rejection
            rejected_by = visit.resolution.rejected_by

            if rejection is None or rejected_by is None:
                raise ValueError("Rejected resolution is missing its provenance")

            lines.append(
                indentation
                + "  "
                + (
                    "apply"
                    if isinstance(rejected_by, ApplyRule)
                    else "reject"
                )
                + f" {rejected_by.name}: "
                + format_object(rejection.reason)
            )

    if not lines:
        return "<empty trace>"

    return "\n".join(lines)


def _format_reference(reference: ResolutionRef) -> str:
    if not reference.path:
        return f"[{reference.entry}]"

    path = ".".join(str(index) for index in reference.path)
    return f"[{reference.entry}:{path}]"
