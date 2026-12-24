# Filesystem Dungeon

Your folders are rooms. Your files are loot. Your Downloads folder is a goblin market, and something lives in it.

A 3D dungeon crawler that runs in the terminal, written in plain Python with nothing to install.

![The Goblin King guarding a Downloads folder](screenshots/boss.png)

![The entrance, with doors named after folders](screenshots/entrance.png)

## Is it safe?

Yes. The game only looks at names, sizes and dates.

- It never opens, changes, moves or deletes your files. Beating a boss does nothing to the real file.
- It never leaves the folder you pick. Links that lead outside become sealed doors.
- Hidden files are not shown. Names that look private, such as passwords and keys, become sealed chests, and their names are never displayed or sent anywhere.

## Play

You need Python 3.12 or newer. The 3D view needs Windows. There is also a text version, which has only been tested on Windows so far.

```
python make_sample.py    # builds a fake folder to practise in
python game.py           # press Enter to explore it
```

To explore a real folder:

```
python game.py "C:\path\to\folder"
```

| Option | What it does |
|---|---|
| `--no-claude` | Uses the built-in descriptions and sends nothing |
| `--text` | The classic version, where you type commands |
| `--new-game` | Starts again with a new hero |

### Controls

| Key | Action |
|---|---|
| WASD or arrows | Move and turn |
| E | Open a door, inspect loot, fight a boss, level up at the fire |
| G | Equip the loot in front of you |
| B | Go back a room |
| M, Tab, H | Map, hero, help |
| Esc twice | Leave |

### Fighting

Read the warning before you act.

| The boss... | You should... |
|---|---|
| moves fast | dodge now |
| is building something up | hit now, then dodge when it lands |
| holds still and waits | hit it, and do not dodge or drink |

Rooms with more than 30 files, or a file of 50 MB or more, have a boss. Files are gear: huge ones are slow, heavy weapons, and small config files are spells.

## Who writes the descriptions?

If [Claude Code](https://claude.com/claude-code) is installed, the game asks Claude to describe each new room, item and boss. It sends names, sizes and dates, never what is inside a file. This uses a little of your Claude plan. Answers are saved, so a room is only described again when something in it changes.

Without Claude Code, or with `--no-claude`, the game uses its own built-in lines.

Your hero and the saved descriptions are kept in `%LOCALAPPDATA%\filesystem-dungeon`.

## How it works

| File | Job |
|---|---|
| `gatekeeper.py` | The only code that looks at the dungeon folder. All the safety rules are here |
| `scribe.py` | The only code that talks to Claude |
| `narrator.py` | Themes, item types and built-in descriptions |
| `combat.py`, `bosses.py` | The rules of a fight, and who you fight |
| `savefile.py` | Remembers your hero |
| `game.py` | Starts the game, and the text version |
| `game3d.py` | The 3D version |
| `maze.py`, `render.py`, `art.py` | Floor plans, raycasting, and sprites drawn with letters |
| `console.py` | Keyboard and fast drawing on Windows |

Run the tests with `python -m unittest`. One of them walks a robot through a whole dungeon and checks that no file was opened or changed.
