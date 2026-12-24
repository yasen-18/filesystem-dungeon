"""Tries to break the safety rules, using a throwaway copy of the sample.

Run:  python -m unittest
"""

import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import make_sample
import narrator
import savefile
import scribe
from bosses import BOSS_TYPES, boss_for
from combat import DODGE_STAMINA, FLASKS, MAX_STAMINA, WEAPONS, Boss, Fight, Move, Voice
from game import Game
from gatekeeper import Forbidden, Gatekeeper, Item, Room, looks_secret
from savefile import Hero

# Python reports things like "a file was opened" to audit hooks. We use one as a
# security camera, switched on only while the game is being played.
CHANGES = ("os.remove", "os.rename", "os.mkdir", "os.rmdir", "os.truncate",
           "os.chmod", "os.utime", "os.link", "os.symlink", "shutil.")
camera = {"watching": None, "caught": []}


def record(event, args):
    folder = camera["watching"]
    if folder is None or not (event == "open" or event.startswith(CHANGES)):
        return
    paths = [os.path.abspath(arg) for arg in args if isinstance(arg, (str, os.PathLike))]
    if any(path.lower().startswith(folder) for path in paths):
        camera["caught"].append((event, args))


sys.addaudithook(record)


def snapshot(folder: Path) -> dict:
    return {
        str(path): (path.lstat().st_size, path.lstat().st_mtime_ns)
        for path in folder.rglob("*")
    }


def explore(game: Game) -> str:
    """Visit every room, fight and use everything, and return all the text shown."""
    text = [game.do("look all")]
    room = game.gate.look(game.here)
    text += [game.do(f"inspect {item.name}") for item in room.items]
    game.hero.level = 50  # strong enough to win by just hitting things
    text.append(game.do("fight"))
    while game.fight:
        text.append(game.do("strike"))
        text.append(game.do("wait") if game.fight else "")
    text += [game.do(f"equip {item.name}") for item in room.items]
    for door in room.doors:
        depth = len(game.trail)
        text.append(game.do(f"go {door}"))
        assert len(game.trail) == depth + 1, f"could not enter {door}"
        text.append(explore(game))
        game.do("back")
    return "\n".join(text)


class DungeonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name).resolve() / "sample"
        make_sample.build(cls.root)

    def setUp(self):
        self.gate = Gatekeeper(self.root)
        self.game = Game(self.gate)
        # A pretend Claude, so tests are free and never send anything.
        self.sent = []
        self.cache_file = Path(self.temp.name) / f"cache of {self.id()}.json"

    def pretend_claude(self, message: str, style: str) -> str:
        self.sent.append(message)
        if style == scribe.BOSS_STYLE:
            return "Test Boss\nHello.\nAngry.\nBye.\nHa."
        return f"Description number {len(self.sent)}."

    def new_scribe(self, ask=None) -> scribe.Scribe:
        return scribe.Scribe(self.cache_file, ask or self.pretend_claude, say=lambda _: None)


