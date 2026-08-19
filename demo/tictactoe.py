from dataclasses import dataclass
import os
import string
import sys

from baffle import (
    Component,
    Event,
    Rejection,
    Ruleset,
    Set,
    World,
    apply,
    format_trace,
    react,
    reject,
    require,
    submit,
)

# --------- #
# Utilities #
# --------- #

EMPTY = "."
PLAYER_SYMBOLS = (
    "X",
    "O",
    *tuple(char for char in string.ascii_uppercase if char not in "XO"),
)

type Vec2 = tuple[int, int]
type Board = tuple[tuple[str, ...], ...]


def update_board(board: Board, position: Vec2, player: str) -> Board:
    x, y = position
    row = board[y]
    new_row = (*row[:x], player, *row[x + 1:])
    new_board = (*board[:y], new_row, *board[y + 1:])
    return new_board


def winning_line(
    board: Board,
    n: int,
    player: str,
    position: Vec2,
) -> tuple[Vec2, ...]:
    """Return the winning line completed by the latest move, if one exists."""
    last_x, last_y = position
    height = len(board)
    width = len(board[0])
    axes = ((1, 0), (0, 1), (1, 1), (1, -1))

    for dx, dy in axes:
        before: list[Vec2] = []
        after: list[Vec2] = []

        for step in range(1, n):
            x = last_x - dx * step
            y = last_y - dy * step
            if 0 <= x < width and 0 <= y < height and board[y][x] == player:
                before.append((x, y))
            else:
                break

        for step in range(1, n):
            x = last_x + dx * step
            y = last_y + dy * step
            if 0 <= x < width and 0 <= y < height and board[y][x] == player:
                after.append((x, y))
            else:
                break

        line = (*reversed(before), position, *after)
        if len(line) >= n:
            return line[:n]

    return ()


# ---------- #
# Game Vocab #
# ---------- #

GAME = "game"
BOUNDS = Component[Vec2]("bounds")
BOARD = Component[Board]("board")
WIN_LENGTH = Component[int]("win_length")
WINNER = Component[str]("winner")
WINNING_CELLS = Component[tuple[Vec2, ...]]("winning_cells")
TIED = Component[bool]("tied")


# ------ #
# Events #
# ------ #

@dataclass(frozen=True)
class Mark(Event):
    player: str
    position: Vec2


# ----- #
# Rules #
# ----- #

@reject
def game_over(world: World, event: Mark):
    if (winner := world.get(GAME, WINNER, default=None)):
        return Rejection(f"GAME OVER (winner: {winner})")
    if world.get(GAME, TIED, default=False):
        return Rejection("GAME OVER (tie)")


@reject
def inbounds(world: World, event: Mark):
    x, y = event.position
    w, h = world.get(GAME, BOUNDS)
    if 0 <= x < w and 0 <= y < h:
        return

    return Rejection(
        f"that cell is outside the {w} × {h} board",
    )


@reject
def occupied(world: World, event: Mark):
    x, y = event.position
    board = world.get(GAME, BOARD)
    if board[y][x] != EMPTY:
        return Rejection("that square is already taken")


@apply
def claim_position(world: World, event: Mark):
    board = world.get(GAME, BOARD)
    new_board = update_board(board, event.position, event.player)
    world.set(GAME, BOARD, new_board)


@react
def finish_game(world: World, event: Mark):
    board = world.get(GAME, BOARD)
    n = world.get(GAME, WIN_LENGTH)
    line = winning_line(board, n, event.player, event.position)

    if line:
        yield Set(GAME, WINNER, event.player)
        yield Set(GAME, WINNING_CELLS, line)
    elif all(mark != EMPTY for row in board for mark in row):
        yield Set(GAME, TIED, True)


# --------- #
# Interface #
# --------- #


class Color:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    CORAL = "\033[38;5;203m"
    CYAN = "\033[38;5;81m"
    GOLD = "\033[38;5;221m"
    LAVENDER = "\033[38;5;183m"
    GREEN = "\033[38;5;114m"
    RED = "\033[38;5;204m"
    SLATE = "\033[38;5;245m"


PLAYER_COLORS = (Color.CORAL, Color.CYAN, Color.GOLD, Color.LAVENDER)


def style(text: str, *codes: str, color: bool) -> str:
    if not color:
        return text

    return "".join(codes) + text + Color.RESET


def format_board(world: World, players: tuple[str, ...], *, color: bool) -> str:
    board = world.get(GAME, BOARD)
    width, height = world.get(GAME, BOUNDS)
    winning_cells = world.get(GAME, WINNING_CELLS)
    label_width = len(str(max(width, height)))
    cell_width = max(5, len(str(width)) + 2)
    margin = " " * (label_width + 3)

    columns = margin + " ".join(
        f"{column:^{cell_width}}" for column in range(1, width + 1)
    )
    top = margin + "╭" + "┬".join("─" * cell_width for _ in range(width)) + "╮"
    middle = margin + "├" + "┼".join("─" * cell_width for _ in range(width)) + "┤"
    bottom = margin + "╰" + "┴".join("─" * cell_width for _ in range(width)) + "╯"

    lines = [
        style(columns, Color.DIM, color=color),
        style(top, Color.SLATE, color=color),
    ]
    for y, row in enumerate(board):
        cells: list[str] = []
        for x, mark in enumerate(row):
            symbol = " " if mark == EMPTY else mark
            symbol = f"{symbol:^{cell_width}}"
            if mark in players:
                player_color = PLAYER_COLORS[players.index(mark) % len(PLAYER_COLORS)]
                attributes = (player_color, Color.BOLD)
                if (x, y) in winning_cells:
                    attributes = (Color.GREEN, Color.BOLD)

                symbol = style(symbol, *attributes, color=color)

            # Center before applying ANSI codes so escape bytes do not affect width.
            cells.append(symbol)

        row_label = style(f"{y + 1:>{label_width}}", Color.DIM, color=color)
        border = style("│", Color.SLATE, color=color)
        lines.append(f"{row_label}   {border}{border.join(cells)}{border}")
        if y < height - 1:
            lines.append(style(middle, Color.SLATE, color=color))

    lines.append(style(bottom, Color.SLATE, color=color))
    return "\n".join(lines)


