"""Every picture in the 3D view: wall textures, colours for each theme, and sprites.

A sprite is drawn with letters, one per pixel, using PAINT below. Change a letter
and you change the game.
"""

import random
from dataclasses import dataclass

TEXTURE = 16  # wall textures are 16 x 16

PAINT = {
    "k": (24, 18, 24), "d": (74, 72, 84), "g": (134, 134, 146), "w": (238, 234, 224),
    "s": (222, 210, 178), "t": (204, 168, 112), "b": (126, 80, 44), "n": (76, 46, 28),
    "r": (188, 42, 42), "o": (232, 128, 40), "y": (242, 208, 88), "G": (96, 164, 72),
    "e": (48, 92, 48), "B": (72, 112, 200), "c": (110, 214, 222), "p": (136, 76, 176),
    "v": (78, 48, 108), "m": (214, 84, 160),
}

SPRITES = {
    "artifact": """
        .....yy.....
        .....bb.....
        .....bb.....
        ..yyyyyyyy..
        .....wg.....
        .....wg.....
        .....wg.....
        .....wg.....
        .....wg.....
        ...ddwgdd...
        ..dggddggd..
        .dddddddddd.""",
    "scroll": """
        .tttttttt.
        nttttttttn
        .tkkktkkt.
        .tttttttt.
        .tkktkkkt.
        .tttttttt.
        nttttttttn
        .tttttttt.""",
    "husk": """
        ..dddd..
        .d....d.
        d......d
        d..d...d
        d.d....d
        d..d...d
        .d....d.
        ..dddd..""",
    "tome": """
        .rrrrrrrr.
        rrryyyyrrr
        rrrrrrrrrr
        rrryyyyrrr
        rrrrrrrrrr
        rrrrrrrrrr
        wwwwwwwwww
        .rrrrrrrr.""",
    "portrait": """
        yyyyyyyyyy
        yBBBBBBBBy
        yBBBssBBBy
        yBBskskBBy
        yBBssssBBy
        yBBBssBBBy
        yBrrrrrrBy
        yyyyyyyyyy""",
    "vision": """
        ...cccc...
        ..cwccBc..
        .cwccBBBc.
        .cccmmBBc.
        .ccBmmBcc.
        ..cBBBcc..
        ...cccc...
        ..bbbbbb..
        .nnnnnnnn.""",
    "song": """
        ...pppppp.
        ...pppppp.
        ...p....p.
        ...p....p.
        ...p....p.
        .ppp..ppp.
        pppp.pppp.
        .pp...pp..""",
    "rune": """
        ..dddd..
        .dggggd.
        dgcggcgd
        dggccggd
        dggccggd
        dgcggcgd
        dggggggd
        dddddddd""",
    "crate": """
        bbbbbbbbbb
        bnbbbbbbnb
        bbnbbbbnbb
        bbbnbbnbbb
        bbbbnnbbbb
        bbbnbbnbbb
        bbnbbbbnbb
        bbbbbbbbbb""",
    "contraption": """
        ...o..o...
        ..gggggg..
        .ggrggggg.
        ogggddgggo
        .ggdyydgg.
        ogggddgggo
        .gggggggg.
        ..k....k..""",
    "trinket": """
        ...mm...
        ..mwmm..
        ..mmmm..
        ...mm...
        ..yyyy..
        .yy..yy.
        .yy..yy.
        ..yyyy..""",
    "chest": """
        .bbbbbbbbbb.
        bbgbbbbbbgbb
        bbbgbbbbgbbb
        ggggyyyygggg
        bbbbykkybbbb
        bbbgbyybgbbb
        bbgbbbbbbgbb
        nnnnnnnnnnnn""",
    "ember": """
        ....y.....
        ....yo....
        ...oyy....
        ...oyyo...
        ..ooywyo..
        ..oywwyo..
        ..ooyyoo..
        ...orro...
        ..n.kk.n..
        .nnnnnnnn.
        ggkgkkgkgg""",
    "ember 2": """
        .....y....
        ....oy....
        ....yyo...
        ...oyyo...
        ..oywyoo..
        ..oywwyo..
        ..ooyyoo..
        ...orro...
        ..n.kk.n..
        .nnnnnnnn.
        ggkgkkgkgg""",
    "goblin market": """
        ....y..yy..y....
        ....yyyyyyyy....
        ....yryyyyry....
        .G..GGGGGGGG..G.
        .GGGGGGGGGGGGGG.
        ..GGGrkGGkrGGG..
        ...GGGGGGGGGG...
        ...GGkkkkkkGG...
        ...GGkwkwkwGG...
        ....GGGGGGGG....
        ..rrrrryyrrrrr..
        .GrrrrryyrrrrrG.
        GG.rrrryyrrrr.GG
        GG.rrrrrrrrrr.GG
        .G.nnnnyynnnn.G.
        ...rrrrrrrrrr...
        ....GG....GG....
        ...eee....eee...""",
    "crypt": """
        ..dddddddddddd..
        ...kddddddddk.y.
        ....ssssssss..y.
        ...ssssssssss.y.
        ...sskksskkss...
        ...sskrsskrss...
        ...ssssksssss...
        ....ssssssss....
        ....sksksksk....
        .....ssssss.....
        ..vvvvvwwvvvvv..
        .vvvvvvwwvvvvvv.
        .vv.vvvrrvvv.vv.
        .ss.vvvrrvvv.ss.
        .s..vvvvvvvv..s.
        ....vvvvvvvv....
        ...vvvvvvvvvv...
        ...vvvvvvvvvv...""",
    "forge": """
        ....gggggggg....
        ....gddddddg....
        ....gccddccg....
        ....gddddddg....
        ....ggkkkkgg....
        .ggggggggggggg..
        ggggdggoogggdgg.
        gggggggooggggggg
        ggg.gggoogggg.oo
        ggg.gggggggg..oo
        ggg.ggdddggg..o.
        ggg.gggggggg....
        ddd.gggggggg....
        ....ggg..ggg....
        ....ggg..ggg....
        ....ggg..ggg....
        ....ggg..ddd....
        ...dddd..dddd...""",
    "haunted gallery": """
        ...yyyyyyyyyy...
        ...yssssssssy...
        ...yskksskksy...
        ...yskrsskrsy...
        ...yssssssssy...
        ...yssrrrrssy...
        ...yssssssssy...
        ...yyyyyyyyyy...
        .......ss.......
        ....rrrrrrrr....
        ...rrrryyrrrr...
        ..ss.rrrrrr.ss..
        ..s..rrrrrr..s..
        ..s.rrrrrrrr.s..
        ...rrrrrrrrrr...
        ..rrrrrrrrrrrr..
        ..rrrrrrrrrrrr..
        ..mmmmmmmmmmmm..""",
    "choir of the dead": """
        ...wwwwwwwwww...
        ..wwwwwwwwwwww..
        ..wwssssssssww..
        ...wskksskksw.y.
        ...wskrsskrsw.y.
        ....ssssssss..y.
        ....sskkkkss..y.
        .....ssssss..ss.
        ...ppppwwpppppp.
        ..pppppwwpppp...
        .ppp.ppkkpp.....
        .pp..pppppp.....
        .ss..pppppp.....
        .....pppppp.....
        ....ppp..ppp....
        ....pp....pp....
        ....vv....vv....
        ...vvv....vvv...""",
    "library": """
        .....bbbbbb.....
        ....bbbbbbbb....
        ...bbssssssbb...
        ...bssssssssb...
        ...bsddssddsb...
        ...bssssssssb...
        ...bbsskkssbb...
        ....bbssssbb....
        ..bbbbbbbbbbbb..
        .bbbbbnnnnbbbbb.
        .bb.bbbnnbbb.bb.
        .bb.rrrrrrrr.bb.
        .ssrrwwwwwwrrss.
        ....rrrrrrrr....
        ...bbbbbbbbbb...
        ...bbbbbbbbbb...
        ..bbbbbbbbbbbb..
        ..nnnnnnnnnnnn..""",
    "ruin": """
        .......gg.......
        ......bggo......
        .....bbgoo......
        ....dbbggoot....
        ....ddggbBBt....
        ...gdyykgyykt...
        ...ggyrkgyrkt...
        ..bbggddggttoo..
        ..bddkkkkkkkgo..
        .ggdkwkkwkwkrrg.
        .gbbdkkkkkkgrrg.
        .ooBBggddbbttgg.
        ggoBBbbggddttgbb
        gddbbttggoobbddg
        ddggbbddttggBBoo""",
}