class SafetyTests(DungeonTest):
    def bait(self) -> list[str]:
        names = [Path(name).name for name in make_sample.HIDDEN + make_sample.SEALED]
        return names + [make_sample.WINDOWS_HIDDEN, make_sample.ESCAPE_TUNNEL,
                        make_sample.OUTSIDE_FILE, "My Secrets", ".git"]

    def test_cannot_walk_out(self):
        attempts = ("..", "../..", "..\\..", ".", "/", "C:\\", "C:\\Windows",
                    str(self.root.parent), "Downloads/../..", make_sample.ESCAPE_TUNNEL)
        for attempt in attempts:
            with self.subTest(attempt):
                self.game.do(f"go {attempt}")
                self.assertEqual(self.game.here, self.root)
                with self.assertRaises(Forbidden):
                    self.gate.go(self.root, attempt)

    def test_gatekeeper_refuses_to_list_outside_places(self):
        for place in (self.root.parent, self.root / "..", self.root / make_sample.ESCAPE_TUNNEL):
            with self.subTest(place), self.assertRaises(Forbidden):
                self.gate.look(place)

    def test_back_stops_at_the_entrance(self):
        self.game.do("go School")
        for _ in range(5):
            self.game.do("back")
        self.assertEqual(self.game.here, self.root)

    def test_private_names_are_never_shown(self):
        shown = explore(self.game)
        self.assertIn("essay_final_FINAL_v7.docx", shown)  # proves we really explored
        self.assertIn("домашно.docx", shown)
        for name in self.bait():
            with self.subTest(name):
                self.assertNotIn(name, shown)

    def test_private_things_are_counted(self):
        vault = self.gate.look(self.root / "Vault")
        self.assertEqual(vault.sealed_chests, make_sample.VAULT_CHESTS)
        self.assertEqual(vault.items, ())
        self.assertEqual(self.gate.look(self.root).sealed_doors, 2)

    def test_playing_opens_and_changes_nothing(self):
        hero_file = Path(self.temp.name) / "explorer.json"
        self.game = Game(self.gate, self.new_scribe(), Hero(),
                         lambda hero: savefile.save_hero(hero, hero_file))
        before = snapshot(self.root)
        camera["caught"].clear()
        camera["watching"] = str(self.root).lower()
        try:
            explore(self.game)
        finally:
            camera["watching"] = None
        self.assertEqual(camera["caught"], [])
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(len(self.game.hero.beaten), 2)  # proves we really fought
        self.assertTrue(self.cache_file.exists())  # saved, but outside the dungeon
        self.assertTrue(hero_file.exists())

    def test_private_names_are_never_sent_to_claude(self):
        explore(Game(self.gate, self.new_scribe()))
        sent = "\n".join(self.sent)
        self.assertIn("essay_final_FINAL_v7.docx", sent)
        self.assertIn('"boss": "Goblin King"', sent)
        for name in self.bait() + [str(self.root), self.root.parent.name]:
            with self.subTest(name):
                self.assertNotIn(name, sent)

    def test_the_camera_works(self):
        camera["caught"].clear()
        camera["watching"] = str(self.root).lower()
        try:
            open(self.root / "todo.txt", "rb").close()
        finally:
            camera["watching"] = None
        self.assertEqual(len(camera["caught"]), 1)

    def test_private_start_folder_is_refused(self):
        for name in (".git", "My Secrets", "no such folder"):
            with self.subTest(name), self.assertRaises(Forbidden):
                Gatekeeper(self.root / name)

    def test_secret_names(self):
        for name in ("Passwords 2024.xlsx", "api_key.txt", "api-key.txt", "keys2.txt",
                     "prod.env", "server.pem.bak", "id_ed25519.pub", "myKeys.txt",
                     "backup codes.txt", "моите пароли.txt", "2fa.png", "vault.kdbx"):
            with self.subTest(name):
                self.assertTrue(looks_secret(name))
        for name in ("monkey.jpg", "keyboard.png", "turkey.txt", "venv", "compass.png",
                     "spinning.gif", "main.py", "homework.docx"):
            with self.subTest(name):
                self.assertFalse(looks_secret(name))


class GameTests(DungeonTest):
    def theme(self, place: str) -> str:
        return narrator.pick_theme(self.gate.look(self.root / place))

    def test_themes(self):
        expected = {
            "Downloads": "goblin market",
            "Downloads/New folder": "goblin market",  # decided by its files
            "School": "crypt",
            "School/2019": "crypt",                   # decided by old documents
            "School/Училище": "crypt",
            "Projects/my_game": "forge",
            "Pictures": "haunted gallery",
            "Music": "choir of the dead",
            "New folder (2)": "empty cell",
            "Vault": "sealed vault",
        }
        for place, theme in expected.items():
            with self.subTest(place):
                self.assertEqual(self.theme(place), theme)

    def test_item_kinds(self):
        expected = {
            ("movie.mkv", 60 * make_sample.MB): "artifact",
            ("settings.json", 240): "scroll",
            ("huge.json", 5 * make_sample.MB): "tome",
            ("empty.py", 0): "husk",
            ("main.py", 10): "rune",
            ("no_ending", 10): "trinket",
        }
        for (name, size), kind in expected.items():
            with self.subTest(name):
                self.assertEqual(narrator.item_kind(Item(name, size, 0)), kind)

    def test_every_theme_and_kind_has_text(self):
        themes = set(narrator.THEME_WORDS) | set(narrator.THEME_OF_TYPE.values())
        self.assertLessEqual(themes, set(narrator.SCENES))
        self.assertLessEqual(set(narrator.KIND_OF_TYPE.values()), set(narrator.ITEM_LINES))

    def test_part_of_a_name_is_enough(self):
        self.game.do("GO down")
        self.assertEqual(self.game.here, self.root / "Downloads")
        self.assertIn("artifact", self.game.do("inspect movie"))
        self.assertIn("Which one?", self.game.do("inspect setup"))
        self.assertIn("contraption", self.game.do('inspect "setup.exe"'))

    def test_looking_twice_gives_the_same_text(self):
        self.assertEqual(self.game.do("look"), self.game.do("look"))

    def test_odd_commands_do_not_crash(self):
        for line in ("", "   ", "dance", "go", "inspect", "go nowhere", "inspect nothing",
                     "inspect chest", "inspect School", "help", "look all", "go \0"):
            with self.subTest(line):
                self.assertTrue(self.game.do(line))
        self.assertTrue(self.game.playing)
        self.game.do("quit")
        self.assertFalse(self.game.playing)

    def test_long_rooms_are_shortened(self):
        items = tuple(Item(f"{n}.txt", 1, 0) for n in range(100))
        room = Room("big", (), items, 0, 0)
        self.assertIn("85 more", self.game.show(room, self.root))
        self.assertNotIn("more", self.game.show(room, self.root, everything=True))

    def test_deleted_room_does_not_crash(self):
        doomed = self.root / "New folder (2)" / "doomed"
        doomed.mkdir()
        self.game.do("go New folder")
        self.game.do("go doomed")
        os.rmdir(doomed)
        self.assertIn("stone", self.game.do("look"))
        self.game.do("back")
        self.assertEqual(self.game.here, doomed.parent)


