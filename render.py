"""Draws the 3D view as coloured half blocks.

How it works (this is called raycasting): the map is a flat grid. For every column
of the screen we follow one line from your eyes until it hits a wall. A near wall is
drawn tall, a far one short, and that is enough to fool your brain into seeing 3D.
"""

import math
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

import art
from maze import BACK, DOOR, FLOOR, GATE, PILLAR, SEALED, WALL, Plan

LEVELS = 16  # steps from full light to darkness
WALL_IN_VIEW = 1.5  # how close a wall must be to fill the screen, roughly


@dataclass(frozen=True)
class Sprite:
    art: str
    x: float
    y: float
    height: float
    lift: float = 0.0
    glows: bool = False
    white: bool = False  # drawn as a white flash


@dataclass(frozen=True)
class Text:
    """Letters written on top of the picture."""
    row: int
    column: int
    text: str
    colour: tuple = (238, 234, 224)
    back: tuple = (14, 11, 16)


def pack(colour: tuple) -> int:
    return colour[0] << 16 | colour[1] << 8 | colour[2]


def light(distance: float) -> int:
    return int((LEVELS - 1) * min(1.0, 1.6 / (1 + 0.17 * distance)))


def fade(colour: tuple, dark: tuple, level: int) -> int:
    amount = level / (LEVELS - 1)
    return pack(tuple(int(d + (c - d) * amount) for c, d in zip(colour, dark)))


@lru_cache(maxsize=16)
def shaded_walls(look: art.Look) -> dict:
    """walls[kind][level][u] is one column of a texture, already darkened."""
    wall = art.wall_texture(look)
    pillar = [[art.scale(c, 0.8 + 0.4 * math.sin(u / 5)) for c in wall[u]] for u in range(16)]
    textures = {
        WALL: wall,
        PILLAR: pillar,
        DOOR: art.door_texture("open"),
        SEALED: art.door_texture("sealed"),
        GATE: art.door_texture("sealed"),
        BACK: art.door_texture("back"),
    }
    return {
        kind: [
            [[fade(c, look.dark, level) for c in column] for column in texture]
            for level in range(LEVELS)
        ]
        for kind, texture in textures.items()
    }


@lru_cache(maxsize=1024)
def shaded_sprite(name: str, dark: tuple, level: int, white: bool) -> list:
    """A sprite as columns of colours, with -1 where you can see through it."""
    return [
        [-1 if c is None else 0xFFFFFF if white else fade(c, dark, level) for c in column]
        for column in art.sprite_columns(name)
    ]


