"""Filesystem Dungeon: walk around a folder as if it were a dungeon.

Run:  python game.py                 (3D, asks for a folder)
      python game.py "C:\\some\\folder"
      python game.py --text          (the classic version, where you type)
      python game.py --no-claude     (built-in descriptions, nothing is sent)
      python game.py --new-game      (start again with a new hero)
"""

import argparse
import os
import sys
import textwrap
from pathlib import Path

import game3d
import narrator
import savefile
from bosses import boss_for
from combat import DODGE_STAMINA, MAX_STAMINA, SPELL_DAMAGE, WEAPONS, Boss, Fight, Voice
from gatekeeper import Forbidden, Gatekeeper, Item, Room
from narrator import size_text
from savefile import Hero, room_id
from scribe import Scribe

SAMPLE = Path(__file__).parent / "sample_dungeon"
MAX_SHOWN = 15
NEW_ROOM_RUNES = 20

HELP = """\
look             see the room again (look all: list every item)
go <room>        walk through a door
back             return the way you came
inspect <item>   study a piece of loot
equip <item>     fight with it (scrolls become spells)
fight            challenge the boss of this room
status           see your hero
level            spend runes to grow stronger (at the entrance)
quit             leave the dungeon

Part of a name is enough: "go down" finds Downloads."""

FIGHT_HELP = f"""\
strike  (s)   hit it with your weapon
dodge   (d)   throw yourself aside ({DODGE_STAMINA} stamina)
heal    (h)   drink a flask
cast    (c)   read your scroll at it
wait    (w)   catch your breath
flee          run, and its wounds close behind you

Read the warning before you choose:
  Something moves fast?          Dodge now.
  Something is building up?      Hit now, dodge when it comes down.
  It holds still and waits?      Do not dodge or drink. Hit it."""

FIGHT_KEYS = {"s": "strike", "d": "dodge", "h": "heal", "c": "cast", "w": "wait"}

use_colour = False


