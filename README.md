# Baffle

> A transactional rules engine for composable event-driven simulations

Baffle resolves events against mutable world state using small, ordered rules.
It is intended for grid worlds, games, agent evaluations, and other simulations
where an action may require other actions, be rejected by current state, or
cause effects after it finishes.

Baffle is a resolver, not a simulation framework. It does not prescribe turns,
rendering, rewards, observations, grids, or agent APIs.

> [!WARNING]
> Baffle is experimental. The grid-world demo is being used to discover the
> API, so breaking changes should be expected and backward compatibility is not
> currently a goal.

## Getting started

Baffle requires Python 3.12 or newer. From a source checkout:

```shell
uv sync
uv run pytest
uv run python demo/gridworld.py
```

The project has no runtime dependencies.

## Mental model

Events describe attempted transitions. Rules decide what those transitions
mean, and `submit` resolves the resulting work until there is nothing left to
do.

| Rule | Use it when | Transaction behavior |
| --- | --- | --- |
| `require` | another event must be accepted first | rejection aborts and rolls back the root event |
| `reject` | an attempted transition is invalid | rejection rolls back the root event |
| `react` | something should happen after the result is final | emitted events run as new root transactions |

A useful test is: **should rejection of the new event undo the event that caused
it?** If yes, use `require`. If no, use `react`.

Rejection is an expected, modeled outcome returned by a reject rule or an
event's intrinsic mutation. Failure is catastrophic: if a rule or `Event.apply`
raises while a root is being resolved, that root's working state is discarded
and the exception propagates. Failure does not produce a `REJECTED` or
`ABORTED` resolution or a synthetic `Rejected` event. A react rule runs after
its source commits, so an exception from its callback cannot roll back that
source.

## Quickstart

This example models movement as two events. `Move` is the player's intent;
`EnterTile` is the shared transition that collision and position rules
understand.

```python
from collections.abc import Iterable
from dataclasses import dataclass

from baffle import (
    Component,
    Event,
    Rejection,
    Ruleset,
    Set,
    World,
    format_trace,
    reject,
    require,
    submit,
)


POSITION = Component[tuple[int, int]]("position")
SOLID = Component[bool]("solid")


@dataclass(frozen=True)
class Move(Event):
    entity: str
    destination: tuple[int, int]


@dataclass(frozen=True)
class EnterTile(Event):
    entity: str
    destination: tuple[int, int]


@require
def enter_tile(world: World, event: Move) -> Iterable[Event]:
    yield EnterTile(event.entity, event.destination)


@reject
def reject_solids(world: World, event: EnterTile) -> Rejection | None:
    for entity in world.query(POSITION, SOLID):
        if world.get(entity, POSITION) == event.destination:
            return Rejection("solid")

    return None


@require(after=("reject_solids",))
def update_position(world: World, event: EnterTile) -> Iterable[Event]:
    yield Set(event.entity, POSITION, event.destination)


ruleset = Ruleset([enter_tile, reject_solids, update_position])
world = World(
    {
        "player": {POSITION: (0, 0)},
        "wall": {POSITION: (1, 0), SOLID: True},
    }
)

accepted = submit(world, Move("player", (0, 1)), ruleset)
assert world.get("player", POSITION) == (0, 1)

rejected = submit(world, Move("player", (1, 0)), ruleset)
assert world.get("player", POSITION) == (0, 1)

print(format_trace(rejected))
```

This submission produces the following causal trace:

```text
[0] ABORTED Move(entity='player', destination=(1, 0))
  require enter_tile -> [0:0] REJECTED EnterTile(entity='player', destination=(1, 0))
    reject reject_solids: solid
```

`Move` requires `EnterTile`, but collision rejects the tile entry. The child is
`REJECTED`, its parent is `ABORTED`, and the player's earlier position remains
unchanged.

The explicit `after=("reject_solids",)` makes the important dependency local:
position may only be updated after collision permits entry. Registration order
would produce the same result here, but the constraint protects that meaning if
the ruleset is reorganized.

## World state

A `World` maps entity identifiers to typed component tokens and values:

