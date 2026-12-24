"""Remembers your hero between games.

Everything the game saves goes in one AppData folder: away from your dungeon, and
away from the project, so your file names never end up on GitHub.
"""

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "filesystem-dungeon"
HERO_FILE = HOME / "hero.json"


@dataclass
class Hero:
    level: int = 1
    runes: int = 0
    weapon: str = "fists"  # the kind of weapon, which decides how it fights
    weapon_name: str = "Bare hands"
    spell_name: str = ""
    lost_runes: int = 0
    lost_at: str = ""  # the room where they fell
    visited: list[str] = field(default_factory=list)
    beaten: list[str] = field(default_factory=list)

    @property
    def level_cost(self) -> int:
        return 50 + 50 * self.level


def room_id(place: Path) -> str:
    """A short code for a room, so the save file does not list your folders."""
    return hashlib.sha256(str(place).lower().encode("utf-8", "replace")).hexdigest()[:16]


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write a new file, then swap it in, so a crash cannot leave half a file.
    fresh = path.with_suffix(".tmp")
    fresh.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    fresh.replace(path)


def save_hero(hero: Hero, path: Path = HERO_FILE) -> None:
    write_json(path, asdict(hero))


def load_hero(path: Path = HERO_FILE, say=print) -> Hero:
    try:
        return Hero(**json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return Hero()
    except (ValueError, TypeError):
        # Keep the damaged file: it may still be possible to rescue it by hand.
        damaged = path.with_suffix(".damaged.json")
        path.replace(damaged)
        say(f"Your save was damaged, so a new hero begins. The old one is in {damaged}")
        return Hero()
