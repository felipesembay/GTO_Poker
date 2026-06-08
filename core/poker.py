"""
core/poker.py
─────────────────────────────────────────────────────────────
Abstrações fundamentais: cartas, mãos, estado de jogo, ações.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import IntEnum, auto
from itertools import combinations
from typing import Optional

# ─── Constantes ────────────────────────────────────────────────────────────────

RANKS  = "23456789TJQKA"
SUITS  = "cdhs"
DECK   = [r + s for r in RANKS for s in SUITS]

RANK_MAP = {r: i for i, r in enumerate(RANKS)}   # '2'→0 … 'A'→12

POSITION_NAMES = {
    2: ["BTN/SB", "BB"],
    3: ["BTN",    "SB",  "BB"],
    4: ["CO",     "BTN", "SB", "BB"],
    5: ["UTG",    "CO",  "BTN","SB", "BB"],
    6: ["UTG",    "MP",  "CO", "BTN","SB", "BB"],
}


# ─── Enums ─────────────────────────────────────────────────────────────────────

class Street(IntEnum):
    PREFLOP  = 0
    FLOP     = 1
    TURN     = 2
    RIVER    = 3
    SHOWDOWN = 4


class Action(IntEnum):
    FOLD  = 0
    CHECK = 1
    CALL  = 2
    RAISE = 3
    ALLIN = 4

    def short(self) -> str:
        return {0: "F", 1: "X", 2: "C", 3: "R", 4: "A"}[self.value]

    def label(self) -> str:
        return {0: "Fold", 1: "Check", 2: "Call", 3: "Raise", 4: "All-In"}[self.value]


# ─── Dataclasses ───────────────────────────────────────────────────────────────

@dataclass
class Card:
    rank: str   # '2'…'A'
    suit: str   # 'c','d','h','s'

    # ── Construção ─────────────────────────────────────────────────────────────
    @classmethod
    def from_str(cls, s: str) -> "Card":
        s = s.strip()
        if len(s) != 2:
            raise ValueError(f"String de carta inválida: '{s}'")
        r, su = s[0].upper(), s[1].lower()
        if r not in RANKS:
            raise ValueError(f"Rank inválido: '{r}'")
        if su not in SUITS:
            raise ValueError(f"Naipe inválido: '{su}'")
        return cls(rank=r, suit=su)

    def __str__(self)  -> str: return self.rank + self.suit
    def __repr__(self) -> str: return f"Card('{self}')"
    def __hash__(self) -> int: return hash(str(self))
    def __eq__(self, other) -> bool: return str(self) == str(other)

    @property
    def rank_value(self) -> int:
        return RANK_MAP[self.rank]

    @property
    def suit_symbol(self) -> str:
        return {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}[self.suit]

    @property
    def suit_color(self) -> str:
        return "red" if self.suit in ("d", "h") else "black"

    def display(self) -> str:
        return self.rank + self.suit_symbol


@dataclass
class HandRange:
    """Representação de range de mãos (ex: 'AA,KK,AKs,AQo')"""
    combos: list[tuple[Card, Card]] = field(default_factory=list)

    @classmethod
    def from_str(cls, range_str: str) -> "HandRange":
        """Parseia notação padrão: 'AA,KK,QQ,AKs,AQo,JTo+'"""
        combos: list[tuple[Card, Card]] = []
        tokens = [t.strip() for t in range_str.upper().split(",") if t.strip()]
        for token in tokens:
            combos.extend(cls._expand_token(token))
        return cls(combos=combos)

    @staticmethod
    def _expand_token(token: str) -> list[tuple[Card, Card]]:
        result = []
        plus   = token.endswith("+")
        token  = token.rstrip("+")

        if len(token) == 2:                      # par: AA, KK …
            r = token[0]
            ri = RANK_MAP[r]
            if plus:
                ranks = [RANKS[i] for i in range(ri, 13)]
            else:
                ranks = [r]
            for rr in ranks:
                suits = SUITS
                for s1, s2 in combinations(suits, 2):
                    result.append((Card(rr, s1), Card(rr, s2)))

        elif len(token) == 3:                    # AKs ou AKo
            r1, r2, stype = token[0], token[1], token[2]
            for s1 in SUITS:
                for s2 in SUITS:
                    if stype == "S" and s1 == s2:
                        result.append((Card(r1, s1), Card(r2, s2)))
                    elif stype == "O" and s1 != s2:
                        result.append((Card(r1, s1), Card(r2, s2)))
        return result

    def __len__(self) -> int: return len(self.combos)


@dataclass
class PlayerAction:
    player:  str
    action:  Action
    amount:  float = 0.0
    street:  Street = Street.PREFLOP

    def __str__(self) -> str:
        if self.amount:
            return f"{self.player}: {self.action.label()} ${self.amount:.2f}"
        return f"{self.player}: {self.action.label()}"


@dataclass
class Player:
    name:     str
    seat:     int
    stack:    float
    position: str   = ""
    cards:    list[Card] = field(default_factory=list)
    is_hero:  bool  = False
    is_active: bool = True
    invested: float = 0.0    # fichas colocadas no pot nessa mão

    def __str__(self) -> str:
        cards_str = " ".join(c.display() for c in self.cards) if self.cards else "?? ??"
        return f"[Seat {self.seat}] {self.name} ({self.position}) ${self.stack:.2f} — {cards_str}"


@dataclass
class GameState:
    """Estado completo de uma mão de poker."""

    # Identificação
    hand_id:   str  = ""
    table_name: str = ""
    timestamp: str  = ""

    # Blinds
    small_blind: float = 0.50
    big_blind:   float = 1.00

    # Jogadores
    players: list[Player] = field(default_factory=list)
    hero_seat: int = 0
    button_seat: int = 0

    # Jogo
    board:    list[Card]       = field(default_factory=list)
    street:   Street           = Street.PREFLOP
    pot:      float            = 0.0
    actions:  list[PlayerAction] = field(default_factory=list)

    # ── Propriedades derivadas ─────────────────────────────────────────────────

    @property
    def hero(self) -> Optional[Player]:
        for p in self.players:
            if p.is_hero:
                return p
        return None

    @property
    def villains(self) -> list[Player]:
        return [p for p in self.players if not p.is_hero and p.is_active]

    @property
    def active_players(self) -> list[Player]:
        return [p for p in self.players if p.is_active]

    @property
    def spr(self) -> float:
        """Stack-to-Pot Ratio do hero."""
        if not self.hero or self.pot == 0:
            return 0.0
        return self.hero.stack / self.pot

    @property
    def street_actions(self) -> list[PlayerAction]:
        return [a for a in self.actions if a.street == self.street]

    @property
    def info_set_key(self) -> str:
        """Chave canônica para lookup GTO."""
        hero = self.hero
        if not hero:
            return ""
        hand_key  = _normalize_hand(hero.cards)
        board_key = "_".join(str(c) for c in self.board)
        hist_key  = "".join(a.action.short() for a in self.street_actions)
        return f"{hand_key}|{board_key}|{hero.position}|{hist_key}|spr{self.spr:.1f}"

    def street_board(self) -> list[Card]:
        """Cartas do board na street atual."""
        if self.street == Street.FLOP:   return self.board[:3]
        if self.street == Street.TURN:   return self.board[:4]
        if self.street == Street.RIVER:  return self.board[:5]
        return []


# ─── Helpers ───────────────────────────────────────────────────────────────────

def _normalize_hand(cards: list[Card]) -> str:
    """AhKd → AKo | AhKh → AKs | independente de naipe específico."""
    if len(cards) < 2:
        return "??"
    c1, c2 = sorted(cards, key=lambda c: c.rank_value, reverse=True)
    suited  = "s" if c1.suit == c2.suit else "o"
    return f"{c1.rank}{c2.rank}{suited}"


def random_hand(exclude: list[str] | None = None) -> tuple[Card, Card]:
    """Sorteia uma mão aleatória excluindo cartas já usadas."""
    exclude = set(exclude or [])
    available = [c for c in DECK if c not in exclude]
    picked = random.sample(available, 2)
    return Card.from_str(picked[0]), Card.from_str(picked[1])


def deal_board(hero_cards: list[str],
               n: int = 5,
               existing_board: list[str] | None = None) -> list[Card]:
    """Sorteia cartas do board."""
    exclude = set(hero_cards + (existing_board or []))
    available = [c for c in DECK if c not in exclude]
    dealt = random.sample(available, n - len(existing_board or []))
    return [Card.from_str(c) for c in (existing_board or []) + dealt]