@lru_cache(maxsize=4096)
def stretch(size: int, height: int) -> tuple[int, tuple[int, ...]]:
    """Which texture row to use for each screen row of a wall this tall."""
    top = (height - size) // 2
    first, last = max(0, top), min(height, top + size)
    return first, tuple((y - top) * art.TEXTURE // size for y in range(first, last))


def cast(grid, x: float, y: float, dx: float, dy: float):
    """Follow a line to the first wall: (distance, x square, y square, hit a side wall?)."""
    square_x, square_y = int(x), int(y)
    step_x, step_y = (1 if dx > 0 else -1), (1 if dy > 0 else -1)
    every_x = abs(1 / dx) if dx else math.inf
    every_y = abs(1 / dy) if dy else math.inf
    next_x = ((square_x + 1 - x) if dx > 0 else (x - square_x)) * every_x if dx else math.inf
    next_y = ((square_y + 1 - y) if dy > 0 else (y - square_y)) * every_y if dy else math.inf
    while True:
        if next_x < next_y:
            distance, on_side = next_x, True
            next_x += every_x
            square_x += step_x
        else:
            distance, on_side = next_y, False
            next_y += every_y
            square_y += step_y
        if grid[square_y][square_x] != FLOOR:
            return distance, square_x, square_y, on_side


def draw_world(width: int, height: int, plan: Plan, look: art.Look,
               x: float, y: float, angle: float, sprites: list[Sprite]):
    """Draw the room. Returns rows of colours, and where each door appears on screen."""
    ahead_x, ahead_y = math.cos(angle), math.sin(angle)
    spread = width / height / (2 * WALL_IN_VIEW)  # wider windows see more to the sides
    right_x, right_y = -ahead_y * spread, ahead_x * spread
    zoom = width / 2 / spread

    rows = _floor_and_ceiling(width, height, look, x, y, ahead_x, ahead_y, right_x, right_y, zoom)
    walls = shaded_walls(look)
    depth = [0.0] * width
    seen: dict[tuple[int, int], list[int]] = {}

    for column in range(width):
        across = (2 * column + 1) / width - 1
        dx, dy = ahead_x + right_x * across, ahead_y + right_y * across
        distance, square_x, square_y, on_side = cast(plan.grid, x, y, dx, dy)
        depth[column] = distance
        kind = plan.grid[square_y][square_x]
        hit = (y + distance * dy) if on_side else (x + distance * dx)
        u = int((hit - math.floor(hit)) * art.TEXTURE) % art.TEXTURE
        if (dx < 0) if on_side else (dy > 0):
            u = art.TEXTURE - 1 - u  # so that textures are never mirrored

        level = light(distance)
        if on_side:
            level = max(0, level - 2)  # corners are easier to see if one side is darker
        size = max(1, int(zoom / max(distance, 0.05)))
        row, texture_rows = stretch(size, height)
        colours = walls[kind][level][u]
        for v in texture_rows:
            rows[row][column] = colours[v]
            row += 1
        if kind >= DOOR:
            spot = seen.setdefault((square_x, square_y), [column, column, 0])
            spot[1] = column
            spot[2] = max(spot[2], size)

    _draw_sprites(rows, depth, width, height, look, x, y, ahead_x, ahead_y, spread, zoom, sprites)
    return rows, seen


def _floor_and_ceiling(width, height, look, x, y, ahead_x, ahead_y, right_x, right_y, zoom):
    rows = []
    middle = height / 2
    columns = range(width)
    for row in range(height):
        distance = zoom / 2 / max(0.5, abs(row + 0.5 - middle))
        level = light(distance)
        if row < middle:
            rows.append([fade(look.ceiling, look.dark, level)] * width)
            continue
        one = fade(look.floor, look.dark, level)
        two = fade(art.scale(look.floor, 0.78), look.dark, level)
        # The floor is a chessboard. Its squares are found by walking along the row.
        start_x = x + distance * (ahead_x - right_x)
        start_y = y + distance * (ahead_y - right_y)
        step_x = distance * right_x * 2 / width
        step_y = distance * right_y * 2 / width
        rows.append([
            two if (int(start_x + step_x * c + 99) + int(start_y + step_y * c + 99)) & 1 else one
            for c in columns
        ])
    return rows


def _draw_sprites(rows, depth, width, height, look, x, y, ahead_x, ahead_y, spread, zoom, sprites):
    in_view = []
    for sprite in sprites:
        away_x, away_y = sprite.x - x, sprite.y - y
        distance = away_x * ahead_x + away_y * ahead_y
        if distance > 0.25:
            in_view.append((distance, away_y * ahead_x - away_x * ahead_y, sprite))
    in_view.sort(key=lambda entry: -entry[0])  # far ones first, so near ones cover them

    for distance, sideways, sprite in in_view:
        level = LEVELS - 1 if sprite.glows else min(LEVELS - 1, light(distance) + 1)
        columns = shaded_sprite(sprite.art, look.dark, level, sprite.white)
        tall = sprite.height * zoom / distance
        wide = tall * len(columns) / len(columns[0])
        bottom = height / 2 + (0.5 - sprite.lift) * zoom / distance
        top = bottom - tall
        left = width / 2 * (1 + sideways / distance / spread) - wide / 2
        first_row, last_row = max(0, int(top)), min(height, int(bottom))
        texture_rows = [
            min(len(columns[0]) - 1, max(0, int((row + 0.5 - top) / tall * len(columns[0]))))
            for row in range(first_row, last_row)
        ]
        for column in range(max(0, int(left)), min(width, int(left + wide) + 1)):
            u = int((column + 0.5 - left) / wide * len(columns))
            if depth[column] < distance or not 0 <= u < len(columns):
                continue
            colours = columns[u]
            row = first_row
            for v in texture_rows:
                if colours[v] >= 0:
                    rows[row][column] = colours[v]
                row += 1


def plain(text: str) -> str:
    """Text where every letter is exactly one cell wide, so the picture stays straight."""
    return "".join(
        c if c.isprintable() and not unicodedata.combining(c)
        and unicodedata.east_asian_width(c) not in "WF" and ord(c) < 0x10000 else "?"
        for c in unicodedata.normalize("NFC", text)
    )


def shorten(text: str, width: int) -> str:
    return text if len(text) <= width else text[:max(0, width - 1)] + "…"


@lru_cache(maxsize=200_000)
def _two_pixels(top: int, bottom: int, red: bool) -> str:
    if red:  # you were just hit
        top, bottom = (min(255, (c >> 16) + 90) << 16 | (c >> 9 & 0x7F) << 8 | (c & 0xFF) >> 1
                       for c in (top, bottom))
    return (f"\x1b[38;2;{top >> 16};{top >> 8 & 255};{top & 255}"
            f";48;2;{bottom >> 16};{bottom >> 8 & 255};{bottom & 255}m")


def letters(colour: tuple, back: tuple) -> str:
    return "\x1b[38;2;{};{};{};48;2;{};{};{}m".format(*colour, *back)


def to_lines(rows: list[list[int]], texts: list[Text], red: bool = False) -> list[str]:
    """Turn colours into terminal lines, two rows of pixels per line."""
    by_row: dict[int, list[Text]] = {}
    for text in texts:
        by_row.setdefault(text.row, []).append(text)

    lines = []
    for index in range(len(rows) // 2):
        codes = [_two_pixels(t, b, red) for t, b in zip(rows[2 * index], rows[2 * index + 1])]
        marks = ["▀"] * len(codes)
        for text in by_row.get(index, ()):
            code = letters(text.colour, text.back)
            for column, letter in enumerate(plain(text.text), start=text.column):
                if 0 <= column < len(codes):
                    codes[column], marks[column] = code, letter
        line, last = [], None
        for code, mark in zip(codes, marks):
            if code != last:
                line.append(code)
                last = code
            line.append(mark)
        lines.append("".join(line))
    return lines