def format_screen(
    world: World,
    players: tuple[str, ...],
    player: str,
    turn: int,
    *,
    color: bool,
    message: str = "",
    trace_text: str = "",
) -> str:
    width, height = world.get(GAME, BOUNDS)
    player_color = PLAYER_COLORS[players.index(player) % len(PLAYER_COLORS)]
    title = style("✦  B A F F L E", Color.LAVENDER, Color.BOLD, color=color)
    subtitle = style("   TIC · TAC · TOE", Color.BOLD, color=color)
    winner = world.get(GAME, WINNER)

    if winner:
        status = (
            style("◆  ", Color.GOLD, color=color)
            + style(winner, Color.GREEN, Color.BOLD, color=color)
            + style(" wins the round!", Color.GREEN, color=color)
        )
    elif world.get(GAME, TIED):
        status = style(
            "◇  Draw — beautifully balanced.",
            Color.GOLD,
            Color.BOLD,
            color=color,
        )
    else:
        status = (
            style(f"TURN {turn:02}", Color.DIM, color=color)
            + "   "
            + style(player, player_color, Color.BOLD, color=color)
            + " to move"
        )

    controls = style(
        f"Enter column + row (e.g. 2 1), a cell number "
        f"(1–{width * height}), or q to quit",
        Color.DIM,
        color=color,
    )
    sections = [
        f"{title}\n{subtitle}",
        status,
        format_board(world, players, color=color),
        controls,
    ]
    if message:
        sections.append(message)
    if trace_text:
        sections.append(style("Baffle trace", Color.DIM, color=color) + f"\n{trace_text}")

    return "\n\n".join(sections)


def get_move(width: int, height: int, *, color: bool) -> Vec2 | None:
    while True:
        prompt = style("Move", Color.BOLD, color=color) + "  › "
        try:
            text = input(prompt).strip().lower()
        except EOFError:
            return None

        if text in {"q", "quit", "exit"}:
            return None

        values = text.replace(",", " ").split()
        if len(values) == 1:
            try:
                cell = int(values[0]) - 1
            except ValueError:
                cell = -1

            if 0 <= cell < width * height:
                return cell % width, cell // width

        if len(values) != 2:
            print(
                style(
                    "Please enter a column and row, such as 2 1.",
                    Color.RED,
                    color=color,
                )
            )
            continue

        try:
            x, y = (int(value) for value in values)
        except ValueError:
            print(style("Columns and rows must be numbers.", Color.RED, color=color))
            continue

        return x - 1, y - 1


def clear_screen() -> None:
    if sys.stdout.isatty():
        print("\033[2J\033[H", end="")


def create_world(width: int, height: int, win_length: int) -> World:
    return World(
        {
            GAME: {
                BOUNDS: (width, height),
                BOARD: height * (width * (EMPTY,),),
                WIN_LENGTH: win_length,
                WINNER: "",
                WINNING_CELLS: (),
                TIED: False,
            },
        },
    )


def create_ruleset() -> Ruleset:
    return Ruleset(
        [
            game_over,
            inbounds,
            occupied,
            claim_position,
            finish_game,
        ],
    )


def main(
    width: int = 3,
    height: int = 3,
    win_length: int = 3,
    num_players: int = 2,
    *,
    show_trace: bool = False,
    no_color: bool = False,
) -> None:
    if num_players < 2 or num_players > len(PLAYER_SYMBOLS):
        raise ValueError(
            f"number of players must be between 2 and {len(PLAYER_SYMBOLS)}"
        )
    if width < 1 or height < 1:
        raise ValueError("board dimensions must be positive")
    if win_length < 1 or win_length > max(width, height):
        raise ValueError("win length must fit along at least one board axis")

    players = PLAYER_SYMBOLS[:num_players]
    color = sys.stdout.isatty() and not no_color and "NO_COLOR" not in os.environ

    world = create_world(width, height, win_length)
    ruleset = create_ruleset()

    turn = 1
    player = players[0]
    message = ""
    trace_text = ""
    while True:
        clear_screen()
        print(
            format_screen(
                world,
                players,
                player,
                turn,
                color=color,
                message=message,
                trace_text=trace_text,
            )
        )
        print()

        if world.get(GAME, WINNER) or world.get(GAME, TIED):
            return

        position = get_move(width, height, color=color)
        if position is None:
            print(style("\nThanks for playing. ✦", Color.DIM, color=color))
            return

        event = Mark(player, position=position)
        trace = submit(world, event, ruleset)
        trace_text = format_trace(trace) if show_trace else ""

        if trace.root.rejected:
            rejection = trace.root.rejection
            if rejection is None:
                raise ValueError("Rejected move is missing its reason")

            message = style(f"Not there — {rejection.reason}.", Color.RED, color=color)
            continue

        turn += 1
        player = players[(turn - 1) % len(players)]
        message = ""


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--width", type=int, default=3)
    parser.add_argument("--height", type=int, default=3)
    parser.add_argument("--win_length", type=int, default=3)
    parser.add_argument("--num_players", type=int, default=2)
    parser.add_argument("--trace", action="store_true", dest="show_trace")
    parser.add_argument("--no_color", action="store_true")
    kwargs = vars(parser.parse_args())
    main(**kwargs)