```python
from baffle import Component, World


HEALTH = Component[int]("health")
POSITION = Component[tuple[int, int]]("position")

world = World(
    {
        "player": {
            HEALTH: 10,
            POSITION: (2, 3),
        }
    }
)

health: int = world.get("player", HEALTH)
position: tuple[int, int] = world.get("player", POSITION)

for entity in world.query(HEALTH, POSITION):
    print(entity)
```

Components are name-based keys. Separately constructed components with the same
name refer to the same world entry, even if their type arguments differ. The
type argument guides editors and static analysis; it is not runtime data.
Define shared components as module-level constants so the codebase uses one
consistent annotation for each name. Raw strings are not component keys.

`World` provides a deliberately small interface:

- `get(entity, component, default=...)`
- `has(entity, component)`
- `query(*components)`
- `create`, `delete`, `set`, and `unset`
- `copy`, `replace`, and `snapshot`

Missing data fails immediately unless a default is supplied. Iterating a world
yields entity identifiers, and `entity in world` tests entity existence.

### Values should be immutable

Transactions copy entity dictionaries, not arbitrary objects stored inside
them. Prefer immutable values such as frozen dataclasses, tuples, strings, and
numbers. Mutating a list or dictionary stored as a component could leak through
a rollback.

Component names are useful for display and application-defined serialization,
but Baffle does not currently provide a serialization format.

## Events

Events are immutable values. Subclass `Event` with a frozen dataclass:

```python
from dataclasses import dataclass

from baffle import Event


@dataclass(frozen=True)
class Damage(Event):
    entity: str
    amount: int
```

Most domain events are signals whose behavior is supplied by rules. The base
`Event.apply` therefore does nothing. Baffle includes five state-changing
events:

- `Add(entity, component, amount, *, minimum=None, maximum=None)`
- `Create(entity, components)`
- `Delete(entity)`
- `Set(entity, component, value)`
- `Unset(entity, component)`

A custom event may override `apply` when it has one intrinsic state
transformation. It returns a `Rejection` when an expected condition prevents
the transformation and `None` otherwise. Treat `apply` as the mutation
boundary: rules should normally inspect the world and emit events rather than
mutate the world directly.

### Mutation responses

Mutation events expose keyword-only responses for state conflicts. Responses
keep simple storage behavior and its expected outcomes local to the event:

```python
from baffle import (
    Add,
    Delete,
    Limit,
    Response,
    Set,
)


Delete(
    "temporary-effect",
    on_missing_entity=Response.IGNORE,
)
Set(
    "player",
    HEALTH,
    10,
    on_missing_entity=Response.REJECT,
)
Add(
    "player",
    HEALTH,
    1,
    on_missing_component=Response.INITIALIZE,
)
Add(
    "player",
    HEALTH,
    -5,
    minimum=Limit(0, Response.CLAMP),
    maximum=Limit(100, Response.CLAMP),
)
Add(
    "player",
    KEYS,
    -1,
    minimum=Limit(0, Response.REJECT),
)
```

Response fields are typed as `Response`. Each event and limit validates that
the selected value is meaningful for that particular condition.

Responses have these general meanings:

| Response | Event outcome | Resolution outcome |
| --- | --- | --- |
| `REJECT` | returns a `Rejection` without changing state | `REJECTED` |
| `IGNORE` | returns `None` without changing state | `ACCEPTED` |
| `INITIALIZE` | initializes the missing component and returns `None` | `ACCEPTED` |
| `CLAMP` | substitutes a crossed limit and returns `None` | `ACCEPTED` |

Each event exposes only the responses that make sense for its operation:

| Event condition | Field | Valid responses | Default |
| --- | --- | --- | --- |
| `Create` finds its entity | `on_existing_entity` | `REJECT`, `IGNORE` | `IGNORE` |
| `Delete` cannot find its entity | `on_missing_entity` | `REJECT`, `IGNORE` | `IGNORE` |
| `Set` cannot find its entity | `on_missing_entity` | `REJECT`, `IGNORE` | `REJECT` |
| `Unset` cannot find its entity | `on_missing_entity` | `REJECT`, `IGNORE` | `IGNORE` |
| `Unset` cannot find its component | `on_missing_component` | `REJECT`, `IGNORE` | `IGNORE` |
| `Add` cannot find its entity | `on_missing_entity` | `REJECT`, `IGNORE` | `REJECT` |
| `Add` cannot find its component | `on_missing_component` | `REJECT`, `INITIALIZE` | `INITIALIZE` |
| `Add` would cross a `Limit` | `Limit.response` | `REJECT`, `CLAMP` | required |