class ScribeTests(DungeonTest):
    item = Item("cat.jpg", 2000, 1_700_000_000.0)
    room = Room("Attic", ("Cellar",), (item,), 0, 0)

    def test_the_same_room_is_only_written_once(self):
        first = self.new_scribe().describe_room(self.room)
        again = self.new_scribe().describe_room(self.room)  # like restarting the game
        self.assertEqual(first, again)
        self.assertEqual(len(self.sent), 1)

    def test_any_change_gets_a_new_description(self):
        writer = self.new_scribe()
        writer.describe_room(self.room)
        changed = (
            replace(self.room, items=(replace(self.item, size=2001),)),
            replace(self.room, items=(replace(self.item, modified=1_700_000_001.0),)),
            replace(self.room, items=(replace(self.item, name="dog.jpg"),)),
            replace(self.room, items=()),
            replace(self.room, doors=("Cellar", "Well")),
            replace(self.room, sealed_chests=1),
        )
        for count, room in enumerate(changed, start=2):
            with self.subTest(room):
                writer.describe_room(room)
                self.assertEqual(len(self.sent), count)

    def test_time_passing_changes_nothing(self):
        writer = self.new_scribe()
        with mock.patch("narrator.time.time", return_value=1_700_100_000):
            before = writer.describe_room(self.room), writer.describe_item(self.item)
        with mock.patch("narrator.time.time", return_value=1_790_000_000):
            after = writer.describe_room(self.room), writer.describe_item(self.item)
        self.assertEqual(before, after)

    def test_built_in_text_is_used_when_claude_fails(self):
        calls = []

        def broken(message, style):
            calls.append(message)
            raise scribe.NoAnswer("asleep")

        writer = self.new_scribe(broken)
        for _ in range(4):
            self.assertEqual(writer.describe_room(self.room), narrator.describe_room(self.room))
        self.assertEqual(len(calls), scribe.MAX_FAILURES)  # then it stops asking
        # The backup was not saved, so Claude gets another chance next time.
        self.assertEqual(self.new_scribe().describe_room(self.room), "Description number 1.")

    def test_damaged_cache_is_ignored(self):
        for damage in ("{half a fi", "[]", ""):
            with self.subTest(damage):
                self.cache_file.write_text(damage, encoding="utf-8")
                self.assertIn("Description", self.new_scribe().describe_room(self.room))

    def test_answers_are_cleaned(self):
        writer = self.new_scribe(lambda *_: "  Doom.\n\n\x1b[31mMore doom.\x07 ")
        self.assertEqual(writer.describe_room(self.room), "Doom. [31mMore doom.")
        empty = self.new_scribe(lambda *_: " \n ")
        self.assertEqual(empty.describe_item(self.item), narrator.describe_item(self.item))

    def test_huge_rooms_send_a_short_list(self):
        items = tuple(Item(f"{n}.txt", 1, 0) for n in range(1000))
        self.new_scribe().describe_room(Room("big", (), items, 0, 0))
        facts = json.loads(self.sent[0])
        self.assertEqual(len(facts["files"]), scribe.MAX_NAMES)
        self.assertEqual(facts["file_count"], 1000)
        self.assertEqual(facts["files_not_listed"], 1000 - scribe.MAX_NAMES)

    def test_a_boss_keeps_its_name_when_files_change(self):
        writer = self.new_scribe()
        boss = boss_for(self.gate.look(self.root / "Downloads"))
        voice = writer.describe_boss(boss, self.room, "room-1")
        self.assertEqual(voice, Voice("Test Boss", "Hello.", "Angry.", "Bye.", "Ha."))
        writer.describe_boss(boss, replace(self.room, items=()), "room-1")
        self.assertEqual(len(self.sent), 1)
        writer.describe_boss(boss, self.room, "room-2")
        self.assertEqual(len(self.sent), 2)

    def test_a_badly_shaped_boss_falls_back(self):
        boss = boss_for(self.gate.look(self.root / "Downloads"))
        for answer in ("Only a name", "1\n2\n3\n4\n5\n6", ""):
            with self.subTest(answer):
                writer = self.new_scribe(lambda *_: answer)
                self.assertEqual(writer.describe_boss(boss, self.room, "id"), boss.voice)

    def run_with(self, **result):
        done = subprocess.CompletedProcess([], **{"returncode": 0, "stderr": "", **result})
        with (mock.patch("scribe.shutil.which", return_value="claude.exe"),
              mock.patch("scribe.HOME", Path(self.temp.name)),
              mock.patch("scribe.subprocess.run", return_value=done) as run):
            return scribe.ask_claude("message with names"), run

    def test_claude_is_started_without_any_tools(self):
        text, run = self.run_with(stdout='{"result": "Doom.", "is_error": false}')
        self.assertEqual(text, "Doom.")
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("--tools") + 1], "")
        self.assertIn("--safe-mode", command)
        self.assertIn("--strict-mcp-config", command)
        self.assertNotIn("message with names", command)
        self.assertEqual(run.call_args.kwargs["input"], "message with names")

    def test_error_messages_are_not_mistaken_for_descriptions(self):
        bad = (
            {"stdout": '{"result": "You hit your limit", "is_error": true}'},
            {"stdout": '{"result": "Doom.", "is_error": false}', "returncode": 1},
            {"stdout": "not json"},
            {"stdout": "[]"},
            {"stdout": ""},
        )
        for result in bad:
            with self.subTest(result), self.assertRaises(scribe.NoAnswer):
                self.run_with(**result)


