"""Decides what a room feels like, and holds the built-in descriptions.

These lines are the backup for when Claude is switched off or not available.
"""

import re
import time
import zlib
from collections import Counter

from combat import Boss, Voice
from gatekeeper import Item, Room

MB = 1024 * 1024
ARTIFACT_SIZE = 50 * MB
SCROLL_SIZE = 100 * 1024
DAY = 24 * 60 * 60

FILE_TYPES = {
    "document": "pdf doc docx odt rtf txt md ppt pptx xls xlsx csv epub",
    "image": "jpg jpeg png gif webp bmp heic svg psd",
    "video": "mp4 mkv mov avi webm",
    "sound": "mp3 wav flac ogg m4a aac",
    "code": "py js ts jsx tsx rs html css c cpp h cs java go ps1 sh bat sql",
    "archive": "zip rar 7z tar gz iso",
    "program": "exe msi apk dll",
    "config": "json ini cfg conf toml yaml yml xml lock",
}
TYPE_OF_ENDING = {
    ending: kind for kind, endings in FILE_TYPES.items() for ending in endings.split()
}

# A folder's own name is the strongest clue.
THEME_WORDS = {
    "goblin market": "download downloads temp stuff misc junk изтеглени",
    "crypt": "school homework essay essays exam exams lecture lectures university "
             "uni semester physics math maths history biology chemistry "
             "училище домашно домашни университет лекции",
    "forge": "code projects project src github repos scripts dev",
    "haunted gallery": "photos photo pictures images screenshots wallpapers videos снимки",
    "choir of the dead": "music songs audio sounds музика",
    "library": "documents docs books notes документи",
}

# If the name says nothing, the files vote.
THEME_OF_TYPE = {
    "archive": "goblin market",
    "program": "goblin market",
    "code": "forge",
    "config": "forge",
    "image": "haunted gallery",
    "video": "haunted gallery",
    "sound": "choir of the dead",
    "document": "library",
}

SCENES = {
    "goblin market": (
        "Stalls of rusted installers lean on each other like drunks. A goblin swears "
        "each one is the original. He bites you for asking.",
        "The air stinks of wet rope and expired free trials. Something small is selling "
        "your own files back to you, and you are losing the haggle.",
    ),
    "crypt": (
        "Here lie the deadlines, each buried the night before it was due. The dead "
        "still whisper the word count.",
        "Coffins to the ceiling, each carved with a grade. A skeletal teacher looks up, "
        "sees you, and sighs. You have disappointed even the dead.",
    ),
    "forge": (
        "The anvils are still hot. Smiths without mouths hammer the same bug into a new "
        "shape and call it a feature.",
        "Half-born golems twitch on the benches. One opens its eye, complains about a "
        "missing bracket, and dies.",
    ),
    "haunted gallery": (
        "Every portrait turns to look at you. Most show the same moment, painted again "
        "and again, blurrier each time.",
        "Faces stare from the walls, frozen mid-blink. They have waited years for someone "
        "to sort them. It will not be you.",
    ),
    "choir of the dead": (
        "Dead singers hang from the rafters, still holding the last note. The bass alone "
        "has killed four men.",
        "A chorus hums behind the stone. You know the tune. It will be stuck in your head "
        "until you join them.",
    ),
    "library": (
        "Shelves sag under books nobody finished, including the people who wrote them. "
        "The librarian has no eyes and still knows you skimmed.",
        "Candle wax and dust. A monk has been renaming the same page for a century: "
        "final, final two, final truly. He weeps when you enter.",
    ),
    "crossroads": (
        "Nothing here but doors, and the bones of people who could not pick one.",
        "A bare stone hall. Cold air breathes from every doorway. One of them is "
        "breathing on purpose.",
    ),
    "empty cell": (
        "No loot. No doors. Someone made this place, gave it a name, and walked away. "
        "It is the cruelest thing in the dungeon.",
        "An empty cell. Even the rats left a note, and the note is just a sigh.",
    ),
    "sealed vault": (
        "Chains on every surface. Whatever is locked in here has a very good reason, "
        "and the reason is probably you.",
        "A guard has stood here for a thousand years. He will not say what he guards. "
        "He will say your last idea for a password was embarrassing.",
    ),
    "ruin": (
        "A bit of everything, all of it broken. Whatever ruled here died without a "
        "filing system.",
        "Wreckage from a dozen lost ages lies in one heap. A crow picks through it, "
        "finds nothing it wants, and judges you.",
    ),
}

