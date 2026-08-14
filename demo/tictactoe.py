from dataclasses import dataclass
import string

from baffle import (
    Component,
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

# --------- #
# Utilities #
# --------- #

EMPTY = "."

type Vec2 = tuple[int, int]
type Board = tuple[tuple[str, ...], ...]


def update_board(board: Board, position: Vec2, player: str):
    x, y = position
    row = board[y]
    new_row = (*row[:x], player, *row[x+1:])
    new_board = (*board[:y], new_row, *board[y+1:])
    return new_board


def check_win_condition(board: Board, n: int, player: str, position: Vec2) -> bool:
    """Check if the given player won with their last move at position.
    
    Returns True if they achieved a line of length n, False otherwise.
    """
    last_j, last_i = position
    height = len(board)
    width = len(board[0])
    
    # We only need the base axes now. 
    # We will search both forwards (+di, +dj) and backwards (-di, -dj) along each.
    axes = [
        (0, 1),   # Horizontal
        (1, 0),   # Vertical
        (1, 1),   # Diagonal down-right
        (1, -1)   # Diagonal down-left
    ]
    
    for di, dj in axes:
        # Start at 1 to count the piece that was just placed
        count = 1 
        
        # Check in the positive direction (forward)
        for step in range(1, n):
            i = last_i + (di * step)
            j = last_j + (dj * step)
            if 0 <= i < height and 0 <= j < width and board[i][j] == player:
                count += 1
            else:
                break # Stop counting this direction if the chain breaks or hits an edge
                
        # Check in the negative direction (backward)
        for step in range(1, n):
            i = last_i - (di * step)
            j = last_j - (dj * step)
            if 0 <= i < height and 0 <= j < width and board[i][j] == player:
                count += 1
            else:
                break
                
        # If the total consecutive pieces on this axis meets or exceeds n, they win
        if count >= n:
            return True
            
    return False


# ---------- #
# Game Vocab #
# ---------- #s

GAME = "game"
BOUNDS = Component[Vec2]("bounds")
BOARD = Component[Board]("board")
WIN_LENGTH = Component[int]("win_length")
WINNER = Component[str]("winner")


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


@reject
def inbounds(world: World, event: Mark):
    x, y = event.position
    w, h = world.get(GAME, BOUNDS)
    if 0 <= x < w and 0 <= y < h:
        return

    return Rejection(
        f"position ({x}, {y}) out of bound for board with shape ({w}, {h})",
    )


@reject
def occupied(world: World, event: Mark):
    x, y = event.position
    board = world.get(GAME, BOARD)
    if board[y][x] != '.':
        return Rejection(f"position ({x}, {y}) occupied.")


@require
def claim_position(world: World, event: Mark):
    board = world.get(GAME, BOARD)
    new_board = update_board(board, event.position, event.player)
    yield Set(GAME, BOARD, new_board)


@react
def won(world: World, event: Mark):
    board = world.get(GAME, BOARD)
    n = world.get(GAME, WIN_LENGTH)
    did_win = check_win_condition(board, n, event.player, event.position)
    if did_win:
        yield Set(GAME, WINNER, event.player)


# --------- #
# Interface #
# --------- #


def format_board(world: World):
    board = world.get(GAME, BOARD)
    return '\n'.join(''.join(row) for row in board)


def get_move():
    while True:
        text = input(f"enter move column and row: ")
        values = text.split()
        if len(values) != 2:
            print("[ERROR] expected two values\n")
            continue

        try:
            x, y = [int(_.strip(',')) for _ in values]
        except ValueError:
            print(f"[ERROR] could not convert values to int: {values!r}\n")
            continue

        return x - 1, y - 1


def main(
    width: int = 3,
    height: int = 3,
    win_length: int = 3,
    num_players: int = 2,
):
    if len(string.ascii_letters) < num_players:
        raise ValueError(f"number of players must be <= {len(string.ascii_letters)}")

    players = (*string.ascii_lowercase[:num_players],)

    world = World(
        {
            GAME: {
                BOUNDS: (width, height),
                BOARD: height * (width * (EMPTY,),),
                WIN_LENGTH: win_length,
                WINNER: "",
            },
        },
    )
    ruleset = Ruleset(
        [
            game_over,
            inbounds,
            occupied,
            claim_position,
            won,
        ],
    )

    turn = 1
    player = players[0]
    print(f"[TURN: {turn}, PLAYER: {player}]")
    print()
    print(format_board(world))
    print()
    while not world.get(GAME, WINNER):
        position = get_move()
        event = Mark(player, position=position)
        print(event)
        trace = submit(world, event, ruleset)
        print("Trace:")
        print(format_trace(trace))
        print()

        turn += 1
        player = players[(turn - 1) % len(players)]
        print(f"[TURN: {turn}, PLAYER: {player}]")
        print()
        print(format_board(world))
        print()

    winner = world.get(GAME, WINNER)
    print(f"[WINNER: {winner}]")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--width", type=int, default=3)
    parser.add_argument("--height", type=int, default=3)
    parser.add_argument("--win_length", type=int, default=3)
    parser.add_argument("--num_players", type=int, default=2)
    kwargs = vars(parser.parse_args())
    main(**kwargs)
