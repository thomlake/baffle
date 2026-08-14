from demo.tictactoe import (
    BOARD,
    GAME,
    TIED,
    WINNER,
    WINNING_CELLS,
    Mark,
    create_ruleset,
    create_world,
    format_screen,
)
from baffle import submit


def test_format_screen_shows_board_and_controls():
    world = create_world(3, 3, 3)
    world.set(
        GAME,
        BOARD,
        (("X", ".", "."), (".", "O", "."), (".", ".", ".")),
    )

    screen = format_screen(world, ("X", "O"), "X", 3, color=False)

    assert "TIC · TAC · TOE" in screen
    assert "TURN 03   X to move" in screen
    assert "1   │  X  │     │     │" in screen
    assert "cell number (1–9)" in screen


def test_format_screen_celebrates_winning_line():
    world = create_world(3, 3, 3)
    world.set(
        GAME,
        BOARD,
        (("X", "X", "X"), ("O", "O", "."), (".", ".", ".")),
    )
    world.set(GAME, WINNER, "X")
    world.set(GAME, WINNING_CELLS, ((0, 0), (1, 0), (2, 0)))

    screen = format_screen(world, ("X", "O"), "O", 6, color=False)

    assert "X wins the round!" in screen


def test_game_rules_record_winner_and_winning_cells():
    world = create_world(3, 3, 3)
    ruleset = create_ruleset()

    submit(world, Mark("X", (0, 0)), ruleset)
    submit(world, Mark("X", (1, 0)), ruleset)
    submit(world, Mark("X", (2, 0)), ruleset)

    assert world.get(GAME, WINNER) == "X"
    assert world.get(GAME, WINNING_CELLS) == ((0, 0), (1, 0), (2, 0))
    assert not world.get(GAME, TIED)


def test_game_rules_record_tie():
    world = create_world(3, 3, 3)
    ruleset = create_ruleset()
    moves = (
        ("X", (0, 0)),
        ("O", (1, 0)),
        ("X", (2, 0)),
        ("X", (0, 1)),
        ("O", (1, 1)),
        ("O", (2, 1)),
        ("O", (0, 2)),
        ("X", (1, 2)),
        ("X", (2, 2)),
    )

    for player, position in moves:
        submit(world, Mark(player, position), ruleset)

    assert world.get(GAME, TIED)
    assert not world.get(GAME, WINNER)
    assert not world.get(GAME, WINNING_CELLS)