ITEM_LINES = {
    "artifact": (
        "It took nine men to drag it here. The floor is still screaming.",
        "Vast, ancient, and almost certainly something you meant to delete.",
    ),
    "scroll": (
        "A tiny scroll of binding law. Change one comma and a kingdom falls.",
        "Small, dry, and full of brackets. Wizards have died over the indentation.",
    ),
    "husk": (
        "Completely hollow. You relate to it more than you would like.",
        "Nothing inside. It was named, then abandoned. Harsh.",
    ),
    "tome": (
        "Heavy with words. At least three of them were necessary.",
        "The spine has never been cracked. It knows. It resents you.",
    ),
    "portrait": (
        "The eyes follow you. The thumb over the corner does too.",
        "A trapped moment, screaming silently at a slight angle.",
    ),
    "vision": (
        "A captured nightmare that plays the same way every time. You skip the intro.",
        "It shows you the past. The past needed better lighting.",
    ),
    "song": (
        "Put your ear to it and something wails back, mostly in tune.",
        "A voice in a jar. It takes requests. It ignores yours.",
    ),
    "rune": (
        "Carved by a tired hand at 3 a.m. It works. Nobody living knows why.",
        "The rune glows, then warns you that it is deprecated.",
    ),
    "crate": (
        "Something is folded up in there, very small and very angry.",
        "Nailed shut. Whatever is inside was packed by someone who hated you.",
    ),
    "contraption": (
        "It wants to be run. It asks far too politely.",
        "Goblin work. It ticks, and it would also like to install a toolbar.",
    ),
    "trinket": (
        "You turn it over twice. Still no idea. You keep it out of fear.",
        "A relic of unknown purpose. The last owner also shrugged, and is dead.",
    ),
}
KIND_OF_TYPE = {
    "document": "tome",
    "image": "portrait",
    "video": "vision",
    "sound": "song",
    "code": "rune",
    "archive": "crate",
    "program": "contraption",
    "config": "tome",
}


def file_type(name: str) -> str:
    ending = name.rpartition(".")[2].lower() if "." in name else ""
    return TYPE_OF_ENDING.get(ending, "unknown")


def size_text(size: float) -> str:
    for unit in ("bytes", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def days_old(item: Item) -> int:
    return max(0, int((time.time() - item.modified) / DAY))


def pick_theme(room: Room) -> str:
    if not room.items and not room.doors:
        sealed = room.sealed_chests or room.sealed_doors
        return "sealed vault" if sealed else "empty cell"

    words = set(re.findall(r"[^\W\d_]+", room.name.lower()))
    for theme, clues in THEME_WORDS.items():
        if words & set(clues.split()):
            return theme

    if not room.items:
        return "crossroads"

    votes = Counter(THEME_OF_TYPE.get(file_type(item.name), "ruin") for item in room.items)
    theme, count = votes.most_common(1)[0]
    if count * 2 < len(room.items):
        return "ruin"
    if theme == "library":
        ages = sorted(days_old(item) for item in room.items)
        if ages[len(ages) // 2] > 365:
            return "crypt"
    return theme


def item_kind(item: Item) -> str:
    if item.size == 0:
        return "husk"
    if item.size >= ARTIFACT_SIZE:
        return "artifact"
    kind = file_type(item.name)
    if kind == "config" and item.size <= SCROLL_SIZE:
        return "scroll"
    return KIND_OF_TYPE.get(kind, "trinket")


def describe_room(room: Room) -> str:
    return _pick(SCENES[pick_theme(room)], room.name)


def describe_item(item: Item) -> str:
    return _pick(ITEM_LINES[item_kind(item)], item.name)


def describe_boss(boss: Boss, room: Room, room_id: str) -> Voice:
    return boss.voice


def _pick(lines: tuple[str, ...], name: str) -> str:
    # The same name always gives the same line. Python's own hash() would not:
    # it gives different answers each time the program starts.
    return lines[zlib.crc32(name.encode("utf-8", "replace")) % len(lines)]