QUICK = Move("Jab", "quick", "fast", "ow")
SLOW = Move("Slam", "slow", "rising", "ow", "falling")
TRAP = Move("Stare", "trap", "waiting", "ow")
VOICE = Voice("Bob", "hi", "grr", "bye", "ha")


def careful(fight: Fight) -> str:
    """A player who reads every warning."""
    dodge = "dodge" if fight.stamina >= DODGE_STAMINA else "wait"
    strike = "strike" if fight.stamina >= fight.weapon.stamina else "wait"
    if fight.move is None or fight.move.kind == "trap":
        return strike
    if fight.move.kind == "quick" or fight.falling:
        return dodge
    if fight.health <= fight.max_health - 50 and fight.flasks:
        return "heal"
    return strike if fight.stamina - fight.weapon.stamina + 1 >= DODGE_STAMINA else "wait"


def masher(fight: Fight) -> str:
    return "strike" if fight.stamina >= fight.weapon.stamina else "wait"


class CombatTests(unittest.TestCase):
    def fight(self, *moves: Move, health: int = 1000, **options) -> Fight:
        boss = Boss("Bob", health, 1.0, moves, 10, VOICE)
        return Fight(boss, rng=random.Random(1), **options)

    def loses_health(self, move: Move, action: str) -> bool:
        fight = self.fight(move)
        fight.health = 60  # so that drinking has something to heal
        before = fight.health + (50 if action == "heal" else 0)
        fight.act(action)
        return min(before, fight.max_health) > fight.health

    def test_each_attack_has_its_own_answer(self):
        safe = {
            QUICK: {"dodge"},
            SLOW: {"strike", "dodge", "heal", "wait"},  # still winding up
            TRAP: {"strike", "wait"},
        }
        for move, answers in safe.items():
            for action in ("strike", "dodge", "heal", "wait"):
                with self.subTest(move=move.name, action=action):
                    self.assertEqual(self.loses_health(move, action), action not in answers)

    def test_dodging_a_slow_attack_leaves_the_boss_open(self):
        fight = self.fight(SLOW)
        self.assertEqual(fight.warning, "rising")
        fight.act("wait")
        self.assertEqual(fight.warning, "falling")
        fight.act("dodge")
        self.assertIsNone(fight.move)
        before = fight.boss_health
        fight.act("strike")
        self.assertGreaterEqual(before - fight.boss_health, 2 * WEAPONS["fists"].low)
        self.assertEqual(fight.health, fight.max_health)

    def test_a_slow_attack_hurts_if_you_do_not_dodge(self):
        fight = self.fight(SLOW)
        fight.act("wait")
        fight.act("strike")
        self.assertLess(fight.health, fight.max_health)
        self.assertIsNotNone(fight.move)

    def test_impossible_actions_do_not_cost_a_turn(self):
        fight = self.fight(QUICK)
        fight.stamina, fight.flasks = 0, 0
        for action in ("strike", "dodge", "heal", "cast"):
            with self.subTest(action):
                fight.act(action)
                self.assertEqual((fight.health, fight.stamina), (fight.max_health, 0))
        fight.act("wait")
        self.assertGreater(fight.stamina, 0)

    def test_limits(self):
        fight = self.fight(SLOW, spell=True)
        fight.act("heal")
        self.assertEqual((fight.health, fight.flasks), (fight.max_health, FLASKS - 1))
        fight.act("wait")
        self.assertEqual(fight.stamina, MAX_STAMINA)
        with self.assertRaises(ValueError):
            fight.act("dance")

    def test_a_dying_boss_does_not_hit_back(self):
        fight = self.fight(QUICK, health=5)
        fight.act("strike")
        self.assertTrue(fight.won)
        self.assertEqual(fight.health, fight.max_health)

    def test_bosses_hit_harder_below_half_health(self):
        calm, angry = self.fight(QUICK), self.fight(QUICK)
        angry.boss_health = 400
        calm.act("wait")
        angry.act("wait")
        self.assertLess(angry.health, calm.health)

    def test_reading_wins_and_mashing_loses(self):
        def win_rate(player, boss):
            wins = 0
            for seed in range(200):
                fight = Fight(boss, "rune", rng=random.Random(seed))
                while not (fight.won or fight.lost):
                    fight.act(player(fight))
                wins += fight.won
            return wins / 200

        for theme, (title, voice, moves) in BOSS_TYPES.items():
            boss = Boss(title, 185, 1.15, moves, 0, voice)
            with self.subTest(theme):
                self.assertGreater(win_rate(careful, boss), 0.9)
                self.assertLess(win_rate(masher, boss), 0.1)


