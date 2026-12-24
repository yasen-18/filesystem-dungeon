"""The only part of the game that looks at the disk.

It lists names, sizes and dates. It never opens, changes or deletes a file.
"""

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

# Matched anywhere in a name, after spaces and symbols are removed.
SECRET_PARTS = (
    "password", "passwd", "passphrase", "secret", "credential", "token",
    "apikey", "privatekey", "idrsa", "idecdsa", "ided25519",
    "recoverycode", "backupcode", "seedphrase", "парол",
)

# Matched only as whole words, so "monkey.jpg" is not mistaken for a key.
# File endings count as words too: "server.pem" has the word "pem".
SECRET_WORDS = {
    "key", "keys", "env", "pass", "pwd", "pin", "pins", "2fa", "otp",
    "login", "logins", "wallet", "ключ", "ключове",
    "pem", "pfx", "p12", "ppk", "kdbx", "jks", "keystore", "gpg", "ovpn",
}


class Forbidden(Exception):
    """Raised when something tries to leave the starting folder."""


@dataclass(frozen=True)
class Item:
    name: str
    size: int
    modified: float


@dataclass(frozen=True)
class Room:
    name: str
    doors: tuple[str, ...]
    items: tuple[Item, ...]
    # Only counts. The names of sealed things never leave this file.
    sealed_doors: int
    sealed_chests: int


def looks_secret(name: str) -> bool:
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower()
    words = [word for word in re.split(r"[\W_]+", spaced) if word]
    if any(part in "".join(words) for part in SECRET_PARTS):
        return True
    return any(
        word in SECRET_WORDS or word.strip("0123456789") in SECRET_WORDS
        for word in words
    )


def is_hidden(name: str, info: os.stat_result) -> bool:
    # Windows marks hidden files with a flag; the dot is the Linux/Mac habit.
    flags = getattr(info, "st_file_attributes", 0)
    hidden_flags = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
    return name.startswith(".") or bool(flags & hidden_flags)


class Gatekeeper:
    def __init__(self, start: str | Path):
        self.start = Path(start).expanduser().resolve()
        if not self.start.is_dir():
            raise Forbidden(f"There is no folder at {self.start}")
        # A whole drive like C:\ has no name, and Windows flags it as hidden.
        name = self.start.name
        if name and (is_hidden(name, self.start.stat()) or looks_secret(name)):
            raise Forbidden("That folder is hidden or looks private. Pick another.")

    def look(self, place: Path) -> Room:
        """List one folder, leaving out or sealing anything private."""
        self._check_inside(place)
        doors, items = [], []
        sealed_doors = sealed_chests = 0

        with os.scandir(place) as entries:
            for entry in entries:
                try:
                    info = entry.stat(follow_symlinks=False)
                    is_folder = entry.is_dir()
                except OSError:
                    sealed_chests += 1
                    continue

                if is_hidden(entry.name, info):
                    continue

                # Links can point anywhere on the PC, so they are never followed.
                is_link = entry.is_symlink() or entry.is_junction()
                if is_link or looks_secret(entry.name):
                    if is_folder:
                        sealed_doors += 1
                    else:
                        sealed_chests += 1
                elif is_folder:
                    doors.append(entry.name)
                else:
                    items.append(Item(entry.name, info.st_size, info.st_mtime))

        return Room(
            name=place.name or str(place),
            doors=tuple(sorted(doors, key=str.lower)),
            items=tuple(sorted(items, key=lambda i: (-i.size, i.name.lower()))),
            sealed_doors=sealed_doors,
            sealed_chests=sealed_chests,
        )

    def go(self, place: Path, door: str) -> Path:
        """Walk through a door. Only doors that look() lists will open."""
        if door not in self.look(place).doors:
            raise Forbidden(f"There is no door called {door}")
        target = place / door
        self._check_inside(target)
        return target

    def _check_inside(self, place: Path) -> None:
        # resolve() gives the true location, after any ".." or link.
        if not place.resolve().is_relative_to(self.start):
            raise Forbidden("That is outside the dungeon")
