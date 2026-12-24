"""Tests for the 3D view. A robot plays it, with no real keyboard or window.

Run:  python -m unittest
"""

import math
import random
import re
import threading
import unittest
from collections import deque
from concurrent.futures import Future
from pathlib import Path

import art
import make_sample
import maze
import narrator
import render
from bosses import BOSS_TYPES
from combat import DODGE_STAMINA
from console import Keys
from game import Game
from game3d import Background, World
from gatekeeper import Item, Room
from maze import BACK, DOOR, FLOOR, GATE, SEALED
from savefile import Hero
from test_dungeon import DungeonTest, camera, snapshot


def make_room(name="Room", doors=0, items=0, sealed_doors=0, chests=0, size=10) -> Room:
    return Room(name, tuple(f"door {n}" for n in range(doors)),
                tuple(Item(f"{n}.txt", size, 0) for n in range(items)), sealed_doors, chests)


def path_to(grid, start, goal):
    """The shortest way over floor squares, or None."""
    came_from, queue = {start: None}, deque([start])
    while queue:
        square = queue.popleft()
        if square == goal:
            path = []
            while square:
                path.append(square)
                square = came_from[square]
            return path[::-1]
        for step_x, step_y in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            following = (square[0] + step_x, square[1] + step_y)
            if following not in came_from and grid[following[1]][following[0]] == FLOOR:
                came_from[following] = square
                queue.append(following)
    return None


def letters_in(line: str) -> str:
    return re.sub(r"\x1b\[[\d;]*m", "", line)


class MazeTests(unittest.TestCase):
    def rooms(self):
        rng = random.Random(1)
        yield make_room()
        yield make_room(doors=300, items=3000, sealed_doors=5, chests=50)
        for n in range(150):
            yield make_room(f"room {n}", rng.randint(0, 30), rng.randint(0, 60),
                            rng.randint(0, 4), rng.randint(0, 10))

    def test_everything_can_be_reached(self):
        for number, room in enumerate(self.rooms()):
            with self.subTest(room.name, number=number):
                plan = maze.build(room, guarded=number % 2 == 0, entrance=number % 3 == 0)
                kinds = [door.kind for door in plan.doors.values()]
                self.assertEqual(kinds.count(SEALED), room.sealed_doors)
                self.assertEqual({d.name for d in plan.doors.values() if d.kind == DOOR},
                                 set(room.doors))
                x, y, _ = plan.entry()
                start = (int(x), int(y))
                for door in plan.doors.values():
                    self.assertIsNotNone(path_to(plan.grid, start, door.front))
                for thing in plan.things:
                    self.assertIsNotNone(path_to(plan.grid, start, (int(thing.x), int(thing.y))))
                spots = [(int(t.x), int(t.y)) for t in plan.things]
                self.assertEqual(len(spots), len(set(spots)))

    def test_nothing_is_lost_silently(self):
        plan = maze.build(make_room(items=100), False, False)
        self.assertEqual(len([t for t in plan.things if t.item]), maze.MAX_ITEMS)
        self.assertEqual(plan.items_left_out, 100 - maze.MAX_ITEMS)

    def test_the_same_room_gives_the_same_plan(self):
        room = make_room(doors=5, items=20)
        self.assertEqual(maze.build(room, True, False), maze.build(room, True, False))

    def test_the_way_back_only_exists_past_the_entrance(self):
        for entrance, kind in ((True, GATE), (False, BACK)):
            doors = maze.build(make_room(), False, entrance).doors.values()
            self.assertEqual([door.kind for door in doors], [kind])


