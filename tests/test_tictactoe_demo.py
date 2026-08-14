from demo.tictactoe import (
    BOARD,
    BOUNDS,
    GAME,
    WIN_LENGTH,
    WINNER,
    format_screen,
)
from baffle import World


def test_format_screen_shows_board_and_controls():
    world = World(
        {
            GAME: {
                BOUNDS: (3, 3),
                BOARD: (("X", ".", "."), (".", "O", "."), (".", ".", ".")),
                WIN_LENGTH: 3,
                WINNER: "",
            }
        }
    )

    screen = format_screen(world, ("X", "O"), "X", 3, color=False)

    assert "TIC · TAC · TOE" in screen
    assert "TURN 03   X to move" in screen
    assert "1   │  X  │     │     │" in screen
    assert "cell number (1–9)" in screen


def test_format_screen_celebrates_winning_line():
    world = World(
        {
            GAME: {
                BOUNDS: (3, 3),
                BOARD: (("X", "X", "X"), ("O", "O", "."), (".", ".", ".")),
                WIN_LENGTH: 3,
                WINNER: "X",
            }
        }
    )

    screen = format_screen(world, ("X", "O"), "O", 6, color=False)

    assert "X wins the round!" in screen
