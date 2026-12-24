"""Talks to the Windows console: which keys are held down, and drawing quickly.

Normal input() waits for Enter and never says when a key is let go. A 3D game needs
both, so this asks Windows for the raw key events. Keys only arrive while this
window is the active one.
"""

import ctypes
import os
import sys
from ctypes import wintypes

KEY_EVENT, FOCUS_EVENT = 0x01, 0x10
EXTENDED_FLAGS, PROCESSED_INPUT = 0x80, 0x01  # processed input keeps Ctrl+C working
COLOUR_CODES = 0x04

# By position on the keyboard, so WASD works even while typing in Cyrillic.
BY_POSITION = {
    0x11: "w", 0x1E: "a", 0x1F: "s", 0x20: "d", 0x12: "e", 0x21: "f", 0x22: "g",
    0x23: "h", 0x2D: "x", 0x2E: "c", 0x30: "b", 0x26: "l", 0x32: "m",
}
BY_CODE = {
    0x25: "left", 0x26: "up", 0x27: "right", 0x28: "down",
    0x1B: "esc", 0x20: "space", 0x0D: "enter", 0x09: "tab",
}
SHORTEST_HOLD = 0.12  # seconds; some terminals report a release straight away


class Keys:
    """Remembers which keys are down."""

    def __init__(self):
        self.held: dict[str, float] = {}  # key: when it stops counting as held

    def feed(self, events: list[tuple[str, bool]], now: float) -> list[str]:
        """Take in new events and return the keys that were just pressed."""
        pressed = []
        for key, is_down in events:
            if key == "lost focus":
                self.held.clear()
            elif is_down:
                # Holding a key makes Windows repeat it. Only the first one is a press.
                if self.held.get(key) != float("inf"):
                    pressed.append(key)
                self.held[key] = float("inf")
            elif key in self.held:
                self.held[key] = now + SHORTEST_HOLD
        self.held = {key: until for key, until in self.held.items() if until > now}
        return pressed


class _Key(ctypes.Structure):
    _fields_ = [
        ("is_down", wintypes.BOOL), ("repeat", wintypes.WORD), ("code", wintypes.WORD),
        ("position", wintypes.WORD), ("letter", wintypes.WCHAR), ("state", wintypes.DWORD),
    ]


class _Event(ctypes.Union):
    _fields_ = [("key", _Key), ("has_focus", wintypes.BOOL), ("space", ctypes.c_byte * 16)]


class _Record(ctypes.Structure):
    _fields_ = [("kind", wintypes.WORD), ("event", _Event)]


class Console:
    """Use with "with", so the terminal is always put back to normal afterwards."""

    def __enter__(self):
        self.windows = ctypes.WinDLL("kernel32", use_last_error=True)
        self.windows.GetStdHandle.restype = wintypes.HANDLE
        self.input = wintypes.HANDLE(self.windows.GetStdHandle(-10))
        self.output = wintypes.HANDLE(self.windows.GetStdHandle(-11))
        self.old_input, self.old_output = wintypes.DWORD(), wintypes.DWORD()
        if not (self.windows.GetConsoleMode(self.input, ctypes.byref(self.old_input))
                and self.windows.GetConsoleMode(self.output, ctypes.byref(self.old_output))):
            raise OSError("this window is not a console")
        self.windows.SetConsoleMode(self.input, EXTENDED_FLAGS | PROCESSED_INPUT)
        self.windows.SetConsoleMode(self.output, self.old_output.value | COLOUR_CODES)
        self.shown: list[str] = []
        self.shown_size = None
        # A separate screen, no cursor, no line wrapping.
        self._write("\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[2J")
        return self

    def __exit__(self, *_):
        self._write("\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l")
        self.windows.FlushConsoleInputBuffer(self.input)
        self.windows.SetConsoleMode(self.input, self.old_input)
        self.windows.SetConsoleMode(self.output, self.old_output)

    def size(self) -> tuple[int, int]:
        return tuple(os.get_terminal_size(sys.stdout.fileno()))

    def events(self) -> list[tuple[str, bool]]:
        waiting = wintypes.DWORD()
        self.windows.GetNumberOfConsoleInputEvents(self.input, ctypes.byref(waiting))
        if not waiting.value:
            return []
        records = (_Record * waiting.value)()
        count = wintypes.DWORD()
        self.windows.ReadConsoleInputW(self.input, records, waiting.value, ctypes.byref(count))
        found = []
        for record in records[:count.value]:
            if record.kind == KEY_EVENT:
                key = record.event.key
                name = (BY_CODE.get(key.code) or BY_POSITION.get(key.position)
                        or chr(key.code).lower())
                found.append((name, bool(key.is_down)))
            elif record.kind == FOCUS_EVENT and not record.event.has_focus:
                found.append(("lost focus", True))
        return found

    def draw(self, lines: list[str], size: tuple[int, int]) -> None:
        """Show these lines, sending only the ones that changed."""
        if size != self.shown_size:
            self._write("\x1b[0m\x1b[2J")
            self.shown, self.shown_size = [], size
        old = self.shown + [None] * (len(lines) - len(self.shown))
        changed = [
            f"\x1b[{row};1H{line}"
            for row, (line, before) in enumerate(zip(lines, old), start=1) if line != before
        ]
        if changed:
            # The ?2026 codes ask the terminal to show the whole frame at once.
            self._write("\x1b[?2026h" + "".join(changed) + "\x1b[0m\x1b[?2026l")
        self.shown = lines

    def _write(self, text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()
