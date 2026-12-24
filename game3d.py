"""The 3D way to play. The rules, the files and the safety all live in Game.

World knows nothing about the real keyboard or screen: it is told which keys are
down, and returns lines of text. That is what lets the tests play it.
"""

import math
import queue
import textwrap
import threading
import time
from concurrent.futures import Future

import art
import maze
import narrator
from bosses import boss_for
from combat import MAX_STAMINA
from gatekeeper import Forbidden
from maze import BACK, DOOR, FLOOR, GATE, SEALED, Thing
from render import Sprite, Text, cast, draw_world, letters, plain, shorten, to_lines

FPS = 30
WALK_SPEED = 3.6  # squares a second
TURN_SPEED = 2.3  # radians a second
BODY = 0.22  # how close you can get to a wall
BOSS_BODY = 0.8
REACH = 2.0
BOSS_REACH = 4.0
SMALLEST = (80, 24)
PANEL = 7  # rows of text under the view

HEIGHTS = {"artifact": 0.75, "ember": 0.6, "chest": 0.42, "husk": 0.28, "scroll": 0.28}

WHITE, GREY, GOLD = (238, 234, 224), (150, 144, 150), (242, 208, 88)
RED, GREEN, BLUE = (224, 66, 58), (112, 190, 92), (120, 180, 232)
BACKGROUND = (14, 11, 16)

MAP_COLOURS = {
    maze.FLOOR: 0x2A2630, maze.WALL: 0x6A6470, maze.PILLAR: 0x6A6470, DOOR: 0xD08838,
    SEALED: 0x50506A, BACK: 0xD8E4F0, GATE: 0x50506A,
}

WALK_KEYS = "WASD/arrows move   E use   G equip   B back   M map   Tab hero   H help   Esc quit"
FIGHT_KEYS = "[S]trike  [D]odge  [H]eal  [C]ast  [W]ait  [X] flee    Tab how to survive"

HELP = """\
W/S or up/down walk, A/D sidestep, left/right arrows turn.
E opens the door or studies the loot in front of you. G equips loot.
E or F next to a boss starts the fight. B goes back a room.
At the entrance, E at the fire (or L) spends runes on a new level.
Nothing you do here can change your real files."""

FIGHT_HELP = """\
Read the warning in yellow before you choose:
Something moves fast? Dodge now.
Something is building up? Hit now, then dodge when it comes down.
It holds still and waits? Do not dodge or drink. Hit it."""


