"""Who waits in which room, and how they fight.

Warnings must play fair, because reading them is how you win:
  quick  something moves fast, right now
  slow   something is starting, building up or being lifted
  trap   the boss holds still and waits for you
"""

import math

import narrator
from combat import Boss, Move, Voice
from gatekeeper import Room

MANY_FILES = 30

# Theme: (title, built-in voice, moves). A boss learns its moves in this order,
# so the first two are always one quick and one slow.
BOSS_TYPES = {
    "goblin market": (
        "Goblin King",
        Voice(
            "Skrag, King of Final Versions",
            "Everything here is for sale. Including the way out.",
            "No refunds! NO REFUNDS!",
            "Tell them... I was... the final... version...",
            "Another satisfied customer.",
        ),
        (
            Move("Receipt Slash", "quick",
                 "He snatches a receipt off its spike and lunges at you.",
                 "The receipt is nine feet long and sharp on both sides."),
            Move("Falling Price", "slow",
                 "He starts hauling a cash register up over his head. It takes a while.",
                 "Ka-ching. That was your spine.",
                 "The cash register is coming down!"),
            Move("Free Sample", "trap",
                 "He holds out a free sample and waits, watching your feet.",
                 "You moved. The sample explodes."),
            Move("Bundle Offer", "slow",
                 "He begins stuffing four goblins into one sack.",
                 "Buy one concussion, get three free.",
                 "The sack is flying at you!"),
        ),
    ),
    "crypt": (
        "Skeletal Headmaster",
        Voice(
            "Mortimer, Headmaster of the Late",
            "You are late. You are always late. Sit down and die.",
            "This will go on your permanent record!",
            "Class... dismissed...",
            "See me after death.",
        ),
        (
            Move("Red Pen", "quick",
                 "The red pen flicks out at your throat.",
                 "It leaves a note in your neck: 'needs work'."),
            Move("Final Exam", "slow",
                 "He starts stacking exam papers into a tower above you.",
                 "Four hundred pages land on you. None of it was in the lessons.",
                 "The tower of paper topples!"),
            Move("Awkward Silence", "trap",
                 "He asks the class a question, then waits for someone to flinch.",
                 "You moved, so you must know the answer. You do not."),
            Move("Ruler", "quick",
                 "A steel ruler whips out of his sleeve.",
                 "It measures your skull. Twice."),
        ),
    ),
    "forge": (
        "Unfinished Golem",
        Voice(
            "Golem, Version 0.1",
            "HELLO WORLD. GOODBYE YOU.",
            "WARNING. WARNING. I FEEL GREAT.",
            "IT WORKED... ON MY... MACHINE...",
            "ALL TESTS PASSED.",
        ),
        (
            Move("Null Punch", "quick",
                 "Its fist snaps straight at your face.",
                 "The fist was never defined. The pain is."),
            Move("Full Rebuild", "slow",
                 "It begins rebuilding its own arm, piece by piece, much bigger.",
                 "It worked on the first try. That is how you know it is evil.",
                 "The new arm is finished, and swinging!"),
            Move("Breakpoint", "trap",
                 "It freezes mid-step. It is waiting for your next move.",
                 "You moved, so it carried on. Through you."),
            Move("Merge Conflict", "slow",
                 "Its two halves start arguing about how to kill you.",
                 "Both suggestions were accepted.",
                 "The halves have reached an agreement!"),
        ),
    ),
    "haunted gallery": (
        "Curator",
        Voice(
            "Vesna, Curator of Blurred Things",
            "Do not touch the art. Become it.",
            "You are ruining the composition!",
            "Finally... a good... angle...",
            "I shall call this one 'Loser, on Stone'.",
        ),
        (
            Move("Flash", "quick",
                 "A camera flash snaps up at your eyes.",
                 "White light. You blinked in this one too."),
            Move("Heavy Frame", "slow",
                 "She starts lifting a gold frame the size of a door.",
                 "You are now mixed media.",
                 "The frame is dropping!"),
            Move("Hold Still", "trap",
                 "She raises one finger. Hold still, it says. She waits.",
                 "You ruined the shot. She ruins your ribs."),
            Move("Crop", "quick",
                 "Giant scissors lunge at your edges.",
                 "You have been cropped."),
        ),
    ),
    "choir of the dead": (
        "Conductor",
        Voice(
            "Maestro Ossian, the Last Encore",
            "From the top. Yours comes off first.",
            "LOUDER!",
            "And... rest...",
            "No encore for you.",
        ),
        (
            Move("Downbeat", "quick",
                 "The baton stabs down at you, right on the beat.",
                 "Perfect timing. Terrible lung."),
            Move("Crescendo", "slow",
                 "The choir starts to hum, low, and slowly rising.",
                 "You did not need all of those teeth.",
                 "The note is about to peak!"),
            Move("Long Pause", "trap",
                 "He lifts the baton and lets the silence hang, waiting.",
                 "You came in early. He hates that."),
            Move("Bass Drop", "slow",
                 "Somewhere below, something enormous begins to build up.",
                 "It drops. On you.",
                 "The bass is dropping!"),
        ),
    ),
    "library": (
        "Eyeless Librarian",
        Voice(
            "Sister Quill, Who Reads by Touch",
            "This is a quiet place. You will be quiet very soon.",
            "SHHHHHHHH!",
            "The end... was better... in the book...",
            "Returned, with damage.",
        ),
        (
            Move("Paper Cut", "quick",
                 "A page flicks out at your neck.",
                 "A small cut. There are a thousand more behind it."),
            Move("Overdue", "slow",
                 "She starts adding up your late fees, out loud, one by one.",
                 "You pay in blood. She does not give change.",
                 "She has reached the total!"),
            Move("Silence", "trap",
                 "She lifts a finger to her lips and waits for the smallest movement.",
                 "She heard that."),
            Move("Bookmark", "quick",
                 "A steel bookmark whips towards your chest.",
                 "Now she knows where she left you."),
        ),
    ),
    "ruin": (
        "Nameless Heap",
        Voice(
            "The Heap That Was Not Sorted",
            "SOMEONE WAS GOING TO CLEAN ME UP. SOMEONE NEVER CAME.",
            "I CONTAIN EVERYTHING! I CAN FIND NOTHING!",
            "AT LAST... TIDY...",
            "THERE IS ALWAYS ROOM FOR ONE MORE.",
        ),
        (
            Move("Loose Junk", "quick",
                 "A chunk of junk shoots out of the heap at you.",
                 "It has no idea what it threw. It still hit you."),
            Move("Landslide", "slow",
                 "The heap starts to lean over you, a little further each second.",
                 "You are now part of the collection.",
                 "The heap is collapsing on you!"),
            Move("Play Dead", "trap",
                 "The heap goes completely still. It is waiting for something.",
                 "It was not dead. You nearly are."),
            Move("Everything At Once", "slow",
                 "Every object in the room begins to rise.",
                 "One of those things was a piano.",
                 "It is all coming down!"),
        ),
    ),
}


def boss_for(room: Room) -> Boss | None:
    """The boss of a room, or None. The same files always give the same boss."""
    is_guarded = len(room.items) > MANY_FILES or any(
        item.size >= narrator.ARTIFACT_SIZE for item in room.items
    )
    if not is_guarded:
        return None

    title, voice, moves = BOSS_TYPES[narrator.pick_theme(room)]
    # log2 grows slowly: 1000 times more data makes a tougher boss, not one with
    # 1000 times the health.
    weight = math.log2(1 + sum(item.size for item in room.items) / narrator.MB)
    health = round(min(320, 80 + 17 * weight))
    count = len(room.items)
    known = 4 if count > MANY_FILES else 3 if count >= 10 else 2
    return Boss(
        title=title,
        health=health,
        power=min(1.4, 1 + weight / 40),
        moves=moves[:known],
        runes=health * 2,
        voice=voice,
    )
