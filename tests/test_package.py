import baffle


def test_public_names_are_importable() -> None:
    missing = [
        name
        for name in baffle.__all__
        if not hasattr(baffle, name)
    ]

    assert missing == []


def test_readme_example_runs() -> None:
    """Guard the documented entry point against export drift."""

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

    position = Component[tuple[int, int]]("position")
    solid = Component[bool]("solid")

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
        for entity in world.entities(position, solid):
            if world.get(entity, position) == event.destination:
                return Rejection("solid")

        return None

    @require(after=("reject_solids",))
    def update_position(world: World, event: EnterTile) -> Iterable[Event]:
        yield Set(event.entity, position, event.destination)

    ruleset = Ruleset([enter_tile, reject_solids, update_position])
    world = World(
        {
            "player": {position: (0, 0)},
            "wall": {position: (1, 0), solid: True},
        }
    )

    submit(world, Move("player", (0, 1)), ruleset)
    assert world.get("player", position) == (0, 1)

    trace = submit(world, Move("player", (1, 0)), ruleset)

    assert world.get("player", position) == (0, 1)
    assert trace.root.aborted
    assert trace.root.rejected_resolution is not None
    assert trace.root.rejected_resolution.rejection == Rejection("solid")
    assert format_trace(trace).endswith("reject reject_solids: solid")
