"""A rules engine for composable event-driven simulations."""

from baffle.events import (
    Create,
    Delete,
    Event,
    Rejected,
    Rejection,
    Set,
    Unset,
)
from baffle.resolution import (
    ExecutionLimits,
    Requirement,
    Resolution,
    ResolutionLimitError,
    ResolutionStatus,
    resolve,
)
from baffle.rules import (
    ApplyRule,
    ReactRule,
    RejectRule,
    RequireRule,
    Rule,
    Ruleset,
    apply,
    react,
    reject,
    require,
)
from baffle.submission import (
    Reaction,
    ResolutionRef,
    SubmissionLimitError,
    Trace,
    TraceEntry,
    submit,
)
from baffle.tracing import TraceCause, TraceVisit, format_trace, walk_trace
from baffle.types import Component
from baffle.world import World


__all__ = [
    "ApplyRule",
    "Component",
    "Create",
    "Delete",
    "Event",
    "ExecutionLimits",
    "ReactRule",
    "Reaction",
    "RejectRule",
    "Rejected",
    "Rejection",
    "Requirement",
    "RequireRule",
    "Resolution",
    "ResolutionLimitError",
    "ResolutionRef",
    "ResolutionStatus",
    "Rule",
    "Ruleset",
    "Set",
    "SubmissionLimitError",
    "Trace",
    "TraceCause",
    "TraceEntry",
    "TraceVisit",
    "Unset",
    "World",
    "apply",
    "format_trace",
    "react",
    "reject",
    "require",
    "resolve",
    "submit",
    "walk_trace",
]