class PictureTests(unittest.TestCase):
    def test_all_art_exists_and_is_straight(self):
        needed = set(narrator.ITEM_LINES) | set(BOSS_TYPES) | {"chest", "ember", "ember 2"}
        self.assertLessEqual(needed, set(art.SPRITES))
        self.assertEqual(set(art.LOOKS), set(narrator.SCENES))
        for name, drawing in art.SPRITES.items():
            rows = [row.strip() for row in drawing.strip().splitlines()]
            with self.subTest(name):
                self.assertEqual(len({len(row) for row in rows}), 1)
                self.assertLessEqual(set("".join(rows)), set(art.PAINT) | {"."})

    def test_every_view_has_the_right_size(self):
        rng = random.Random(2)
        for theme, look in art.LOOKS.items():
            plan = maze.build(make_room(theme, 6, 20, 1, 1), True, False)
            sprites = [render.Sprite("tome", t.x, t.y, 0.4) for t in plan.things]
            for _ in range(8):
                width, height = rng.randint(80, 200), 2 * rng.randint(17, 50)
                x, y, _ = plan.entry()
                angle = rng.choice([0, math.pi / 2, math.pi, rng.uniform(-9, 9)])
                rows, _ = render.draw_world(width, height, plan, look, x, y, angle, sprites)
                lines = render.to_lines(rows, [render.Text(1, -3, "too far left"),
                                               render.Text(2, width - 2, "too far right")])
                self.assertEqual(len(lines), height // 2)
                self.assertEqual({len(letters_in(line)) for line in lines}, {width})

    def test_strange_letters_cannot_bend_the_picture(self):
        for text in ("日本語", "😀.png", "a\u202eb", "e\u0301", "tab\there", "\x1b[31m", "Училище"):
            with self.subTest(text):
                shown = render.plain(text)
                self.assertTrue(shown.isprintable())
                self.assertNotIn("\x1b", shown)
        self.assertEqual(render.plain("Училище"), "Училище")
        self.assertEqual(render.plain("日a"), "?a")


class KeyTests(unittest.TestCase):
    def test_holding_and_letting_go(self):
        keys = Keys()
        self.assertEqual(keys.feed([("w", True)], 1.0), ["w"])
        self.assertEqual(keys.feed([("w", True), ("w", True)], 1.5), [])  # Windows repeats it
        self.assertIn("w", keys.held)
        keys.feed([("w", False)], 2.0)
        self.assertIn("w", keys.held)  # a very short tap still counts for a moment
        keys.feed([], 2.5)
        self.assertNotIn("w", keys.held)
        self.assertEqual(keys.feed([("w", True)], 3.0), ["w"])

    def test_fast_double_taps_both_count(self):
        keys = Keys()
        tap = [("esc", True), ("esc", False)]
        self.assertEqual(keys.feed(tap, 1.0), ["esc"])
        self.assertEqual(keys.feed(tap, 1.05), ["esc"])
        self.assertEqual(keys.feed(tap + tap, 1.1), ["esc", "esc"])

    def test_switching_windows_lets_go_of_everything(self):
        keys = Keys()
        keys.feed([("w", True), ("a", True)], 1.0)
        keys.feed([("lost focus", True)], 1.1)
        self.assertEqual(keys.held, {})


class BackgroundTests(unittest.TestCase):
    def test_work_is_done_cancelled_or_reported(self):
        background, gate = Background(workers=1), threading.Event()
        blocker = background.later(gate.wait, 5)
        unwanted = background.later(self.fail, "this should never run")
        broken = background.later(lambda: 1 / 0)
        good = background.later(lambda a, b: a + b, 2, 3)
        self.assertTrue(unwanted.cancel())
        gate.set()
        self.assertEqual(good.result(5), 5)
        self.assertTrue(blocker.result(5))
        with self.assertRaises(ZeroDivisionError):
            broken.result(5)


class Robot:
    """Plays the 3D game by holding keys, like a person would."""

    def __init__(self, game, later=None):
        self.time = 100.0
        self.world = World(game, later or self.at_once, self.time)
        self.seen = []

    @staticmethod
    def at_once(work, *args) -> Future:
        future = Future()
        future.set_result(work(*args))
        return future

    def wait(self, seconds: float, *held: str) -> None:
        for _ in range(max(1, round(seconds * 30))):
            self.time += 1 / 30
            self.world.tick(set(held), self.time)

    def press(self, key: str) -> None:
        self.world.press(key)
        self.wait(0.05)
        self.look()

    def look(self) -> str:
        screen = "\n".join(letters_in(line) for line in self.world.draw(100, 30))
        self.seen.append(screen)
        return screen

    def turn_to(self, x: float, y: float) -> None:
        self.world.angle = math.atan2(y - self.world.y, x - self.world.x)

    def walk_to(self, square: tuple[int, int]) -> None:
        world = self.world
        for x, y in path_to(world.plan.grid, (int(world.x), int(world.y)), square):
            for _ in range(60):
                if math.hypot(x + 0.5 - world.x, y + 0.5 - world.y) < 0.15:
                    break
                self.turn_to(x + 0.5, y + 0.5)
                self.wait(1 / 30, "w")
            else:
                raise AssertionError(f"stuck on the way to {square} in {world.room.name}")

    def use_door(self, name: str = "", kind: int = DOOR) -> None:
        square, door = next((s, d) for s, d in self.world.plan.doors.items()
                            if d.kind == kind and d.name == name)
        self.walk_to(door.front)
        self.turn_to(square[0] + 0.5, square[1] + 0.5)
        assert self.world.in_front() == door, f"cannot use {door}"
        self.press("e")

    def approach(self, thing) -> None:
        """Stand next to something, on any side that works, and look at it."""
        world, square = self.world, (int(thing.x), int(thing.y))
        for step_x, step_y in ((0, 1), (1, 0), (-1, 0), (0, -1)):
            spot = (square[0] + step_x, square[1] + step_y)
            if world.plan.grid[spot[1]][spot[0]] == FLOOR:
                self.walk_to(spot)
                self.turn_to(thing.x, thing.y)
                if world.in_front() == thing:
                    return
        raise AssertionError(f"cannot get at {thing}")

    def fight(self) -> None:
        world = self.world
        world.face_boss()
        world.press("e")
        self.wait(0.1)
        while world.mode == "fight":
            fight = world.game.fight
            can_dodge = fight.stamina >= DODGE_STAMINA
            danger = fight.move and (fight.move.kind == "quick" or fight.falling)
            can_hit = fight.stamina >= fight.weapon.stamina
            self.press("d" if danger and can_dodge else "s" if can_hit and not danger else "w")
        self.wait(3)

    def explore(self) -> None:
        world = self.world
        self.look()
        if world.boss:
            self.fight()
        for thing in list(world.things()):
            if thing.kind not in ("boss", "ember"):
                self.approach(thing)
                self.press("e")
                self.press("g")
        for name in world.room.doors:
            room = world.room.name
            self.use_door(name)
            assert world.room.name == name, f"could not enter {name}"
            self.explore()
            self.use_door(kind=BACK)
            assert world.room.name == room


class WorldTests(DungeonTest):
    def setUp(self):
        super().setUp()
        random.seed(5)  # the same luck in every run
        self.game = Game(self.gate, narrator, Hero(level=20))
        self.robot = Robot(self.game)
        self.world = self.robot.world

    def test_a_full_tour_opens_changes_and_reveals_nothing(self):
        before = snapshot(self.root)
        camera["caught"].clear()
        camera["watching"] = str(self.root).lower()
        try:
            self.robot.explore()
        finally:
            camera["watching"] = None
        self.assertEqual(camera["caught"], [])
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(len(self.game.hero.beaten), 2)
        self.assertEqual(self.game.here, self.root)

        seen = "\n".join(self.robot.seen)
        self.assertIn("essay_final_FINAL_v7.docx", seen)
        bait = [Path(name).name for name in make_sample.HIDDEN + make_sample.SEALED]
        for name in bait + ["My Secrets", make_sample.ESCAPE_TUNNEL, make_sample.OUTSIDE_FILE]:
            with self.subTest(name):
                self.assertNotIn(name, seen)

    def test_you_cannot_walk_through_walls(self):
        rng = random.Random(3)
        for _ in range(400):
            keys = rng.sample(["w", "a", "s", "d", "left", "right"], 2)
            self.robot.wait(0.3, *keys)
            self.assertEqual(self.world.plan.grid[int(self.world.y)][int(self.world.x)], FLOOR)

    def test_sealed_doors_and_the_gate_stay_shut(self):
        self.robot.use_door(kind=SEALED)
        self.assertIn("Chained shut", self.world.message)
        self.robot.use_door(kind=GATE)
        self.assertIn("welded shut", self.world.message)
        self.robot.press("b")
        self.assertEqual(self.game.here, self.root)

    def test_you_come_back_out_of_the_same_door(self):
        self.robot.use_door("School")
        self.robot.press("b")
        door = next(d for d in self.world.plan.doors.values() if d.name == "School")
        self.assertEqual((int(self.world.x), int(self.world.y)), door.front)

    def test_loot_is_guarded_until_the_boss_is_dead(self):
        self.robot.use_door("Downloads")
        sword = next(t for t in self.world.things() if t.kind == "artifact")
        self.robot.approach(sword)
        self.robot.press("g")
        self.assertIn("standing on it", self.world.message)
        self.robot.fight()
        self.assertIsNone(self.world.boss)
        self.robot.approach(sword)
        self.robot.press("g")
        self.assertEqual(self.game.hero.weapon, "artifact")

    def test_dying_wakes_you_at_the_entrance(self):
        self.robot.use_door("Downloads")
        self.world.face_boss()
        self.robot.press("f")
        self.game.fight.health = 1
        while self.world.mode == "fight":
            self.world.press("w")
        self.assertIn("Y O U   D I E D", self.robot.look())
        self.robot.wait(3)
        self.assertEqual((self.world.room.name, self.world.mode), (self.root.name, "walk"))
        self.assertIn("wake at the entrance", self.world.message)

    def test_fleeing(self):
        self.robot.use_door("Downloads")
        self.world.face_boss()
        self.robot.press("e")
        self.robot.press("tab")
        self.assertIn("Dodge now", self.world.message)
        self.robot.press("x")
        self.assertEqual((self.world.mode, self.game.fight), ("walk", None))
        self.assertIsNotNone(self.world.boss)

    def test_walking_goes_on_while_claude_thinks(self):
        slow = []

        def later(work, *args):
            slow.append(Future())
            return slow[-1]

        robot = Robot(Game(self.gate, narrator), later)
        self.assertIn("choosing its words", robot.look())
        start = robot.world.y
        robot.wait(0.5, "w")
        self.assertLess(robot.world.y, start)
        slow[0].set_result("At last, words.")
        robot.wait(0.1)
        self.assertIn("At last, words.", robot.look())

        # Words for a room you already left must not appear in the next one.
        robot.use_door("School")
        slow[1].set_running_or_notify_cancel()  # Claude has already started on this one
        robot.press("b")
        slow[1].set_result("Old words about the school.")
        robot.wait(0.1)
        self.assertNotIn("Old words", robot.look())

        # And if Claude had not started yet, it is not asked at all.
        robot.use_door("School")
        robot.press("b")
        self.assertTrue(slow[3].cancelled())

    def test_the_boss_waits_for_its_lines(self):
        slow = []

        def later(work, *args):
            slow.append((Future(), work, args))
            return slow[-1][0]

        robot = Robot(Game(self.gate, narrator), later)
        robot.use_door("Downloads")
        robot.world.face_boss()
        robot.press("e")
        self.assertEqual(robot.world.mode, "wait")
        self.assertIn("choosing its words", robot.look())
        future, work, args = slow[-1]
        future.set_result(work(*args))
        robot.wait(0.1)
        self.assertEqual(robot.world.mode, "fight")
        self.assertIn("Skrag", robot.look())

    def test_messages_from_the_start_are_shown(self):
        self.world.note("Claude is told the names.", 8)
        self.robot.wait(1)
        self.assertIn("Claude is told the names.", self.robot.look())
        self.robot.wait(9)
        self.assertNotIn("Claude is told the names.", self.robot.look())

    def test_folders_that_vanish_do_not_crash(self):
        outer = self.root / "New folder (2)" / "outer"
        (outer / "inner").mkdir(parents=True)
        self.robot.use_door("New folder (2)")
        self.robot.use_door("outer")
        self.robot.use_door("inner")
        (outer / "inner").rmdir()
        outer.rmdir()
        self.robot.press("b")
        self.assertEqual(self.world.room.name, "New folder (2)")
        self.robot.use_door("outer") if "outer" in self.world.room.doors else None
        self.assertEqual(self.world.room.name, "New folder (2)")

    def test_a_door_to_a_deleted_folder(self):
        doomed = self.root / "New folder (2)" / "doomed"
        doomed.mkdir()
        self.robot.use_door("New folder (2)")
        doomed.rmdir()
        self.robot.use_door("doomed")
        self.assertEqual(self.world.room.name, "New folder (2)")
        self.assertTrue(self.world.message)

    def test_levelling_at_the_fire(self):
        self.game.hero.runes = 5000
        self.robot.approach(next(t for t in self.world.things() if t.kind == "ember"))
        self.robot.press("e")
        self.assertEqual(self.game.hero.level, 21)

    def test_leaving_takes_two_presses(self):
        self.robot.press("esc")
        self.assertTrue(self.game.playing)
        self.robot.press("h")
        self.robot.press("esc")
        self.assertTrue(self.game.playing)
        self.robot.press("esc")
        self.assertFalse(self.game.playing)

    def test_every_window_size_is_filled_exactly(self):
        for width, height in ((80, 24), (120, 30), (237, 63), (40, 10), (79, 24), (1, 1)):
            with self.subTest(width=width, height=height):
                lines = self.world.draw(width, height)
                self.assertEqual(len(lines), height)
                self.assertEqual({len(letters_in(line)) for line in lines}, {width})


if __name__ == "__main__":
    unittest.main()
