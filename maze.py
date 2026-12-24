"""Turns a room into a floor plan for the 3D view.

The same room always gives the same plan. x grows to the right, y grows downwards,
and you arrive at the bottom looking up.
"""

import math
import random
import zlib
from dataclasses import dataclass

import narrator
from gatekeeper import Item, Room

# What fills a square of the grid.
FLOOR, WALL, PILLAR, DOOR, SEALED, BACK, GATE = range(7)

INNER_WIDTH = 7
MIDDLE = 4  # the centre column
SHORTEST = 9
MAX_ITEMS = 40  # more than this would be a carpet, not a room
MAX_CHESTS = 8
NORTH = -math.pi / 2


@dataclass(frozen=True)
class Door:
    kind: int  # DOOR, SEALED, BACK or GATE
    name: str
    front: tuple[int, int]  # the square you stand on to use it
    inward: float  # the direction that faces into the room


@dataclass(frozen=True)
class Thing:
    kind: str  # an item kind, or "chest", "ember" or "boss"
    x: float
    y: float
    item: Item | None = None


@dataclass
class Plan:
    grid: list[list[int]]  # grid[y][x]
    doors: dict[tuple[int, int], Door]
    things: list[Thing]
    items_left_out: int

    @property
    def width(self) -> int:
        return len(self.grid[0])

    @property
    def height(self) -> int:
        return len(self.grid)

    def entry(self, came_from: str = "") -> tuple[float, float, float]:
        """Where you stand after coming through a door, and which way you look."""
        way_in = next(d for d in self.doors.values() if d.kind in (BACK, GATE))
        for door in self.doors.values():
            if door.kind == DOOR and door.name == came_from:
                way_in = door
        return way_in.front[0] + 0.5, way_in.front[1] + 0.5, way_in.inward


def build(room: Room, guarded: bool, entrance: bool) -> Plan:
    rng = random.Random(zlib.crc32(room.name.encode("utf-8", "replace")))
    names = [(DOOR, name) for name in room.doors] + [(SEALED, "")] * room.sealed_doors
    items = room.items[:MAX_ITEMS]
    chests = min(room.sealed_chests, MAX_CHESTS)

    pairs = max(0, math.ceil((len(names) - 2) / 2))
    length = max(SHORTEST, 3 * pairs + 2)
    while True:
        plan_grid, doors = _walls(names, length, entrance)
        spots = _free_spots(plan_grid, doors, guarded, length, rng)
        if len(spots) >= len(items) + chests:
            break
        length += 2

    things = []
    if guarded:
        things.append(Thing("boss", MIDDLE + 0.5, 2.5))
    if entrance:
        things.append(Thing("ember", MIDDLE - 0.5, length - 1.5))
    for item in items:
        kind = narrator.item_kind(item)
        if kind == "artifact":  # the best loot lies deepest in the room
            spot = min(spots, key=lambda s: (s[1], abs(s[0] - MIDDLE)))
            spots.remove(spot)
        else:
            spot = spots.pop()
        things.append(Thing(kind, spot[0] + 0.5, spot[1] + 0.5, item))
    for _ in range(chests):
        spot = spots.pop()
        things.append(Thing("chest", spot[0] + 0.5, spot[1] + 0.5))
    return Plan(plan_grid, doors, things, len(room.items) - len(items))


def _walls(names, length, entrance):
    width = INNER_WIDTH + 2
    grid = [
        [WALL if x in (0, width - 1) or y in (0, length + 1) else FLOOR for x in range(width)]
        for y in range(length + 2)
    ]
    doors = {(MIDDLE, length + 1): Door(GATE if entrance else BACK, "", (MIDDLE, length), NORTH)}

    # Doors go up both sides, nearest first. The last two are in the far wall.
    places = []
    for index in range(max(0, len(names) - 2)):
        y = length - 2 - 3 * (index // 2)
        if index % 2 == 0:
            places.append(((0, y), (1, y), 0.0))
        else:
            places.append(((width - 1, y), (width - 2, y), math.pi))
    places += [((2, 0), (2, 1), math.pi / 2), ((6, 0), (6, 1), math.pi / 2)]
    for (kind, name), (cell, front, inward) in zip(names, places):
        doors[cell] = Door(kind, name, front, inward)
    for (x, y), door in doors.items():
        grid[y][x] = door.kind
    return grid, doors


def _free_spots(grid, doors, guarded, length, rng):
    """Add pillars to the grid, then list the squares where loot can lie."""
    # Pillars never touch each other or a wall, so they cannot block the way.
    style = rng.choice(("rows", "scattered", "none"))
    if style == "rows":
        for y in range(4, length - 2, 4):
            grid[y][2] = grid[y][6] = PILLAR
    elif style == "scattered":
        for _ in range(length // 3):
            x, y = rng.choice((2, 3, 5, 6)), rng.randint(4, length - 3)
            around = [grid[y + j][x + i] for i in (-1, 0, 1) for j in (-1, 0, 1)]
            if not any(around):
                grid[y][x] = PILLAR

    taken = {door.front for door in doors.values()}
    taken |= {(MIDDLE + i, length - j) for i in (-2, -1, 0, 1, 2) for j in (0, 1, 2)}
    if guarded:
        taken |= {(MIDDLE + i, 2 + j) for i in (-1, 0, 1) for j in (-1, 0, 1, 2)}
    spots = [
        (x, y)
        for y in range(1, length + 1)
        for x in range(1, INNER_WIDTH + 1)
        if (x + y) % 2 == 0 and grid[y][x] == FLOOR and (x, y) not in taken
    ]
    rng.shuffle(spots)
    return spots