The defaults ignore conditions where the requested postcondition already holds,
such as deleting an absent entity. Missing entities reject `Set` and `Add`
because ignoring them would silently discard a requested write. An ignored
event is still accepted, so normal react rules observe it.

`Set` always creates a missing component. `Add` initializes a missing component
from its first amount; otherwise it applies Python's `+` operator to the current
value and amount. This works for any compatible component type without assuming
a universal additive identity such as zero.

`Add.minimum` and `Add.maximum` accept optional `Limit` objects. Limits apply to
the resulting value, including a value produced by component initialization.
Each bound responds independently: `CLAMP` stores the boundary value, while
`REJECT` rejects the event without committing the attempted addition. When both
are present, the minimum must not exceed the maximum. An unbounded `Add` still
requires only compatible `+` operands; configured limits additionally require
values that support ordering comparisons.

Response fields appear in the default event representation so logs and traces
distinguish events with different behavior. An accepted ignored mutation is not
otherwise labeled as a no-op in `format_trace`.

World operations raise structured `EntityNotFoundError`,
`EntityAlreadyExistsError`, or `ComponentNotFoundError` exceptions for
catastrophic state failures. All three inherit from `WorldError` and carry the
entity—and, where applicable, component—that caused the failure. Built-in
mutation events catch only the specific state conflicts described by their
response fields. Other world errors and exceptions remain failures and
propagate.

## Rules and execution order

The event annotation on a callback determines what it handles. Rules also
match subclasses of that event type.

```python
@require
def spend_energy(world: World, event: Move) -> Iterable[Event]:
    yield Set(event.entity, ENERGY, world.get(event.entity, ENERGY) - 1)


@reject
def reject_exhausted(world: World, event: Move) -> Rejection | None:
    if world.get(event.entity, ENERGY) <= 0:
        return Rejection("exhausted")

    return None


@react
def record_movement(world: World, event: Move) -> Iterable[Event]:
    yield RecordMovement(event.entity)
```

`require` and `reject` rules share one ordered **before sequence**. For a given
event, matching rules execute in that compiled order:

1. A `require` callback is fully evaluated against one stable world state.
2. Its emitted events resolve sequentially and immediately.
3. Later rules observe changes made by accepted required events.
4. A rejected or aborted required event aborts the parent and stops processing.
5. A `reject` result stops processing and rejects the event.
6. Once every before rule allows the event, its `apply` method runs.

The whole root event is resolved against a working copy of the world. That copy
replaces the real world only if the root is accepted.

### Declaring order

Unconstrained application rules retain their order in `Ruleset(...)`, after the
built-in validation rules. Use `before` and `after` only when one rule genuinely
depends on another:

```python
@reject(before=("update_position",))
def reject_solids(world: World, event: EnterTile) -> Rejection | None:
    ...


@require(after=("push_occupant",))
def update_position(world: World, event: EnterTile) -> Iterable[Event]:
    ...
```

Rule names default to callback names and must be unique. Constraints are
validated when the `Ruleset` is constructed: unknown names, cycles, and
dependencies between before rules and react rules fail immediately.

Require and reject rules are sorted together. React rules form a separate
ordered sequence because they run after transaction resolution.

## Reactions and transaction boundaries

After an accepted root commits, react rules observe its accepted events in
execution order: required children before their parents. Every event emitted by
a reaction is queued as a new root transaction. Queued roots run FIFO until the
submission reaches quiescence.

All reaction callbacks for one resolved root observe the same final, committed
world. Their emitted events are fully collected before any resulting root is
executed. Reaction-rule ordering therefore controls callback and queue order; it
does not let a later reaction observe state produced by an earlier reaction.