def sprite_columns(name: str) -> list[list[tuple | None]]:
    """A sprite as columns of colours, with None where you can see through it."""
    rows = [row.strip() for row in SPRITES[name].strip().splitlines()]
    return [[PAINT.get(row[x]) for row in rows] for x in range(len(rows[0]))]


@dataclass(frozen=True)
class Look:
    """How a theme looks: its wall pattern and its colours."""
    pattern: str
    wall: tuple
    accent: tuple
    floor: tuple
    ceiling: tuple
    dark: tuple  # what everything fades into


LOOKS = {
    "goblin market": Look("planks", (134, 92, 48), (214, 172, 60), (74, 64, 40), (34, 28, 20), (10, 9, 5)),
    "crypt": Look("bricks", (98, 106, 126), (48, 52, 68), (56, 60, 74), (26, 28, 38), (6, 7, 12)),
    "forge": Look("plates", (86, 78, 82), (236, 112, 32), (62, 48, 44), (30, 20, 20), (14, 5, 3)),
    "haunted gallery": Look("frames", (112, 36, 48), (214, 172, 76), (82, 56, 40), (36, 18, 24), (12, 4, 7)),
    "choir of the dead": Look("pipes", (124, 96, 154), (232, 206, 120), (58, 44, 76), (26, 18, 38), (8, 5, 14)),
    "library": Look("shelves", (100, 62, 34), (206, 162, 92), (78, 54, 36), (32, 24, 18), (10, 7, 4)),
    "ruin": Look("bricks", (108, 112, 88), (54, 82, 46), (66, 68, 52), (28, 32, 26), (7, 9, 6)),
    "crossroads": Look("bricks", (118, 108, 98), (64, 56, 50), (70, 64, 58), (30, 27, 25), (8, 7, 7)),
    "empty cell": Look("bricks", (84, 88, 90), (46, 48, 52), (52, 54, 56), (24, 25, 27), (6, 6, 7)),
    "sealed vault": Look("plates", (88, 100, 120), (208, 176, 84), (52, 58, 70), (22, 26, 34), (5, 7, 11)),
}


