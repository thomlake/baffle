"""A rules engine for composable event-driven simulations."""

from baffle.events import Create, Delete, Event, Rejected, Rejection, Set
from baffle.resolution import (
    ExecutionLimits,
    Requirement,
    Resolution,
    ResolutionLimitError,
    ResolutionStatus,
    resolve,
)
from baffle.rules import (
    ReactRule,
    RejectRule,
    RequireRule,
    Rule,
    Ruleset,
    react,
    reject,
    require,
)
from baffle.submission import (
    Reaction,
    SubmissionLimitError,
    Trace,
    TraceEntry,
    submit,
)
from baffle.world import World

__all__ = [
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
    "ResolutionStatus",
    "Rule",
    "Ruleset",
    "Set",
    "SubmissionLimitError",
    "Trace",
    "TraceEntry",
    "World",
    "react",
    "reject",
    "require",
    "resolve",
    "submit",
]