If a root is rejected, its changes are rolled back and normal reactions do not
observe its attempted events. Instead, Baffle exposes one synthetic `Rejected`
event:

```python
from baffle import Rejected, react


@react
def record_rejected_move(
    world: World,
    event: Rejected,
) -> Iterable[Event]:
    if isinstance(event.root, Move):
        yield RecordRejectedMove(event.root.entity, event.rejection.reason)
```

`Rejected` contains:

- `root`: the root event whose transaction was rejected;
- `event`: the descendant event directly rejected by a rule or its mutation;
- `rejection`: the expected reason returned by the rule or event.

Reaction roots are independent transactions. Their rejection does not undo the
transaction they reacted to. If a reaction callback or emitted reaction root
fails catastrophically, its exception propagates, but the source and roots
committed earlier in the same submission remain committed. A failing emitted
root does not commit its own working state.

## Results and tracing

`submit(world, event, ruleset)` returns a `Trace` containing the external root
and every root created by reactions. Each resolution has one of three statuses:

| Status | Meaning |
| --- | --- |
| `ACCEPTED` | all requirements were accepted and the event was applied |
| `REJECTED` | a reject rule or the event's intrinsic mutation directly rejected it |
| `ABORTED` | a required descendant was rejected or aborted |

The most common inspection points are:

```python
trace = submit(world, event, ruleset)

if trace.root.accepted:
    print("accepted")
else:
    rejected = trace.root.rejected_resolution
    assert rejected is not None
    print(rejected.rejection)

print(format_trace(trace))
```

`format_trace` renders requirement and reaction causality. `walk_trace` exposes
the same causal traversal as structured `TraceVisit` objects. Each visit has a
`ResolutionRef`, which can be passed to `trace.resolution(reference)` when a
specific nested result is needed.

## Designing composable mechanics

Composition depends more on the event vocabulary than on the number of rules.
These guidelines work well in the grid-world demo:

- Model attempted transitions, not the function or input that caused them.
- Let different causes require the same lower-level event when other mechanics
  should treat those causes identically.
- Attach each rule to the narrowest event it understands.
- Use `require` for work that belongs inside the same rollback boundary.
- Use `react` for consequences that happen after the result is final.
- Make a rule return a valid result for every event type it declares.
- Declare ordering only when one rule must observe another rule's effects.
- Choose transaction boundaries deliberately; they define what atomic means.

For example, walking, pushing, teleportation, and knockback can all require
`EnterTile`. Collision then needs to understand only tile entry—not every
possible cause of movement.

```text
Move ──────┐
Push ──────┤
Teleport ──┼──> EnterTile ──> collision, doors, hazards, switches
Knockback ─┘
```

The complete [`demo/gridworld.py`](demo/gridworld.py) demonstrates recursive
pushing, collision, keys and doors, collection, pressure switches, rollback,
and formatted causal traces without putting those mechanics into one central
movement function.

## Limits and lower-level resolution

Recursive requirements and reactions can accidentally form unbounded chains.
Each submission therefore has an event-count and requirement-depth budget:

```python
from baffle import ExecutionLimits, submit


trace = submit(
    world,
    event,
    ruleset,
    limits=ExecutionLimits(max_depth=50, max_events=500),
)
```

The defaults are `max_depth=100` and `max_events=1_000`. Exceeding a limit
raises `SubmissionLimitError`; its `trace` contains roots that committed before
the failing root. The event budget spans the complete submission, including
reaction roots.

Most applications should use `submit`. The lower-level
`resolve(world, event, rules)` function executes one atomic root with require
and reject rules only; it neither adds built-in rules, runs reactions, nor builds
a submission trace. Pass `ruleset.before_rules` when resolving with a compiled
ruleset. Supplying a react rule is a programming error.

## Scope

Baffle currently provides:

- immutable event values;
- typed, name-based component keys and entity-component world state;
- configurable primitive mutation responses and atomic addition;
- ordered require, reject, and react rules;
- atomic root resolution and post-resolution reactions;
- rejection provenance and causal traces;
- execution limits for runaway event graphs.

Scheduling, rendering, persistence, serialization, deterministic replay,
observations, rewards, and application-specific entity models remain outside
the engine.
