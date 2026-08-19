# Baffle

> A rules engine for composable event-driven simulations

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
| `require` | another event must succeed first | failure aborts and rolls back the root event |
| `reject` | an attempted transition is invalid | rejection rolls back the root event |
| `apply` | an event has one intrinsic state transition | the callback runs atomically after before rules |
| `react` | something should happen after the result is final | emitted events run as new root transactions |

A useful test is: **should failure of the new event undo the event that caused
it?** If yes, use `require`. If no, use `react`.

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
    World,
    apply,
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


@apply
def update_position(world: World, event: EnterTile) -> None:
    world.set(event.entity, POSITION, event.destination)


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

The failed submission produces this causal trace:

```text
[0] ABORTED Move(entity='player', destination=(1, 0))
  require enter_tile -> [0:0] REJECTED EnterTile(entity='player', destination=(1, 0))
    reject reject_solids: solid
```

`Move` requires `EnterTile`, but collision rejects the tile entry. The child is
`REJECTED`, its parent is `ABORTED`, and the player's earlier position remains
unchanged.

The apply rule runs only after every before rule permits the event, so position
cannot change until collision permits the tile entry.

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

- `has_entity(entity)` and `entities()`
- `get(entity, component, default=...)`
- `has_component(entity, component)`
- `query(*components)`
- `create`, `delete`, `set`, and `unset`
- `snapshot()`

Missing data fails immediately unless a default is supplied. `World` exposes
domain methods rather than emulating a built-in container.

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

Events contain data but no behavior. Most domain events are signals whose
meaning is supplied by rules. Baffle includes four state-changing events:

- `Create(entity, components)`
- `Delete(entity)`
- `Set(entity, component, value)`
- `Unset(entity, component)`

The state-changing events are implemented by built-in apply rules automatically
included in every `Ruleset`. Application code can define the terminal state
transition for a custom event with `@apply`. A supplied apply rule for one of
the built-in event types replaces that event's default apply rule.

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


@apply
def move(world: World, event: Move) -> None:
    world.set(event.entity, POSITION, event.destination)


@react
def record_movement(world: World, event: Move) -> Iterable[Event]:
    yield RecordMovement(event.entity)
```

`require` and `reject` rules share one ordered **before sequence**. Apply rules
form the terminal application phase, and react rules run after resolution. For
a given event:

1. A `require` callback is fully evaluated against one stable world state.
2. Its emitted events resolve sequentially and immediately.
3. Later rules observe changes made by accepted required events.
4. A failed required event aborts the parent and stops further processing.
5. A `reject` result stops processing and rejects the event.
6. Once every before rule succeeds, the most specific matching apply rule runs.
7. If no apply rule matches, the event is accepted as a signal with no direct
   state transition.

An apply callback may mutate the transactional world and return a `Rejection`
when its atomic transition cannot be performed. No other rule or event can
interleave between its state checks and writes. An apply rejection rolls back
the root transaction just like a reject-rule rejection.

```python
@apply
def spend(world: World, event: Spend) -> Rejection | None:
    balance = world.get(event.entity, COINS)
    remaining = balance - event.amount

    if remaining < 0:
        return Rejection("insufficient coins")

    world.set(event.entity, COINS, remaining)
    return None
```

Here the read, constraint, and write are one uninterrupted application step.
Direct world changes inside an apply callback do not create additional events
or trace entries. Use required events instead when other mechanics should
observe the constituent transitions.

The whole root event is resolved against a working copy of the world. That copy
replaces the real world only if the root is accepted.

### Declaring order

Unconstrained rules retain their order in `Ruleset(...)`. Use `before` and
`after` only when one rule genuinely depends on another:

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
dependencies between different execution sequences fail immediately.

Require and reject rules are sorted together. React rules form a separate
ordered sequence because they run after transaction resolution. Apply rules do
not accept ordering constraints: only one applies to an event, selected by the
most specific event type.

## Reactions and transaction boundaries

After an accepted root commits, react rules observe its accepted events in
execution order: required children before their parents. Every event emitted by
a reaction is queued as a new root transaction. Queued roots run FIFO until the
submission reaches quiescence.

If a root fails, its changes are rolled back and normal reactions do not observe
its attempted events. Instead, Baffle exposes one synthetic `Rejected` event:

```python
from baffle import Rejected, react


@react
def record_failed_move(
    world: World,
    event: Rejected,
) -> Iterable[Event]:
    if isinstance(event.root, Move):
        yield RecordFailedMove(event.root.entity, event.rejection.reason)
```

`Rejected` contains:

- `root`: the root event whose transaction failed;
- `event`: the descendant event directly rejected by a rule;
- `rejection`: the reason returned by its reject or apply rule.

Reaction roots are independent transactions. Their failure does not undo the
transaction they reacted to, and roots already committed earlier in the same
submission remain committed.

## Results and tracing

`submit(world, event, ruleset)` returns a `Trace` containing the external root
and every root created by reactions. Each resolution has one of three statuses:

| Status | Meaning |
| --- | --- |
| `ACCEPTED` | all requirements succeeded and the event was applied |
| `REJECTED` | a reject or apply rule directly rejected this event |
| `ABORTED` | a required descendant failed |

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

`Resolution.applied_by` identifies the selected apply rule, or is `None` for
an accepted signal with no direct state transition. Apply-time rejection also
records that rule in `rejected_by`.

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
`resolve(world, event, rules)` function executes one atomic root with require,
reject, and apply rules; it neither runs reactions nor builds a submission
trace. Built-in apply rules are present even when `rules` is empty.

## Scope

Baffle currently provides:

- immutable event values;
- typed, name-based component keys and entity-component world state;
- ordered require and reject rules, terminal apply rules, and react rules;
- atomic root resolution and post-resolution reactions;
- rejection provenance and causal traces;
- execution limits for runaway event graphs.

Scheduling, rendering, persistence, serialization, deterministic replay,
observations, rewards, and application-specific entity models remain outside
the engine.
