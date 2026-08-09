from dataclasses import dataclass
from enum import Enum, StrEnum

import readchar

from baffle import (
    Delete,
    Event,
    Rejection,
    Ruleset,
    Set,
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


class Component(StrEnum):
    STATUS = "status"
    BOUNDS = "bounds"
    STATIC_SOLID_MATRIX = "static_solid_matrix"
    TAG = "tag"
    POSITION = "position"
    SOLID = "solid"
    PUSHABLE = "pushable"
    PUSHER = "pusher"
    COLLECTABLE = "collectable"
    COLLECTOR = "collector"
    KEY = "key"
    LOCK = "lock"
    SWITCH_UNPRESSED = "switch_unpressed"
    SWITCH_PRESSED = "switch_pressed"
    TOGGLE = "toggle"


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


ENTITY_SYMBOLS: dict[str, str] = {
    EntityTag.PLAYER: "@",
    EntityTag.WALL: "#",
    EntityTag.BLOCK: "B",
    EntityTag.DOOR: "D",
    EntityTag.KEY: "K",
    EntityTag.SWITCH_UNPRESSED: "=",
    EntityTag.SWITCH_PRESSED: "-",
    EntityTag.TOGGLE: "=",
}


# ------ #
# Events #
# ------ #

@dataclass(frozen=True)
class Move(Event):
    entity: str
    direction: Vec2


@dataclass(frozen=True)
class Wait(Event):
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
    item: str


@dataclass(frozen=True)
class SwitchSignal(Event):
    value: tuple[str, ...]
    sender: str


# ------- #
# Helpers #
# ------- #

def ensure_str(value) -> str:
    if isinstance(value, str):
        return value

    raise ValueError(f"value {value!r} is not a valid `str`")


def ensure_int(value) -> int:
    if isinstance(value, int):
        return value

    raise ValueError(f"value {value!r} is not a valid `int`")


def ensure_vec2(value) -> Vec2:
    if (
        isinstance(value, tuple)
        and len(value) == 2
        and isinstance(value[0], int)
        and isinstance(value[1], int)
    ):
        return value

    raise ValueError(f"value {value!r} is not a valid `Vec2`")


def ensure_tuple_of_str(value) -> tuple[str, ...]:
    if all(isinstance(x, str) for x in value):
        return value

    raise ValueError(f"value {value!r} is not a valid `tuple[str, ...]`")


def get_grid_bounds(world: World) -> Vec2:
    w, h = ensure_vec2(world.get(Entity.GAME, Component.BOUNDS))
    return w, h


# ----- #
# Rules #
# ----- #

@reject
def game_over(world: World, event: Event):
    if (status := world.get(Entity.GAME, Component.STATUS)) != Status.RUNNING:
        return Rejection(f"GAME OVER (status: {status})")


@require
def enter_tile(world: World, event: Move):
    position = ensure_vec2(world.get(event.entity, Component.POSITION))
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
        and world.get(event.entity, Component.PUSHER, default=None)
        and world.get(event.entity, Component.SOLID, default=None)
    ):
        return

    for entity, components in world.entities.items():
        if (
            components.get(Component.POSITION) == event.position
            and components.get(Component.SOLID)
            and components.get(Component.PUSHABLE)
        ):
            yield Move(entity=entity, direction=event.direction)


@require
def unlock(world: World, event: EnterTile):
    for entity, components in world.entities.items():
        if (
            components.get(Component.POSITION) == event.position
            and isinstance((lock := components.get(Component.LOCK)), str)
            and (count := ensure_int(world.get(event.entity, lock, default=0))) > 0
        ):
            yield Set(entity=event.entity, component=lock, value=count - 1)
            yield Delete(entity=entity)


@reject
def solid_collision(world: World, event: EnterTile):
    for entity, components in world.entities.items():
        if not components.get(Component.SOLID):
            continue

        if (position := components.get(Component.POSITION)) == event.position:
            return Rejection(f"solid {entity} at position {position}")


@reject
def static_solid_collision(world: World, event: EnterTile):
    matrix = ensure_tuple_of_str(
        world.get(
            entity=Entity.GAME,
            component=Component.STATIC_SOLID_MATRIX,
            default=None,
        ),
    )
    x, y = event.position
    if matrix and matrix[y][x] == "#":
        return Rejection(f"static solid at position {event.position}")


@reject
def grid_bounds(world: World, event: EnterTile):
    w, h = get_grid_bounds(world)
    x, y = event.position

    if 0 <= x < w and 0 <= y < h:
        return

    return Rejection(f"tile {x},{y} out of bounds for {w}x{h} (WxH) grid")


