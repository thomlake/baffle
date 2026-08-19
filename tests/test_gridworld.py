from demo import gridworld

from baffle import submit


def test_recursive_push_composes_with_collision_and_position_update() -> None:
    world = gridworld.create_world()

    trace = submit(
        world,
        gridworld.Move(gridworld.Entity.PLAYER, (1, 0)),
        gridworld.create_ruleset(),
    )

    assert trace.root.accepted
    assert world.get(gridworld.Entity.PLAYER, gridworld.POSITION) == (2, 1)
    assert world.get("block-1", gridworld.POSITION) == (3, 1)
    assert world.get("block-2", gridworld.POSITION) == (4, 1)


def test_failed_recursive_push_rolls_back_every_position() -> None:
    world = gridworld.create_world()
    ruleset = gridworld.create_ruleset()

    submit(
        world,
        gridworld.Move(gridworld.Entity.PLAYER, (1, 0)),
        ruleset,
    )
    before = world.snapshot()

    trace = submit(
        world,
        gridworld.Move(gridworld.Entity.PLAYER, (1, 0)),
        ruleset,
    )

    assert trace.root.aborted
    assert world.snapshot() == before


def test_unlock_is_atomic_with_entering_the_door_tile() -> None:
    world = gridworld.create_world()
    world.set(gridworld.Entity.PLAYER, gridworld.POSITION, (2, 3))
    world.set(gridworld.Entity.PLAYER, gridworld.KEY, 1)

    trace = submit(
        world,
        gridworld.Move(gridworld.Entity.PLAYER, (1, 0)),
        gridworld.create_ruleset(),
    )

    assert trace.root.accepted
    assert not world.has_entity("door-1")
    assert world.get(gridworld.Entity.PLAYER, gridworld.KEY) == 0
    assert world.get(gridworld.Entity.PLAYER, gridworld.POSITION) == (3, 3)


def test_collection_runs_as_a_post_commit_reaction() -> None:
    world = gridworld.create_world()
    world.set(gridworld.Entity.PLAYER, gridworld.POSITION, (0, 3))

    trace = submit(
        world,
        gridworld.Move(gridworld.Entity.PLAYER, (1, 0)),
        gridworld.create_ruleset(),
    )

    assert trace.root.accepted
    assert len(trace.entries) > 1
    assert not world.has_entity("key-1")
    assert world.get(gridworld.Entity.PLAYER, gridworld.KEY) == 1