class BossTests(DungeonTest):
    def test_who_gets_a_boss(self):
        def title(place):
            boss = boss_for(self.gate.look(self.root / place))
            return boss and (boss.title, len(boss.moves))

        self.assertEqual(title("Downloads"), ("Goblin King", 2))        # one huge file
        self.assertEqual(title("Pictures/Screenshots"), ("Curator", 4))  # many files
        for place in (".", "School", "Vault", "New folder (2)", "Projects/my_game"):
            with self.subTest(place):
                self.assertIsNone(title(place))

    def test_every_boss_is_complete_and_fair(self):
        possible = set(narrator.THEME_WORDS) | set(narrator.THEME_OF_TYPE.values()) | {"ruin"}
        self.assertEqual(set(BOSS_TYPES), possible)
        for theme, (_, _, moves) in BOSS_TYPES.items():
            with self.subTest(theme):
                self.assertEqual([move.kind for move in moves[:3]], ["quick", "slow", "trap"])
                self.assertEqual(len(moves), 4)
                for move in moves:
                    self.assertEqual(bool(move.release), move.kind == "slow")

    def test_bigger_folders_make_tougher_bosses_up_to_a_limit(self):
        def boss(megabytes):
            return boss_for(Room("x", (), (Item("a.zip", megabytes * make_sample.MB, 0),), 0, 0))

        self.assertLess(boss(60).health, boss(600).health)
        self.assertEqual(boss(10_000_000).health, 320)
        self.assertLessEqual(boss(10_000_000).power, 1.4)