@require
def set_position(world: World, event: EnterTile):
    yield Set(
        entity=event.entity,
        component="position",
        value=event.position,
    )


@react
def collectable(world: World, event: EnterTile):
    if Component.COLLECTOR not in world.entities[event.entity]:
        return

    for entity, components in world.entities.items():
        if (
            components.get(Component.POSITION) == event.position
            and (collectable := components.get(Component.COLLECTABLE))
        ):
            collectable = ensure_str(collectable)
            yield Collect(taker=event.entity, giver=entity, item=collectable)


@require
def collect(world: World, event: Collect):
    if event.taker in world.entities and event.giver in world.entities:
        taker_current = ensure_int(world.entities[event.taker].get(event.item, 0))
        yield Set(entity=event.taker, component=event.item, value=taker_current + 1)
        yield Delete(entity=event.giver)


@react
def switch_unpressed(world: World, event: EnterTile):
    if not world.get(event.entity, Component.SOLID, default=None):
        return

    for entity, components in world.entities.items():
        if (
            components.get(Component.POSITION) == event.position
            and (value := components.get(Component.SWITCH_UNPRESSED))
        ):
            value = ensure_tuple_of_str(value)
            yield SwitchSignal(
                value=value,
                sender=entity,
            )


@require
def switch_pressed(world: World, event: SwitchSignal):
    signal_value = event.value
    match signal_value:
        case ("delete", str(entity)):
            if entity in world.entities:
                yield Delete(entity=entity)

            yield Set(
                entity=event.sender,
                component=Component.SWITCH_UNPRESSED,
                value=False,
            )
            yield Set(
                entity=event.sender,
                component=Component.SWITCH_PRESSED,
                value=True,
            )
            yield Set(
                entity=event.sender,
                component=Component.TAG,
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
    w, h = get_grid_bounds(world)
    legend: dict[str, list[str]] = {}
    grid: list[list[str]] = [w*["."] for _ in range(h)]
    if (matrix := world.entities[Entity.GAME].get(Component.STATIC_SOLID_MATRIX)):
        grid = [list(row) for row in ensure_tuple_of_str(matrix)]

    for entity, components in reversed(list(world.entities.items())):
        if (
            (position := components.get(Component.POSITION))
            and (tag := components.get(Component.TAG))
            and (symbol := ENTITY_SYMBOLS.get(ensure_str(tag)))
        ):
            x, y = ensure_vec2(position)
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


def main():
    ruleset = Ruleset(
        [
            game_over,
            collect,
            switch_pressed,
            enter_tile,
            push,
            unlock,
            solid_collision,
            grid_bounds,
            static_solid_collision,
            set_position,
            collectable,
            switch_unpressed,
        ]
    )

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
                Component.STATUS: Status.RUNNING,
                Component.BOUNDS: (9, 5),
                Component.STATIC_SOLID_MATRIX: static_solid_matrix,
            },
            Entity.PLAYER: {
                Component.TAG: EntityTag.PLAYER,
                Component.POSITION: (1, 1),
                Component.SOLID: True,
                Component.PUSHER: True,
                Component.COLLECTOR: True,
            },
            "block-1": {
                Component.TAG: EntityTag.BLOCK,
                Component.POSITION: (2, 1),
                Component.SOLID: True,
                Component.PUSHER: True,
                Component.PUSHABLE: True,
            },
            "block-2": {
                Component.TAG: EntityTag.BLOCK,
                Component.POSITION: (3, 1),
                Component.SOLID: True,
                Component.PUSHER: True,
                Component.PUSHABLE: True,
            },
            "key-1": {
                Component.TAG: EntityTag.KEY,
                Component.POSITION: (1, 3),
                Component.COLLECTABLE: Component.KEY,
            },
            "door-1": {
                Component.TAG: EntityTag.DOOR,
                Component.POSITION: (3, 3),
                Component.SOLID: True,
                Component.LOCK: Component.KEY,
            },
            "door-2": {
                Component.TAG: EntityTag.DOOR,
                Component.POSITION: (4, 3),
                Component.SOLID: True,
                Component.LOCK: Component.KEY,
            },
            "wall-1": {
                Component.TAG: EntityTag.WALL,
                Component.POSITION: (5, 1),
                Component.SOLID: True,
            },
            "switch-1": {
                Component.TAG: EntityTag.SWITCH_UNPRESSED,
                Component.POSITION: (5, 3),
                Component.SWITCH_UNPRESSED: ("delete", "wall-1"),
            },
        },
    )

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
