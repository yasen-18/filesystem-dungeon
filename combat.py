"""The rules of a fight. No printing and no disk, so a 3D version can use them too.

Every attack is one of three kinds, and each has a different right answer:

  quick  lands this turn.                   Dodge.
  slow   winds up now, lands next turn.     Hit now, then dodge.
  trap   only hurts if you dodge or drink.  Hit, or wait.

Dodge a slow attack and the boss is left open: your next hit does double damage.
"""

import random
from dataclasses import dataclass

MAX_STAMINA = 10
DODGE_STAMINA = 3
STAMINA_PER_TURN = 1
STAMINA_FROM_WAITING = 4
FLASKS = 3
FLASK_HEALTH = 50
SPELL_CHARGES = 2
SPELL_DAMAGE = (30, 38)
RAGE = 1.25  # how much harder a boss hits below half health


@dataclass(frozen=True)
class Weapon:
    low: int
    high: int
    stamina: int
    note: str


WEAPONS = {
    "fists": Weapon(8, 11, 2, "Free, always with you, and slightly bruised."),
    "artifact": Weapon(36, 46, 6, "Colossal. One swing and you need a sit-down."),
    "contraption": Weapon(4, 34, 3, "Goblin work. It does whatever it wants."),
    "crate": Weapon(19, 25, 4, "You swing the whole box."),
    "rune": Weapon(15, 19, 3, "Sharp, quick, and nobody knows why it works."),
    "tome": Weapon(14, 18, 3, "Knowledge hurts. Mostly on the corners."),
    "vision": Weapon(12, 22, 3, "Some scenes hit harder than others."),
    "portrait": Weapon(11, 14, 2, "Light, and the frame has corners."),
    "song": Weapon(12, 15, 2, "Loud enough to bruise."),
    "trinket": Weapon(9, 16, 2, "Nobody knows what it is. It is pointy."),
    "husk": Weapon(1, 1, 1, "Empty. You are hitting a legend with nothing."),
}


@dataclass(frozen=True)
class Move:
    name: str
    kind: str  # "quick", "slow" or "trap"
    warning: str
    hit: str
    release: str = ""  # slow attacks only: the warning on the turn it lands


@dataclass(frozen=True)
class Voice:
    """What a boss is called and what it says."""
    name: str
    intro: str
    half: str
    fall: str
    triumph: str


@dataclass(frozen=True)
class Boss:
    title: str
    health: int
    power: float
    moves: tuple[Move, ...]
    runes: int
    voice: Voice


DAMAGE = {"quick": 20, "slow": 46, "trap": 28}


class Fight:
    def __init__(self, boss: Boss, weapon: str = "fists", spell: bool = False,
                 level: int = 1, rng=random):
        self.boss = boss
        self.weapon = WEAPONS[weapon]
        self.bonus = 2 * (level - 1)
        self.rng = rng

        self.max_health = self.health = 100 + 10 * (level - 1)
        self.stamina = MAX_STAMINA
        self.flasks = FLASKS
        self.spells = SPELL_CHARGES if spell else 0

        self.boss_health = boss.health
        self.falling = False  # True on the turn a slow attack lands
        self.move: Move | None = rng.choice(boss.moves)  # None: the boss is open

    @property
    def won(self) -> bool:
        return self.boss_health <= 0

    @property
    def lost(self) -> bool:
        return self.health <= 0

    @property
    def enraged(self) -> bool:
        return self.boss_health * 2 <= self.boss.health

    @property
    def warning(self) -> str:
        """What the player sees before choosing. The whole game is reading this."""
        if self.move is None:
            return "It overreached, and now it is wide open. Hurt it."
        return self.move.release if self.falling else self.move.warning

    def act(self, action: str) -> list[str]:
        """Play one turn and return what happened."""
        problem = self._problem(action)
        if problem:
            return [problem]  # costs nothing, the turn does not pass

        story = [self._player_turn(action)]
        if not self.won:
            story += self._boss_turn(action)
        self.stamina = min(MAX_STAMINA, self.stamina + STAMINA_PER_TURN)
        return story

    def _problem(self, action: str) -> str:
        if action == "strike" and self.stamina < self.weapon.stamina:
            return "Your arms refuse. Wait a turn to catch your breath."
        if action == "dodge" and self.stamina < DODGE_STAMINA:
            return "Your legs refuse. Wait a turn to catch your breath."
        if action == "heal" and self.flasks == 0:
            return "Your flasks are empty. You lick one anyway. Nothing."
        if action == "cast" and self.spells == 0:
            return "You have no spell left to cast. Equip a scroll before a fight."
        return ""

    def _player_turn(self, action: str) -> str:
        if action == "strike":
            self.stamina -= self.weapon.stamina
            return self._hurt_boss(self.weapon.low, self.weapon.high, "You hit it")
        if action == "cast":
            self.spells -= 1
            return self._hurt_boss(*SPELL_DAMAGE, "The scroll burns up and hits it")
        if action == "dodge":
            self.stamina -= DODGE_STAMINA
            return "You throw yourself sideways."
        if action == "heal":
            self.flasks -= 1
            healed = min(FLASK_HEALTH, self.max_health - self.health)
            self.health += healed
            return f"You drink. It tastes like a battery. +{healed} health."
        if action == "wait":
            self.stamina = min(MAX_STAMINA, self.stamina + STAMINA_FROM_WAITING)
            return "You catch your breath."
        raise ValueError(f"unknown action: {action}")

    def _hurt_boss(self, low: int, high: int, words: str) -> str:
        damage = self.rng.randint(low, high) + self.bonus
        if self.move is None:
            damage *= 2
            words += " where it is open"
        self.boss_health = max(0, self.boss_health - damage)
        return f"{words} for {damage}."

    def _boss_turn(self, action: str) -> list[str]:
        move = self.move
        if move is None:
            self._choose_move()
            return ["It staggers back into its stance."]

        if move.kind == "slow" and not self.falling:
            self.falling = True
            return []

        if move.kind == "trap":
            lands = action in ("dodge", "heal")
            miss = "It was waiting for you to flinch. You did not."
        else:
            lands = action != "dodge"
            miss = f"{move.name} hits the floor where you were standing."

        if lands:
            damage = round(DAMAGE[move.kind] * self.boss.power * (RAGE if self.enraged else 1))
            self.health = max(0, self.health - damage)
            story = f"{move.hit} -{damage} health."
        else:
            story = miss

        self.falling = False
        if move.kind == "slow" and not lands:
            self.move = None
        else:
            self._choose_move()
        return [story]

    def _choose_move(self) -> None:
        self.move = self.rng.choice(self.boss.moves)
