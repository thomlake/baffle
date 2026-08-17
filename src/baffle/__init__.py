"""A rules engine for composable event-driven simulations."""

from baffle.events import (
    Add,
    Create,
    Delete,
    Event,
    Limit,
    Rejected,
    Rejection,
    Response,
    Set,
    Unset,
)
from baffle.errors import (
    ComponentNotFoundError,
    EntityAlreadyExistsError,
    EntityNotFoundError,
    WorldError,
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
    "Add",
    "Component",
    "ComponentNotFoundError",
    "Create",
    "Delete",
    "EntityAlreadyExistsError",
    "EntityNotFoundError",
    "Event",
    "ExecutionLimits",
    "Limit",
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
    "Response",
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
    "WorldError",
    "format_trace",
    "react",
    "reject",
    "require",
    "resolve",
    "submit",
    "walk_trace",
]