class World:
    def __init__(self, game, later, now: float = 0.0):
        self.game = game
        self.later = later  # runs slow work (asking Claude) without freezing the game
        self.jobs = []
        self.boss_words = None
        self.now = now
        self.mode = "walk"  # or "wait", "fight", "banner"
        self.message = ""
        self.message_number = 0
        self.notes: list[tuple[float, str]] = []  # (when it disappears, text)
        self.banner = None
        self.show_map = True
        self.leaving = False  # True after the first press of Esc
        self.hurt_until = self.boss_hurt_until = 0.0
        self.changed = True
        self.enter_room(game.gate.look(game.here))

    # ---- rooms ----

    def enter_room(self, room, came_from: str = "") -> None:
        self.room = room
        self.theme = narrator.pick_theme(room)
        self.look = art.LOOKS[self.theme]
        self.boss = self.game.boss_here(room, self.game.here)
        self.plan = maze.build(room, boss_for(room) is not None, len(self.game.trail) == 1)
        self.x, self.y, self.angle = self.plan.entry(came_from)
        self.mode = "walk"
        # Do not bother Claude about a room you already left.
        for job, _ in self.jobs:
            job.cancel()
        self.jobs.clear()
        if self.boss_words:
            self.boss_words.cancel()
        for line in self.game.arrive().split("\n"):
            self.note(line)
        if self.plan.items_left_out:
            self.note(f"{self.plan.items_left_out} more items are buried here. "
                      "Only the biggest are on the floor.")

        def describe(words):
            warning = f"\nThe {self.boss.title} guards this loot." if self.boss else ""
            return words + warning

        self.say_later(describe, self.game.voice.describe_room, room)
        # Asked for now, so the boss knows its lines by the time you reach it.
        self.boss_words = self.boss and self.later(
            self.game.voice.describe_boss, self.boss, room, self.game.room_code())

    def go_through(self, door) -> None:
        if door.kind == SEALED:
            self.say("Chained shut. Its name looked private, or it leads out of the dungeon. "
                     "Either way, no.")
        elif door.kind == GATE:
            self.say("The gate behind you is welded shut. Your dungeon begins here.")
        elif door.kind == BACK:
            self.go_back()
        else:
            try:
                self.enter_room(self.game.enter(door.name))
            except (Forbidden, OSError) as problem:
                self.say(self.game.refusal(problem))

    def go_back(self) -> None:
        if len(self.game.trail) == 1:
            self.say("The gate behind you is welded shut. Your dungeon begins here.")
            return
        while len(self.game.trail) > 1:
            came_from = self.game.here.name
            try:
                self.enter_room(self.game.leave(), came_from)
                return
            except OSError as problem:  # that folder is gone too, so keep walking back
                self.note(self.game.refusal(problem))
        self.game.quit()

    # ---- words ----

    def say(self, text: str) -> None:
        self.message = text
        self.message_number += 1
        self.changed = True

    def say_later(self, finish, work, *args) -> None:
        """Show text once slow work is done, unless something else was said since."""
        self.say("...")
        number = self.message_number

        def done(result):
            if self.message_number == number:
                self.say(finish(result))

        self.jobs.append((self.later(work, *args), done))

    def note(self, text: str, seconds: float = 5.0) -> None:
        """A short message at the top. Also called by the thread that asks Claude."""
        if text.strip():
            self.notes.append((self.now + seconds, text.strip()))
            self.changed = True

    # ---- what is in front of you ----

    def in_front(self):
        """The door or thing you are looking at and close enough to use, or None."""
        ahead_x, ahead_y = math.cos(self.angle), math.sin(self.angle)
        wall, square_x, square_y, _ = cast(self.plan.grid, self.x, self.y, ahead_x, ahead_y)
        best, best_score = None, math.inf
        for thing in self.things():
            away_x, away_y = thing.x - self.x, thing.y - self.y
            forward = away_x * ahead_x + away_y * ahead_y
            sideways = abs(away_y * ahead_x - away_x * ahead_y)
            distance = math.hypot(away_x, away_y)
            reach, wide = (BOSS_REACH, 0.8) if thing.kind == "boss" else (REACH, 0.45)
            if not 0.1 < forward < reach or sideways > wide:
                continue
            if cast(self.plan.grid, self.x, self.y, away_x, away_y)[0] < 1:
                continue  # there is a pillar in the way
            score = distance + sideways * 2
            if score < best_score:
                best, best_score = thing, score
        door = self.plan.doors.get((square_x, square_y))
        if door and wall < REACH and wall < best_score:
            return door
        return best

    def things(self) -> list[Thing]:
        return [thing for thing in self.plan.things if thing.kind != "boss" or self.boss]

    # ---- keys ----

    def press(self, key: str) -> None:
        self.changed = True
        if key != "esc":
            self.leaving = False
        if self.mode == "banner":
            return
        if key == "esc":
            if self.leaving:
                self.game.quit()
            self.leaving = True
            self.note("Press Esc again to leave the dungeon.", 3)
        elif self.mode == "fight":
            self.press_in_fight(key)
        elif self.mode == "walk":
            self.press_while_walking(key)

    def press_while_walking(self, key: str) -> None:
        target = self.in_front()
        is_thing = isinstance(target, Thing)
        if key in ("e", "enter", "space", "f"):
            if target is None:
                self.say("You poke the darkness. It pokes back.")
            elif not is_thing:
                self.go_through(target)
            elif target.kind == "boss":
                self.start_fight()
            elif target.kind == "ember":
                self.say(self.game.level_up())
            elif target.kind == "chest":
                self.say("The chest is chained shut. Its name looked private, so the game will "
                         "not open it or tell you more.")
            else:
                item = target.item
                self.say_later(lambda words: self.game.item_text(item, words),
                               self.game.voice.describe_item, item)
        elif key == "g":
            if is_thing and target.item:
                self.say(self.game.equip_item(target.item, self.boss))
            else:
                self.say("Equip what? Stand in front of some loot.")
        elif key == "b":
            self.go_back()
        elif key == "l":
            self.say(self.game.level_up())
        elif key == "m":
            self.show_map = not self.show_map
        elif key == "tab":
            self.say(self.game.status())
        elif key == "h":
            self.say(HELP)

    # ---- fighting ----

    def start_fight(self) -> None:
        boss = self.boss
        self.mode = "wait"
        self.say(f"The {boss.title} has noticed you...\n{FIGHT_HELP}")

        def ready(voice):
            self.game.begin_fight(boss, voice)
            self.mode = "fight"
            self.face_boss()
            self.say(f'{voice.name}\n"{voice.intro}"')

        self.jobs.append((self.boss_words, ready))

    def face_boss(self) -> None:
        """Stand a fair distance in front of the boss, looking at it."""
        boss = next(thing for thing in self.plan.things if thing.kind == "boss")
        self.x, self.y, self.angle = boss.x, boss.y + 2.3, maze.NORTH

    def press_in_fight(self, key: str) -> None:
        if key == "tab":
            self.say(FIGHT_HELP)
            return
        if key == "x":
            self.say(self.game.flee())
            self.mode = "walk"
            return
        if key not in "sdhcw":
            return
        fight = self.game.fight
        health, boss_health = fight.health, fight.boss_health
        story = self.game.fight_act(key)
        banners = ("", "F O L D E R   F E L L E D", "Y O U   D I E D")
        self.say("\n".join(line for line in story.split("\n") if line not in banners))
        if fight.health < health:
            self.hurt_until = self.now + 0.25
        if fight.boss_health < boss_health:
            self.boss_hurt_until = self.now + 0.15
        if fight.won:
            self.show_banner("F O L D E R   F E L L E D", GOLD, self.after_win)
        elif fight.lost:
            self.show_banner("Y O U   D I E D", RED, self.after_death)

    def show_banner(self, text: str, colour: tuple, after) -> None:
        self.mode = "banner"
        self.banner = (text, colour, self.now + 2.6, after)

    def after_win(self) -> None:
        self.boss = None

    def after_death(self) -> None:
        last_words = self.message
        self.enter_room(self.game.gate.look(self.game.here))
        self.say(last_words)

    # ---- time passing ----

    def tick(self, held, now: float) -> None:
        passed = min(0.1, now - self.now)
        self.now = now
        if self.mode == "walk":
            self.move(held, passed)

        for job in [job for job in self.jobs if job[0].done()]:
            self.jobs.remove(job)
            job[1](job[0].result())

        if self.banner and now >= self.banner[2]:
            after, self.banner = self.banner[3], None
            self.mode = "walk"
            after()
            self.changed = True
        for note in list(self.notes):  # the other thread may be adding one right now
            if note[0] <= now:
                self.notes.remove(note)
                self.changed = True
        # Fires flicker and bosses breathe, so the picture is not always still.
        if self.mode != "walk" or self.jobs or int(now * 6) != int((now - passed) * 6):
            self.changed = True

    def move(self, held, passed: float) -> None:
        def pushed(*keys):
            return any(key in held for key in keys)

        turn = pushed("right") - pushed("left")
        forward = pushed("w", "up") - pushed("s", "down")
        sideways = pushed("d") - pushed("a")
        if not (turn or forward or sideways):
            return
        self.changed = True
        self.angle += turn * TURN_SPEED * passed
        ahead_x, ahead_y = math.cos(self.angle), math.sin(self.angle)
        step = WALK_SPEED * passed / (math.hypot(forward, sideways) or 1)
        move_x = (ahead_x * forward - ahead_y * sideways) * step
        move_y = (ahead_y * forward + ahead_x * sideways) * step
        # One direction at a time, so you slide along a wall instead of sticking to it.
        if self.is_free(self.x + move_x, self.y):
            self.x += move_x
        if self.is_free(self.x, self.y + move_y):
            self.y += move_y

    def is_free(self, x: float, y: float) -> bool:
        for corner_x in (x - BODY, x + BODY):
            for corner_y in (y - BODY, y + BODY):
                if self.plan.grid[int(corner_y)][int(corner_x)] != FLOOR:
                    return False
        for thing in self.things():
            if thing.kind == "boss":
                before = math.hypot(thing.x - self.x, thing.y - self.y)
                after = math.hypot(thing.x - x, thing.y - y)
                return after > BOSS_BODY or after > before
        return True

    # ---- drawing ----

    def draw(self, width: int, height: int) -> list[str]:
        if width < SMALLEST[0] or height < SMALLEST[1]:
            text = f"Make this window bigger: {SMALLEST[0]} x {SMALLEST[1]}, now {width} x {height}"
            return [letters(GOLD, BACKGROUND) + shorten(text, width).ljust(width)] + [
                letters(GOLD, BACKGROUND) + " " * width for _ in range(height - 1)]

        view = height - PANEL
        rows, doors = draw_world(width, view * 2, self.plan, self.look,
                                 self.x, self.y, self.angle, self.sprites())
        if self.show_map and self.mode == "walk":
            self.draw_map(rows, width)
        texts = self.door_names(doors, width, view) + self.top_line(width)
        texts += self.fight_texts(width, view) if self.game.fight else self.prompt(width, view)
        for index, (_, text) in enumerate(self.notes[-3:]):
            text = f" {shorten(text, width - 4)} "
            texts.append(Text(2 + index, (width - len(text)) // 2, text, GOLD))
        if self.banner:
            text, colour = self.banner[:2]
            for row in (-1, 0, 1):
                line = (text if row == 0 else "").center(width)
                texts.append(Text(view // 2 + row, 0, line, colour, (6, 4, 6)))
        return to_lines(rows, texts, red=self.now < self.hurt_until) + self.panel(width)

    def sprites(self) -> list[Sprite]:
        beat = int(self.now * 6) % 2
        sprites = []
        for thing in self.things():
            if thing.kind == "boss":
                sprites.append(self.boss_sprite(thing))
            else:
                picture = "ember 2" if thing.kind == "ember" and beat else thing.kind
                sprites.append(Sprite(picture, thing.x, thing.y, HEIGHTS.get(thing.kind, 0.36),
                                      glows=thing.kind == "ember"))
        return sprites

    def boss_sprite(self, thing: Thing) -> Sprite:
        """The boss moves the way its next attack does, if you know what to look for."""
        near, height, lift = 0.0, 0.95, 0.02 + 0.02 * math.sin(self.now * 3)
        fight = self.game.fight
        if fight:
            if fight.move is None:
                height, lift = 0.8, 0.0  # slumped over, wide open
            elif fight.falling:
                near, height = 0.6, 1.05
            elif fight.move.kind == "slow":
                lift += 0.1
            elif fight.move.kind == "quick":
                near = 0.45
            else:
                lift = 0.0  # a trap: perfectly still
        return Sprite(self.theme, thing.x, thing.y + near, height, lift,
                      white=self.now < self.boss_hurt_until)

    def door_names(self, doors, width: int, view: int) -> list[Text]:
        texts, used = [], []
        # Nearest first: a name is left out if it would cover the name of a nearer door.
        for square, (first, last, size) in sorted(doors.items(), key=lambda d: -d[1][2]):
            door = self.plan.doors[square]
            wide = last - first + 1
            if door.kind not in (DOOR, BACK) or wide < 3:
                continue
            name = self.game.here.parent.name if door.kind == BACK else door.name
            name = f" {shorten(plain(name), max(wide, 16) - 2)} "
            row = max(2, (view * 2 - size) // 4 + size // 24)
            start = max(0, min(width - len(name), (first + last + 1 - len(name)) // 2))
            cells = {(row, column) for column in range(start - 1, start + len(name) + 1)}
            if not any(cells & others for others in used):
                used.append(cells)
                texts.append(Text(row, start, name))
        return texts

    def top_line(self, width: int) -> list[Text]:
        hero = self.game.hero
        right = f" level {hero.level}   {hero.runes} runes "
        left = f" {shorten(plain(self.room.name), width - len(right) - 26)}  ~ {self.theme} ~ "
        return [Text(0, 0, left, GOLD), Text(0, width - len(right), right, GOLD)]

    def prompt(self, width: int, view: int) -> list[Text]:
        if self.mode == "wait":
            text = " The dungeon is choosing its words" + ("." * (int(self.now * 3) % 4)).ljust(4)
            return [Text(view - 2, (width - len(text)) // 2, text, GOLD)]
        if self.mode != "walk":
            return []
        target = self.in_front()
        if target is None:
            return []
        if isinstance(target, Thing):
            text = {
                "boss": f"[E] fight the {self.boss.title if self.boss else ''}",
                "ember": f"[E] level up ({self.game.hero.level_cost} runes)",
                "chest": "a sealed chest",
            }.get(target.kind)
            if text is None:
                size = narrator.size_text(target.item.size)
                name = shorten(plain(target.item.name), width - 50)
                text = f"{name}  ({target.kind}, {size})   [E] inspect  [G] equip"
        else:
            text = {
                DOOR: f"[E] enter {shorten(plain(target.name), width - 20)}",
                BACK: "[E] go back",
                SEALED: "a sealed door",
                GATE: "the welded gate",
            }[target.kind]
        text = f" {text} "
        return [Text(view - 2, (width - len(text)) // 2, text, WHITE)]

    def fight_texts(self, width: int, view: int) -> list[Text]:
        fight = self.game.fight

        def bar(value, most, size):
            full = -(-value * size // most)  # rounds up: 1 health left is not dead
            return "█" * full + "░" * (size - full)

        size = min(60, width - 20)
        left = (width - size) // 2
        name = shorten(plain(self.game.boss_voice.name), size)
        warning = f" {fight.warning} "
        breath = "●" * fight.stamina + "○" * (MAX_STAMINA - fight.stamina)
        return [
            Text(2, 2, f" {bar(fight.health, fight.max_health, 20)} {fight.health} ", GREEN),
            Text(3, 2, f" {breath} stamina ", GOLD),
            Text(4, 2, f" {fight.flasks} flasks  {fight.spells} spells ", BLUE),
            Text(view - 5, left, name, WHITE),
            Text(view - 4, left, bar(fight.boss_health, fight.boss.health, size), RED),
            Text(view - 2, (width - len(warning)) // 2, warning, GOLD),
        ]

    def draw_map(self, rows, width: int) -> None:
        """A small map in the corner, one pixel per square."""
        plan = self.plan
        me_x, me_y = int(self.x), int(self.y)
        dots = {(int(t.x), int(t.y)): 0xE0423A if t.kind == "boss" else 0xE8A030
                if t.kind == "ember" else 0x78B4E8 for t in self.things()}
        dots[int(self.x + 1.2 * math.cos(self.angle)),
             int(self.y + 1.2 * math.sin(self.angle))] = 0x9A9AA0
        dots[me_x, me_y] = 0xFFFFFF
        tall = min(plan.height, 24, len(rows) - 6)
        first = max(0, min(plan.height - tall, me_y - tall // 2))
        left = width - plan.width - 2
        for row in range(tall):
            for column in range(plan.width):
                spot = (column, first + row)
                colour = MAP_COLOURS[plan.grid[first + row][column]]
                rows[4 + row][left + column] = dots.get(spot, colour)

    def panel(self, width: int) -> list[str]:
        lines = []
        for paragraph in self.message.split("\n"):
            lines += textwrap.wrap(plain(paragraph), min(width - 4, 110)) or [""]
        if self.message == "..." and self.jobs:
            lines = ["The dungeon is choosing its words" + "." * (int(self.now * 3) % 4)]
        room = PANEL - 2
        if len(lines) > room:
            lines = lines[:room - 1] + [shorten(lines[room - 1], width - 6) + " …"]
        lines += [""] * (room - len(lines))
        keys = FIGHT_KEYS if self.mode == "fight" else WALK_KEYS
        shown = [("─" * width, (70, 62, 74))]
        shown += [(f"  {line}", WHITE) for line in lines]
        shown += [(f"  {keys}", GREY)]
        return [letters(colour, BACKGROUND) + text[:width].ljust(width) for text, colour in shown]


class Background:
    """Does slow work on other threads, a few things at a time, oldest first.

    The threads are "daemons": they never keep the program open after you quit.
    """

    def __init__(self, workers: int = 2):
        self.waiting = queue.SimpleQueue()
        for _ in range(workers):
            threading.Thread(target=self._run, daemon=True).start()

    def later(self, work, *args) -> Future:
        future = Future()
        self.waiting.put((future, work, args))
        return future

    def _run(self) -> None:
        while True:
            future, work, args = self.waiting.get()
            if not future.set_running_or_notify_cancel():
                continue  # nobody wants the answer any more
            try:
                future.set_result(work(*args))
            except Exception as problem:
                future.set_exception(problem)


def play(game, listen) -> None:
    """Run until the player leaves. `listen` is told where to send messages."""
    from console import Console, Keys  # only works on Windows, so only loaded when needed

    with Console() as console:
        world = World(game, Background().later, time.perf_counter())
        listen(world.note)
        keys = Keys()
        while game.playing:
            started = time.perf_counter()
            for key in keys.feed(console.events(), started):
                world.press(key)
            world.tick(keys.held, started)
            size = console.size()
            if world.changed or size != console.shown_size:
                world.changed = False
                console.draw(world.draw(*size), size)
            time.sleep(max(0.0, 1 / FPS - (time.perf_counter() - started)))