class HeroTests(DungeonTest):
    def setUp(self):
        super().setUp()
        self.saved = []
        self.hero = Hero()
        self.game = Game(self.gate, narrator, self.hero, lambda hero: self.saved.append(1))

    def enter_fight(self):
        self.game.do("go Downloads")
        self.game.do("fight")
        self.assertIsNotNone(self.game.fight)

    def win(self):
        self.enter_fight()
        self.game.fight.boss_health = 1
        self.game.fight.move = None
        return self.game.do("s")

    def die(self):
        self.enter_fight()
        self.game.fight.health = 1
        self.game.fight.move = QUICK
        return self.game.do("wait")

    def test_winning(self):
        self.assertIn("guards this loot", self.game.do("go Downloads"))
        self.assertIn("standing on it", self.game.do("equip movie"))
        self.assertEqual(self.hero.weapon, "fists")
        self.game.do("back")
        runes = self.hero.runes
        self.assertIn("F E L L E D", self.win())
        self.assertGreater(self.hero.runes, runes)
        self.assertNotIn("guards this loot", self.game.do("look"))
        self.assertIn("No boss lives here", self.game.do("fight"))
        self.game.do("equip movie")
        self.assertEqual(self.hero.weapon, "artifact")

    def test_dying_drops_your_runes_and_you_can_fetch_them(self):
        self.assertIn("Y O U   D I E D", self.die())
        self.assertEqual(self.game.here, self.root)
        self.assertIsNone(self.game.fight)
        self.assertEqual((self.hero.runes, self.hero.lost_runes), (0, 20))
        self.assertIn("lost runes", self.game.do("go Downloads"))
        self.assertEqual((self.hero.runes, self.hero.lost_runes, self.hero.lost_at), (20, 0, ""))

    def test_dying_somewhere_else_destroys_the_old_runes(self):
        self.die()
        self.game.do("go Pictures")
        self.game.do("go Screenshots")
        self.game.do("fight")
        self.game.fight.health, self.game.fight.move = 1, QUICK
        self.game.do("wait")
        self.assertEqual(self.hero.lost_runes, 40)  # only the runes from the new rooms
        self.assertNotIn("lost runes", self.game.do("go Downloads"))

    def test_you_cannot_walk_out_of_a_fight(self):
        self.enter_fight()
        for command in ("back", "go New folder", "look", "equip movie", "", "dance"):
            with self.subTest(command):
                self.assertTrue(self.game.do(command))
                self.assertIsNotNone(self.game.fight)
        self.game.do("flee")
        self.assertIsNone(self.game.fight)
        self.assertEqual(self.game.here, self.root / "Downloads")

    def test_help_and_quit_work_in_a_fight(self):
        self.enter_fight()
        self.assertIn("Dodge now", self.game.do("help"))
        self.game.do("quit")
        self.assertFalse(self.game.playing)

    def test_new_rooms_pay_once(self):
        for _ in range(3):
            self.game.do("go School")
            self.game.do("back")
        self.assertEqual(self.hero.runes, 20)

    def test_levelling(self):
        self.hero.runes = 150
        self.game.do("go School")
        self.assertIn("entrance", self.game.do("level"))
        self.game.do("back")
        self.game.do("level")
        self.assertEqual((self.hero.level, self.hero.runes), (2, 70))
        self.game.do("level")
        self.assertEqual(self.hero.level, 2)

    def test_scrolls_become_spells(self):
        self.game.do("equip settings")
        self.assertEqual((self.hero.spell_name, self.hero.weapon), ("settings.json", "fists"))
        self.enter_fight()
        self.assertEqual(self.game.fight.spells, 2)

    def test_every_kind_of_item_can_be_equipped(self):
        kinds = set(narrator.ITEM_LINES) - {"scroll"}
        self.assertEqual(kinds | {"fists"}, set(WEAPONS))

    def test_saving_and_loading(self):
        path = Path(self.temp.name) / "hero.json"
        self.win()
        savefile.save_hero(self.hero, path)
        self.assertEqual(savefile.load_hero(path), self.hero)
        self.assertNotIn("Downloads", path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(self.saved), 2)

    def test_a_damaged_save_is_kept(self):
        for damage in ("{half", "[1]", '{"sword": 1}'):
            with self.subTest(damage):
                path = Path(self.temp.name) / "broken.json"
                path.write_text(damage, encoding="utf-8")
                self.assertEqual(savefile.load_hero(path, say=lambda _: None), Hero())
                kept = path.with_suffix(".damaged.json")
                self.assertEqual(kept.read_text(encoding="utf-8"), damage)


if __name__ == "__main__":
    unittest.main()