def paint(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if use_colour else text


def wrap(text: str) -> str:
    return textwrap.fill(text, width=76)


def age_text(days: int) -> str:
    if days < 1:
        return "touched today"
    if days < 60:
        return f"untouched for {days} day{'s' if days != 1 else ''}"
    if days < 730:
        return f"untouched for {days // 30} months"
    return f"untouched for {days // 365} years"


def count_text(count: int, thing: str) -> str:
    return f"{count} {thing}{'s' if count != 1 else ''}"


def bar(value: int, most: int, colour: str, width: int = 24) -> str:
    # Rounds up, so a boss with 1 health left never looks dead.
    full = -(-value * width // most)
    return paint("█" * full, colour) + paint("░" * (width - full), "2") + f" {value}/{most}"


def find(wanted: str, names: list[str]) -> list[str]:
    """Exact name first, then names that start with it, then names containing it."""
    wanted = wanted.strip("\"'").lower()
    tests = (
        lambda name: name == wanted,
        lambda name: name.startswith(wanted),
        lambda name: wanted in name,
    )
    for test in tests:
        matches = [name for name in names if test(name.lower())]
        if matches:
            return matches
    return []


class Game:
    """Takes one command at a time and returns the text to show."""

    def __init__(self, gate: Gatekeeper, voice=narrator, hero: Hero | None = None,
                 save=lambda hero: None):
        self.gate = gate
        self.voice = voice  # who describes things: the narrator, or a Scribe
        self.hero = hero or Hero()
        self.save = save
        self.fight: Fight | None = None
        self.boss_voice = None  # what the boss we are fighting says
        self.trail = [gate.start]  # every room from the entrance to here
        self.playing = True

    @property
    def here(self) -> Path:
        return self.trail[-1]

    def do(self, line: str) -> str:
        command, _, rest = line.strip().partition(" ")
        rest = rest.strip()
        if self.fight and command.lower() not in ("quit", "exit"):
            return self.fight_turn(command.lower())
        commands = {
            "look": self.look,
            "go": self.go,
            "back": self.back,
            "inspect": self.inspect,
            "equip": self.equip,
            "fight": self.start_fight,
            "status": self.status,
            "level": self.level_up,
            "help": lambda _: HELP,
            "quit": self.quit,
            "exit": self.quit,
        }
        if not command:
            return "Silence. The dungeon respects it, briefly."
        action = commands.get(command.lower())
        if action is None:
            return f"The dungeon does not know the word '{command}'. Type help."
        try:
            return action(rest)
        except (Forbidden, OSError) as problem:
            return self.refusal(problem)

    def refusal(self, problem: Exception) -> str:
        if isinstance(problem, Forbidden):
            return f"The way is sealed. {problem}."
        return "The stone will not move. Windows will not let you see that, or it is gone."

    def look(self, rest: str = "") -> str:
        room = self.gate.look(self.here)
        return self.show(room, self.here, everything=rest.lower() == "all")

    def go(self, wanted: str) -> str:
        room = self.gate.look(self.here)
        if not wanted:
            return "Go where? The dungeon will not do your thinking for you."
        matches = find(wanted, list(room.doors))
        if not matches:
            return f"You walk face-first into a wall. There is no door called '{wanted}'."
        if len(matches) > 1:
            return "Which door? " + ", ".join(matches)
        return self.show(self.enter(matches[0]), self.here) + self.arrive()

    def enter(self, door: str) -> Room:
        """Walk through a door and return the room behind it."""
        target = self.gate.go(self.here, door)
        room = self.gate.look(target)  # fails here if we may not enter
        self.trail.append(target)
        return room

    def back(self, _: str = "") -> str:
        if len(self.trail) == 1:
            return "The gate behind you is welded shut. Your dungeon begins here."
        return self.show(self.leave(), self.here) + self.arrive()

    def leave(self) -> Room:
        self.trail.pop()
        return self.gate.look(self.here)

    def arrive(self) -> str:
        """Collect runes for a new room, or the ones you dropped here."""
        hero, here = self.hero, room_id(self.here)
        news = []
        if len(self.trail) > 1 and here not in hero.visited:
            hero.visited.append(here)
            hero.runes += NEW_ROOM_RUNES
            news.append(f"+{NEW_ROOM_RUNES} runes for walking into the unknown.")
        if hero.lost_at == here:
            hero.runes += hero.lost_runes
            news.append(f"You pick your {hero.lost_runes} lost runes out of your own ashes.")
            hero.lost_runes, hero.lost_at = 0, ""
        if not news:
            return ""
        self.save(hero)
        return "\n\n" + paint("\n".join(news), "33")

    def room_code(self) -> str:
        return room_id(self.here)

    def boss_here(self, room: Room, place: Path) -> Boss | None:
        """The boss of this room, if it is still alive."""
        return None if room_id(place) in self.hero.beaten else boss_for(room)

    def inspect(self, wanted: str) -> str:
        if not wanted:
            return "Inspect what? Your life choices? Not enough torchlight."
        found = self.pick_item(self.gate.look(self.here), wanted)
        return found if isinstance(found, str) else self.show_item(found)

    def equip(self, wanted: str) -> str:
        if not wanted:
            return "Equip what? Hope is not a weapon."
        room = self.gate.look(self.here)
        found = self.pick_item(room, wanted)
        if isinstance(found, str):
            return found
        return self.equip_item(found, self.boss_here(room, self.here))

    def equip_item(self, item: Item, boss: Boss | None) -> str:
        if boss:
            return f"The {boss.title} is standing on it. Fight first, loot later."
        kind = narrator.item_kind(item)
        if kind == "scroll":
            self.hero.spell_name = item.name
            text = "You tuck the scroll into your sleeve."
        else:
            self.hero.weapon, self.hero.weapon_name = kind, item.name
            text = f"You are now armed with {item.name}."
        self.save(self.hero)
        return f"{wrap(text)}\n{paint(self.gear_text(kind), '2')}"

    def gear_text(self, kind: str) -> str:
        if kind == "scroll":
            return "Spell: {}-{} damage, no stamina, twice per fight.".format(*SPELL_DAMAGE)
        weapon = WEAPONS[kind]
        return (f"Weapon: {weapon.low}-{weapon.high} damage, {weapon.stamina} stamina a swing. "
                + weapon.note)

    def status(self, _: str = "") -> str:
        hero = self.hero
        lines = [
            paint(f"Level {hero.level}", "1;33"),
            f"Runes    {hero.runes} (next level: {hero.level_cost})",
            f"Weapon   {hero.weapon_name}",
            f"Spell    {hero.spell_name or 'none'}",
            f"Bosses   {len(hero.beaten)} beaten",
        ]
        if hero.lost_at:
            lines.append(f"Lost     {hero.lost_runes} runes, lying where you last died")
        return "\n".join(lines)

    def level_up(self, _: str = "") -> str:
        hero = self.hero
        if len(self.trail) > 1:
            return "You can only level up at the entrance, where it is safe to be proud."
        if hero.runes < hero.level_cost:
            return (f"You need {hero.level_cost} runes and have {hero.runes}. "
                    "Ambition alone is not accepted here.")
        hero.runes -= hero.level_cost
        hero.level += 1
        self.save(hero)
        return f"Level {hero.level}. +10 health, +2 damage, still afraid of the dark."

    def start_fight(self, _: str = "") -> str:
        room = self.gate.look(self.here)
        boss = self.boss_here(room, self.here)
        if boss is None:
            return "You swing at the air. The air was not ready either. No boss lives here."
        self.begin_fight(boss, self.voice.describe_boss(boss, room, self.room_code()))
        return "\n".join((
            paint(self.boss_voice.name, "1;31") + paint(f"  ~ {boss.title} ~", "2"),
            self.quote(self.boss_voice.intro),
            paint("\nType s, d, h, c or w to act. Type help to learn how to survive.", "2"),
            "",
            self.fight_screen(),
        ))

    def begin_fight(self, boss: Boss, voice: Voice) -> None:
        hero = self.hero
        self.boss_voice = voice
        self.fight = Fight(boss, hero.weapon, bool(hero.spell_name), hero.level)

    def flee(self) -> str:
        self.fight = None
        return "You run. Behind you, wounds close and something laughs."

    def fight_turn(self, command: str) -> str:
        action = FIGHT_KEYS.get(command, command)
        if action in ("go", "back"):
            return "The door is gone. It does that. Finish this, or flee."
        if action == "flee":
            return self.flee()
        if action == "help":
            return FIGHT_HELP
        if action not in FIGHT_KEYS.values():
            return "Not now! strike, dodge, heal, cast, wait or flee.\n\n" + self.fight_screen()
        story = self.fight_act(action)
        return f"{story}\n\n{self.fight_screen()}" if self.fight else story

    def fight_act(self, action: str) -> str:
        """Play one turn and tell what happened, including the end of the fight."""
        fight = self.fight
        was_enraged = fight.enraged
        story = [wrap(line) for line in fight.act(FIGHT_KEYS.get(action, action))]
        if fight.won:
            return "\n".join(story + ["", self.win()])
        if fight.lost:
            return "\n".join(story + ["", self.die()])
        if fight.enraged and not was_enraged:
            story += ["", self.quote(self.boss_voice.half), "It hits harder now."]
        return "\n".join(story)

    def quote(self, words: str) -> str:
        return paint(wrap(f'"{words}"'), "3")

    def fight_screen(self) -> str:
        fight = self.fight
        breath = "●" * fight.stamina + "○" * (MAX_STAMINA - fight.stamina)
        stock = f"flasks {fight.flasks}" + (f"  spells {fight.spells}" if fight.spells else "")
        return "\n".join((
            f"Boss  {bar(fight.boss_health, fight.boss.health, '31')}",
            f"You   {bar(fight.health, fight.max_health, '32')}",
            f"      {paint(breath, '33')} stamina  {stock}",
            "",
            paint(wrap(fight.warning), "1"),
        ))

    def win(self) -> str:
        hero, boss = self.hero, self.fight.boss
        hero.beaten.append(room_id(self.here))
        hero.runes += boss.runes
        self.fight = None
        self.save(hero)
        return "\n".join((
            self.quote(self.boss_voice.fall),
            "",
            paint("F O L D E R   F E L L E D", "1;33"),
            f"+{boss.runes} runes. The loot here is yours to equip.",
            paint("(Your real files are exactly where they were.)", "2"),
        ))

    def die(self) -> str:
        hero = self.hero
        # Dying again before you collect them destroys the runes you dropped earlier.
        hero.lost_runes, hero.lost_at = hero.runes, room_id(self.here)
        hero.runes = 0
        self.fight = None
        self.trail = self.trail[:1]
        self.save(hero)
        return "\n".join((
            self.quote(self.boss_voice.triumph),
            "",
            paint("Y O U   D I E D", "1;31"),
            f"You wake at the entrance. Your {hero.lost_runes} runes lie where you fell.",
        ))

    def pick_item(self, room: Room, wanted: str) -> Item | str:
        """The one item that matches, or a message saying why there is none."""
        items = {item.name: item for item in room.items}
        matches = find(wanted, list(items))
        if len(matches) == 1:
            return items[matches[0]]
        if matches:
            shown = ", ".join(matches[:MAX_SHOWN])
            return "Which one? " + shown + (", ..." if len(matches) > MAX_SHOWN else "")
        if room.sealed_chests and "chest" in wanted.lower():
            return wrap(
                "The chest is chained shut. Its name looked private, so the game will "
                "not open it or tell you more. Some things stay buried."
            )
        if find(wanted, list(room.doors)):
            return "That is a door. Doors are for going through. Try go."
        return f"You grope around in the dark. There is no '{wanted}' here."

    def quit(self, _: str = "") -> str:
        self.playing = False
        return "You crawl back to daylight. The files remain. They always remain."

    def show(self, room: Room, place: Path, everything: bool = False) -> str:
        theme = narrator.pick_theme(room)
        lines = [
            paint(room.name, "1;33") + paint(f"  ~ {theme} ~", "2"),
            wrap(self.voice.describe_room(room)),
        ]

        if room.doors or room.sealed_doors:
            lines += ["", paint("Doors", "1")]
            lines += [f"  {paint(door, '36')}" for door in room.doors]
        if room.sealed_doors:
            lines.append(f"  ({count_text(room.sealed_doors, 'sealed door')})")

        if room.items or room.sealed_chests:
            lines += ["", paint("Loot", "1")]
            shown = room.items if everything else room.items[:MAX_SHOWN]
            for item in shown:
                kind = paint(f"{narrator.item_kind(item):<13}", "35")
                lines.append(f"  {kind}{item.name}  {paint(size_text(item.size), '2')}")
            if len(shown) < len(room.items):
                lines.append(f"  ... and {len(room.items) - len(shown)} more (look all)")
        if room.sealed_chests:
            lines.append(f"  ({count_text(room.sealed_chests, 'sealed chest')})")

        boss = self.boss_here(room, place)
        if boss:
            lines += ["", paint(f"The {boss.title} guards this loot. Type fight, or leave quietly.",
                                "1;31")]
        return "\n".join(lines)

    def show_item(self, item: Item) -> str:
        return self.item_text(item, self.voice.describe_item(item))

    def item_text(self, item: Item, words: str) -> str:
        kind = narrator.item_kind(item)
        facts = f"{size_text(item.size)}, {age_text(narrator.days_old(item))}"
        return "\n".join((
            paint(item.name, "1;33") + paint(f"  ~ {kind} ~", "2"),
            wrap(words),
            paint(facts, "2"),
            paint(self.gear_text(kind), "2"),
        ))


def choose_folder() -> str:
    answer = input("Which folder is your dungeon? (Enter = the sample) ").strip().strip('"')
    return answer or str(SAMPLE)


def can_show_3d() -> bool:
    return os.name == "nt" and sys.stdin.isatty() and sys.stdout.isatty()


def play_text(game: Game) -> None:
    print("\n" + paint("FILESYSTEM DUNGEON", "1;31"))
    print("Nothing here can be changed or destroyed. Except your confidence.\n")
    print(game.do("look"))
    print("\nType help if you are lost. You are lost.")
    while game.playing:
        print("\n" + game.do(input("\n> ")))


def main() -> None:
    global use_colour
    parser = argparse.ArgumentParser(description="Walk around a folder as if it were a dungeon.")
    parser.add_argument("folder", nargs="?", help="the folder to explore")
    parser.add_argument("--text", action="store_true",
                        help="play the classic version, where you type commands")
    parser.add_argument("--no-claude", action="store_true",
                        help="use built-in descriptions and send nothing to Claude")
    parser.add_argument("--new-game", action="store_true",
                        help="replace your saved hero with a new one")
    options = parser.parse_args()

    # Without this, a file name with unusual letters could crash the game.
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8", errors="replace")
    in_3d = can_show_3d() and not options.text
    # The 3D view does its own colouring.
    use_colour = not in_3d and sys.stdout.isatty() and "NO_COLOR" not in os.environ
    if use_colour:
        os.system("")  # wakes up colour support in older Windows terminals

    # Where messages from Claude and the save file go. The 3D view takes this over.
    show_message = [lambda text: print(paint(text, "2"), flush=True)]

    def say(text: str) -> None:
        show_message[0](text)

    def save(hero: Hero) -> None:
        try:
            savefile.save_hero(hero)
        except OSError as error:
            say(f"Your hero could not be saved: {error}")

    try:
        folder = options.folder or choose_folder()
        if Path(folder) == SAMPLE and not SAMPLE.exists():
            print("The sample dungeon is not built yet. Run: python make_sample.py")
            return
        gate = Gatekeeper(folder)
        voice = narrator if options.no_claude else Scribe(say=say, announce=not in_3d)
        hero = Hero() if options.new_game else savefile.load_hero()
        game = Game(gate, voice, hero, save)
        game.save(hero)
        privacy = ("" if options.no_claude else
                   "Claude is told the names, sizes and dates in rooms you visit. Never the contents.")
        if in_3d:
            def listen(note) -> None:
                show_message[0] = note
                note(privacy, 8)

            game3d.play(game, listen)
            print("You crawl back to daylight. The files remain. They always remain.")
        else:
            print(privacy)
            play_text(game)
    except Forbidden as reason:
        print(reason)
    except OSError as error:
        print(f"The dungeon would not open: {error}")
    except (EOFError, KeyboardInterrupt):
        print("\nYou vanish mid-sentence. Rude, but effective.")


if __name__ == "__main__":
    main()
