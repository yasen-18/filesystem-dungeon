"""Builds a fake folder to play in, so testing never needs real files.

Run:  python make_sample.py

Run it again after an update to add what is missing. Every file is blank inside. The "secrets" are bait: the game should hide or
seal every one of them.
"""

import os
import subprocess
import time
from pathlib import Path

KB = 1024
MB = 1024 * KB
DAY = 24 * 60 * 60

# where it goes: (size in bytes, age in days)
FILES = {
    "todo.txt": (300, 1),
    "settings.json": (240, 40),
    "mystery.xyz": (5 * KB, 90),

    "Downloads/setup.exe": (3 * MB, 20),
    "Downloads/setup (1).exe": (3 * MB, 20),
    "Downloads/setup (1) FINAL.exe": (3 * MB, 19),
    "Downloads/free_ram_no_virus.zip": (700 * KB, 5),
    "Downloads/LEGIT_movie_4K.mkv": (60 * MB, 100),
    "Downloads/invoice_unpaid.pdf": (90 * KB, 200),
    "Downloads/New folder/a.zip": (10 * KB, 30),
    "Downloads/New folder/b.rar": (12 * KB, 30),

    "School/essay_final_FINAL_v7.docx": (45 * KB, 900),
    "School/lab report.pdf": (400 * KB, 800),
    "School/2019/old_test.pdf": (30 * KB, 2500),
    "School/2019/notes.docx": (20 * KB, 2500),
    "School/Училище/домашно.docx": (15 * KB, 1200),

    "Projects/my_game/main.py": (4 * KB, 3),
    "Projects/my_game/config.toml": (180, 3),
    "Projects/my_game/empty.py": (0, 3),

    "Pictures/cat.jpg": (2 * MB, 60),
    "Pictures/cat_blurry.jpg": (2 * MB, 60),
    "Pictures/keyboard.png": (1 * MB, 60),
    "Music/bass_boosted.mp3": (8 * MB, 10),
}
# Too many files, so something moved in to guard them.
FILES |= {f"Pictures/Screenshots/Screenshot ({n}).png": (400 * KB, n) for n in range(1, 41)}
EMPTY_FOLDERS = ("New folder (2)",)

# Bait that must never be seen.
HIDDEN = (".env", ".secret_diary.txt", ".git/git_bait", "Downloads/.hidden_loot.zip")
WINDOWS_HIDDEN = "hidden_by_windows.txt"

# Bait that may be counted, but never named.
SEALED = (
    "Vault/passwords.txt",
    "Vault/id_rsa",
    "Vault/server.pem",
    "Vault/prod.env",
    "Vault/myApiKey.json",
    "School/Училище/пароли.txt",
    "My Secrets/plans.txt",
)
VAULT_CHESTS = 5
ESCAPE_TUNNEL = "escape_tunnel"
OUTSIDE_FILE = "you_escaped.txt"


def make_file(path: Path, size: int, days: int) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as file:
        file.truncate(size)
    then = time.time() - days * DAY
    os.utime(path, (then, then))


def make_link(link: Path, target: Path) -> None:
    if link.exists():
        return
    if os.name == "nt":
        # A "junction" is a folder link that does not need admin rights.
        command = ["cmd", "/c", "mklink", "/J", str(link), str(target)]
        subprocess.run(command, check=True, capture_output=True)
    else:
        link.symlink_to(target, target_is_directory=True)


def build(place: Path) -> None:
    """Create the sample at `place`, or add whatever is missing from it."""
    place.mkdir(parents=True, exist_ok=True)
    for name, (size, days) in FILES.items():
        make_file(place / name, size, days)
    for name in EMPTY_FOLDERS:
        (place / name).mkdir(exist_ok=True)
    for name in HIDDEN + SEALED:
        make_file(place / name, 50, 10)

    if os.name == "nt":
        make_file(place / WINDOWS_HIDDEN, 50, 10)
        subprocess.run(["attrib", "+h", str(place / WINDOWS_HIDDEN)], check=True)

    # A link that leads out of the dungeon, to a harmless folder next to it.
    outside = place.with_name(place.name + "_outside")
    make_file(outside / OUTSIDE_FILE, 50, 10)
    make_link(place / ESCAPE_TUNNEL, outside)


if __name__ == "__main__":
    sample = Path(__file__).parent / "sample_dungeon"
    build(sample)
    print(f"{sample} is ready.\nNow run: python game.py")
