"""Tiny map generator: a walled room with scattered obstacles."""
from __future__ import annotations

from collections import deque
from random import Random

Point = tuple[int, int]


def generate_walls(width: int, height: int, density: float, rng: Random, start: Point) -> set[Point]:
    """Border walls plus random interior walls; every free cell stays reachable from ``start``."""
    walls: set[Point] = {(x, y) for x in range(width) for y in range(height) if x in (0, width - 1) or y in (0, height - 1)}
    for x in range(1, width - 1):
        for y in range(1, height - 1):
            if (x, y) != start and rng.random() < density:
                walls.add((x, y))
    reachable = reachable_cells(width, height, walls, start)
    # Wall off pockets that the player could never reach (keeps item placement fair).
    for x in range(1, width - 1):
        for y in range(1, height - 1):
            if (x, y) not in reachable:
                walls.add((x, y))
    return walls


def reachable_cells(width: int, height: int, walls: set[Point], start: Point) -> set[Point]:
    """8-directional flood fill (the game allows diagonal moves)."""
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                nxt = (x + dx, y + dy)
                if nxt in seen or nxt in walls or not (0 <= nxt[0] < width and 0 <= nxt[1] < height):
                    continue
                seen.add(nxt)
                queue.append(nxt)
    return seen
