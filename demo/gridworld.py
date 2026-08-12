from dataclasses import dataclass
from enum import Enum, StrEnum

import readchar

from baffle import (
    Component,
    Delete,
    Event,
    Rejection,
    Ruleset,
    Set,
    Unset,
    World,
    format_trace,
    react,
    reject,
    require,
    submit,
)


# ------------ #
# Vector + Ops #
# ------------ #

type Vec2 = tuple[int, int]


def scale(a: int, x: Vec2) -> Vec2:
    return a*x[0], a*x[1]


def _get_sign(a: int):
    if a > 0:
        return 1
    elif a < 0:
        return -1
    else:
        return 0


def direction(a: Vec2) -> Vec2:
    return _get_sign(a[0]), _get_sign(a[1])


def add(a: Vec2, b: Vec2) -> Vec2:
    return a[0] + b[0], a[1] + b[1]


def subtract(a: Vec2, b: Vec2) -> Vec2:
    return a[0] - b[0], a[1] - b[1]


# ---------- #
# Game Vocab #
# ---------- #

class Entity(StrEnum):
    GAME = "game"
    PLAYER = "player"


class Status(StrEnum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILURE = "failure"


class EntityTag(StrEnum):
    PLAYER = "player"
    WALL = "wall"
    BLOCK = "block"
    DOOR = "door"
    KEY = "key"
    SWITCH_UNPRESSED = "switch_unpressed"
    SWITCH_PRESSED = "switch_pressed"
    TOGGLE = "toggle"


ENTITY_SYMBOLS: dict[EntityTag, str] = {
    EntityTag.PLAYER: "@",
    EntityTag.WALL: "#",
    EntityTag.BLOCK: "B",
    EntityTag.DOOR: "D",
    EntityTag.KEY: "K",
    EntityTag.SWITCH_UNPRESSED: "=",
    EntityTag.SWITCH_PRESSED: "-",
    EntityTag.TOGGLE: "=",
}


STATUS = Component[Status]("status")
BOUNDS = Component[Vec2]("bounds")
STATIC_SOLID_MATRIX = Component[tuple[str, ...]]("static_solid_matrix")
TAG = Component[EntityTag]("tag")
POSITION = Component[Vec2]("position")
SOLID = Component[bool]("solid")
PUSHABLE = Component[bool]("pushable")
PUSHER = Component[bool]("pusher")
COLLECTABLE = Component[Component[int]]("collectable")
COLLECTOR = Component[bool]("collector")
KEY = Component[int]("key")
LOCK = Component[Component[int]]("lock")
SWITCH_SIGNAL = Component[tuple[str, ...]]("switch_signal")
SWITCH_PRESSED = Component[bool]("switch_pressed")


# ------ #
# Events #
# ------ #

@dataclass(frozen=True)
class Intent(Event):
    """An event that may be submitted by an external actor."""


@dataclass(frozen=True)
class Move(Intent):
    entity: str
    direction: Vec2


@dataclass(frozen=True)
class Wait(Intent):
    entity: str


@dataclass(frozen=True)
class EnterTile(Event):
    entity: str
    position: tuple[int, int]
    direction: tuple[int, int] | None = None


@dataclass(frozen=True)
class Collect(Event):
    taker: str
    giver: str
    item: Component[int]


@dataclass(frozen=True)
class SwitchSignal(Event):
    value: tuple[str, ...]
    sender: str


# ----- #
# Rules #
# ----- #

@reject
def game_over(world: World, event: Intent):
    if (status := world.get(Entity.GAME, STATUS)) != Status.RUNNING:
        return Rejection(f"GAME OVER (status: {status})")


@require
def enter_tile(world: World, event: Move):
    position = world.get(event.entity, POSITION)
    destination = add(event.direction, position)
    yield EnterTile(
        entity=event.entity,
        position=destination,
        direction=event.direction,
    )


@require
def push(world: World, event: EnterTile):
    if not (
        event.direction
        and world.get(event.entity, PUSHER, default=False)
        and world.get(event.entity, SOLID, default=False)
    ):
        return

    for entity in world.query(POSITION, SOLID, PUSHABLE):
        if (
            world.get(entity, POSITION) == event.position
            and world.get(entity, SOLID)
            and world.get(entity, PUSHABLE)
        ):
            yield Move(entity=entity, direction=event.direction)


@require
def unlock(world: World, event: EnterTile):
    for entity in world.query(POSITION, LOCK):
        lock = world.get(entity, LOCK)
        count = world.get(event.entity, lock, default=0)
        if world.get(entity, POSITION) == event.position and count > 0:
            yield Set(entity=event.entity, component=lock, value=count - 1)
            yield Delete(entity=entity)


@reject
def solid_collision(world: World, event: EnterTile):
    for entity in world.query(POSITION, SOLID):
        position = world.get(entity, POSITION)
        if world.get(entity, SOLID) and position == event.position:
            return Rejection(
                f"solid {entity} at position {position}"
            )


@reject
def grid_geometry(world: World, event: EnterTile):
    w, h = world.get(Entity.GAME, BOUNDS)
    x, y = event.position
    if not (0 <= x < w and 0 <= y < h):
        return Rejection(f"tile {x},{y} out of bounds for {w}x{h} (WxH) grid")

    matrix = world.get(Entity.GAME, STATIC_SOLID_MATRIX, default=())
    if matrix[y][x] == "#":
        return Rejection(f"static solid at position {event.position}")


@require
def set_position(world: World, event: EnterTile):
    yield Set(
        entity=event.entity,
        component=POSITION,
        value=event.position,
    )


@react
def collectable(world: World, event: EnterTile):
    if not world.has(event.entity, COLLECTOR):
        return

    for entity in world.query(POSITION, COLLECTABLE):
        if world.get(entity, POSITION) == event.position:
            yield Collect(
                taker=event.entity,
                giver=entity,
                item=world.get(entity, COLLECTABLE),
            )


@require
def collect(world: World, event: Collect):
    if (
        event.taker in world
        and event.giver in world
        and world.get(event.giver, COLLECTABLE, default=None) == event.item
    ):
        taker_current = world.get(event.taker, event.item, default=0)
        yield Set(entity=event.taker, component=event.item, value=taker_current + 1)
        yield Delete(entity=event.giver)


@react
def switch_unpressed(world: World, event: EnterTile):
    if not world.get(event.entity, SOLID, default=False):
        return

    for entity in world.query(POSITION, SWITCH_SIGNAL):
        if world.get(entity, POSITION) == event.position:
            yield SwitchSignal(
                value=world.get(entity, SWITCH_SIGNAL),
                sender=entity,
            )


@require
def switch_pressed(world: World, event: SwitchSignal):
    signal_value = event.value
    match signal_value:
        case ("delete", str(entity)):
            # Check that conditions are still valid?
            # Ugh, cumbersome.

            if entity in world:
                yield Delete(entity=entity)

            if event.sender in world:
                yield Unset(
                    entity=event.sender,
                    component=SWITCH_SIGNAL,
                )
                yield Set(
                    entity=event.sender,
                    component=SWITCH_PRESSED,
                    value=True,
                )
                yield Set(
                    entity=event.sender,
                    component=TAG,
                    value=EntityTag.SWITCH_PRESSED,
                )

        case _:
            raise ValueError(f"unknown signal: {signal_value!r}")


# --------- #
# Interface #
# --------- #

class Direction(Enum):
    UP = (0, -1)
    DOWN = (0, 1)
    LEFT = (-1, 0)
    RIGHT = (1, 0)


CONTROLS = {
    readchar.key.UP: ("move", Direction.UP),
    readchar.key.DOWN: ("move", Direction.DOWN),
    readchar.key.LEFT: ("move", Direction.LEFT),
    readchar.key.RIGHT: ("move", Direction.RIGHT),
    "q": ("quit",),
    "w": ("wait",),
}

CONTROL_DISPLAY = {
    readchar.key.UP: "⏶",
    readchar.key.DOWN: "⏷",
    readchar.key.LEFT: "⏵",
    readchar.key.RIGHT: "⏴",
}


def format_controls():
    controls = []
    for key, action in CONTROLS.items():
        key = CONTROL_DISPLAY.get(key, key)
        action_name, *action_rest = action
        if action_rest:
            direction, = action_rest
            action_name = f"{action_name} {direction.name.lower()}"

        controls.append(f"- {key}: {action_name}")

    return "\n".join(controls)


def format_world(world: World):
    w, h = world.get(Entity.GAME, BOUNDS)
    legend: dict[str, list[str]] = {}
    grid: list[list[str]] = [w*["."] for _ in range(h)]
    if matrix := world.get(Entity.GAME, STATIC_SOLID_MATRIX):
        grid = [list(row) for row in matrix]

    for entity in reversed(list(world.query(POSITION, TAG))):
        if symbol := ENTITY_SYMBOLS.get(world.get(entity, TAG)):
            x, y = world.get(entity, POSITION)
            grid[y][x] = symbol
            if symbols := legend.get(symbol):
                symbols.append(entity)
            else:
                legend[symbol] = [entity]

    grid_text = "\n".join("".join(row) for row in grid)
    return grid_text


def read_input():
    while True:
        print("Select: ", end="", flush=True)
        key = readchar.readkey()
        # print()
        if action := CONTROLS.get(key):
            match action:
                case ("quit",):
                    return None
                case ("wait",):
                    return Wait(Entity.PLAYER)
                case ("move", direction):
                    return Move(Entity.PLAYER, direction=direction.value)
                case _:
                    raise ValueError(f"unknown action {action!r}")

        print(f"\n- invalid input {key!r}", flush=True)


def create_ruleset() -> Ruleset:
    return Ruleset(
        [
            game_over,
            collect,
            switch_pressed,
            enter_tile,
            push,
            unlock,
            solid_collision,
            grid_geometry,
            set_position,
            collectable,
            switch_unpressed,
        ]
    )


def create_world() -> World:
    static_solid_matrix = (
        ".........",
        ".........",
        "......#..",
        ".........",
        ".........",
    )

    # .........
    # .@BB.#...
    # ......#..
    # .K.DD=...
    # .........

    world = World(
        {
            Entity.GAME: {
                STATUS: Status.RUNNING,
                BOUNDS: (len(static_solid_matrix[0]), len(static_solid_matrix)),
                STATIC_SOLID_MATRIX: static_solid_matrix,
            },
            Entity.PLAYER: {
                TAG: EntityTag.PLAYER,
                POSITION: (1, 1),
                SOLID: True,
                PUSHER: True,
                COLLECTOR: True,
            },
            "block-1": {
                TAG: EntityTag.BLOCK,
                POSITION: (2, 1),
                SOLID: True,
                PUSHER: True,
                PUSHABLE: True,
            },
            "block-2": {
                TAG: EntityTag.BLOCK,
                POSITION: (3, 1),
                SOLID: True,
                PUSHER: True,
                PUSHABLE: True,
            },
            "key-1": {
                TAG: EntityTag.KEY,
                POSITION: (1, 3),
                COLLECTABLE: KEY,
            },
            "door-1": {
                TAG: EntityTag.DOOR,
                POSITION: (3, 3),
                SOLID: True,
                LOCK: KEY,
            },
            "door-2": {
                TAG: EntityTag.DOOR,
                POSITION: (4, 3),
                SOLID: True,
                LOCK: KEY,
            },
            "wall-1": {
                TAG: EntityTag.WALL,
                POSITION: (5, 1),
                SOLID: True,
            },
            "switch-1": {
                TAG: EntityTag.SWITCH_UNPRESSED,
                POSITION: (5, 3),
                SWITCH_SIGNAL: ("delete", "wall-1"),
            },
        },
    )

    return world


def main():
    ruleset = create_ruleset()
    world = create_world()

    turn = 1
    print("Controls:")
    print(format_controls())
    print()
    print("Turn:", turn)
    print(format_world(world))
    while True:
        print()
        event = read_input()
        print(event)
        print()
        if not event:
            print("terminating...")
            return

        trace = submit(world, event, ruleset)
        print("Trace:")
        print(format_trace(trace))
        print()

        turn += 1
        print("Turn:", turn)
        print(format_world(world))


if __name__ == '__main__':
    main()