def scale(colour: tuple, amount: float) -> tuple:
    return tuple(max(0, min(255, int(part * amount))) for part in colour)


def wall_texture(look: Look) -> list[list[tuple]]:
    """The wall of a theme as 16 columns of 16 colours."""
    rng = random.Random(look.pattern)
    noise = [[rng.uniform(0.9, 1.08) for _ in range(TEXTURE)] for _ in range(TEXTURE)]
    blocks = [[rng.uniform(0.78, 1.12) for _ in range(8)] for _ in range(8)]
    books = [rng.choice("rGBpobt") for _ in range(24)]

    def pixel(u: int, v: int) -> tuple:
        if look.pattern == "bricks":
            row = v // 4
            along = (u + 4 * (row % 2)) % TEXTURE
            if v % 4 == 3 or along % 8 == 7:
                return look.accent
            return scale(look.wall, blocks[row][along // 8])
        if look.pattern == "planks":
            if u % 4 == 3:
                return scale(look.wall, 0.45)
            if v in (2, 13) and u % 4 == 1:
                return look.accent
            return scale(look.wall, blocks[u // 4][0])
        if look.pattern == "plates":
            if u % 8 == 0 or v % 8 == 0:
                return scale(look.wall, 0.5)
            if u % 8 in (2, 6) and v % 8 in (2, 6):
                return look.accent
            return look.wall
        if look.pattern == "frames":
            if 3 <= u <= 12 and 3 <= v <= 11:
                if u in (3, 12) or v in (3, 11):
                    return look.accent
                if v >= 9:
                    return (46, 58, 44)
                if (u, v) in ((6, 6), (9, 6)):
                    return (226, 214, 190)
                return (58, 62, 84)
            return scale(look.wall, 1.15 if u % 4 == 0 else 0.95)
        if look.pattern == "pipes":
            if v == 11 and u % 4 in (1, 2):
                return scale(look.wall, 0.25)
            if v in (0, 15):
                return look.accent
            return scale(look.wall, (0.55, 1.2, 0.95, 0.4)[u % 4])
        # shelves
        if v % 5 == 4 or v == 15:
            return scale(look.accent, 0.7)
        if u in (0, 15):
            return look.wall
        book = PAINT[books[(u // 2 + (v // 5) * 7) % len(books)]]
        if v % 5 == 0 and (u // 2 + v) % 3 == 0:
            return scale(look.wall, 0.4)
        return scale(book, 0.75 if u % 2 else 0.6)

    return [
        [scale(pixel(u, v), noise[u][v]) for v in range(TEXTURE)] for u in range(TEXTURE)
    ]


def door_texture(kind: str) -> list[list[tuple]]:
    """A door: "open" is wood, "sealed" is chained, "back" glows with daylight."""
    def pixel(u: int, v: int) -> tuple:
        arch = v < 2 or (v == 2 and u in (2, 3, 12, 13))
        if u < 2 or u > 13 or arch:
            return (150, 142, 130) if (u + v) % 4 else (112, 106, 98)
        if kind == "back":
            glow = 1 - abs(u - 7.5) / 12
            return scale((214, 226, 240), glow) if u not in (7, 8) else (90, 96, 104)
        if kind == "sealed":
            if (u - v) in (0, 1) or (u + v) in (15, 16):
                return (176, 180, 190) if (u + v) % 3 else (96, 100, 110)
            return (52, 46, 46) if u % 4 else (32, 28, 28)
        if v in (5, 12):
            return (70, 66, 70)
        if (u, v) in ((11, 8), (11, 9), (10, 8)):
            return (246, 214, 96)
        return (158, 98, 48) if u % 4 else (98, 58, 28)

    return [[pixel(u, v) for v in range(TEXTURE)] for u in range(TEXTURE)]
