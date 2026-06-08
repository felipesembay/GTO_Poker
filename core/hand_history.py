"""
core/hand_history.py
─────────────────────────────────────────────────────────────
Parser e Writer de Hand History no formato PokerStars.
Compatível com HoldemManager 2 (HM2) e PokerTracker 4 (PT4).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from .poker import (Action, Card, GameState, Player, PlayerAction, Street,
                    POSITION_NAMES)


# ─── Modelo de mão completa ────────────────────────────────────────────────────

@dataclass
class CompletedHand:
    """Mão finalizada, pronta para escrita no formato HH."""

    hand_id:     str
    table_name:  str
    timestamp:   datetime

    small_blind: float
    big_blind:   float
    game_type:   str = "Hold'em No Limit"

    seats:       list[Player] = field(default_factory=list)
    hero_name:   str = "Hero"

    # Streets
    preflop_actions: list[PlayerAction] = field(default_factory=list)
    flop_cards:      list[Card]         = field(default_factory=list)
    flop_actions:    list[PlayerAction] = field(default_factory=list)
    turn_card:       Optional[Card]     = None
    turn_actions:    list[PlayerAction] = field(default_factory=list)
    river_card:      Optional[Card]     = None
    river_actions:   list[PlayerAction] = field(default_factory=list)

    # Resultado
    showdown:   dict[str, list[Card]] = field(default_factory=dict)  # nome → cartas
    winners:    dict[str, float]      = field(default_factory=dict)  # nome → ganho
    rake:       float = 0.0
    total_pot:  float = 0.0

    button_seat: int = 1

    @property
    def board(self) -> list[Card]:
        b = list(self.flop_cards)
        if self.turn_card:  b.append(self.turn_card)
        if self.river_card: b.append(self.river_card)
        return b


# ─── Parser ───────────────────────────────────────────────────────────────────

class HandHistoryParser:
    """
    Parseia arquivos de hand history no formato PokerStars.
    Suporta exportações do HM2, PT4 e do próprio PokerStars.
    """

    # Padrões regex
    _RE_HAND_START  = re.compile(
        r"PokerStars Hand #(\d+).*?\((\$[\d.]+)/(\$[\d.]+).*?\).*?(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})"
    )
    _RE_TABLE       = re.compile(r"Table '(.+?)' (\d+)-max Seat #(\d+)")
    _RE_SEAT        = re.compile(r"Seat (\d+): (.+?) \(\$?([\d.]+) in chips\)")
    _RE_DEALT       = re.compile(r"Dealt to (.+?) \[(.+?)\]")
    _RE_ACTION      = re.compile(
        r"(.+?): (folds|checks|calls|bets|raises)(?: \$?([\d.]+))?(?: to \$?([\d.]+))?"
    )
    _RE_FLOP        = re.compile(r"\*\*\* FLOP \*\*\* \[(.+?)\]")
    _RE_TURN        = re.compile(r"\*\*\* TURN \*\*\* \[.+?\] \[(.+?)\]")
    _RE_RIVER       = re.compile(r"\*\*\* RIVER \*\*\* \[.+?\] \[(.+?)\]")
    _RE_SHOWDOWN    = re.compile(r"(.+?): shows \[(.+?)\]")
    _RE_COLLECTED   = re.compile(r"(.+?) collected \$([\d.]+) from (?:main |side )?pot")
    _RE_TOTAL_POT   = re.compile(r"Total pot \$([\d.]+).*?\| Rake \$([\d.]+)")
    _RE_BUTTON      = re.compile(r"Seat #(\d+) is the button")

    def parse_file(self, filepath: str | Path) -> list[CompletedHand]:
        """Parseia um arquivo HH — detecta automaticamente formato PokerStars ou WPN."""
        text  = Path(filepath).read_text(encoding="utf-8", errors="replace")
        first = text.lstrip()[:60]

        if first.startswith("*****"):
            blocks = self._split_hands_wpn(text)
            parser = self._parse_wpn_block
        else:
            blocks = self._split_hands(text)
            parser = self._parse_block

        hands = []
        for block in blocks:
            try:
                hand = parser(block)
                if hand:
                    hands.append(hand)
            except Exception as e:
                print(f"[Parser] Erro ao parsear mão: {e}")
        return hands

    def _split_hands(self, text: str) -> list[str]:
        pattern = re.compile(r"(?=PokerStars Hand #)", re.MULTILINE)
        parts   = pattern.split(text)
        return [p.strip() for p in parts if p.strip()]

    # ── WPN / Winning Poker Network format ────────────────────────────────────

    def _split_hands_wpn(self, text: str) -> list[str]:
        pattern = re.compile(r"(?=\*\*\*\*\* Hand History For Game)", re.MULTILINE)
        parts   = pattern.split(text)
        return [p.strip() for p in parts if p.strip()]

    def _parse_wpn_block(self, block: str) -> Optional[CompletedHand]:
        lines = block.split("\n")
        if not lines:
            return None

        # Hand ID
        m_id = re.match(r"\*\*\*\*\* Hand History For Game (\S+) \*\*\*\*\*", lines[0].strip())
        if not m_id:
            return None
        hand_id = m_id.group(1)

        # Blinds + date (line 1)
        sb = bb = 0.0
        timestamp = datetime.now()
        if len(lines) > 1:
            m_bl = re.search(
                r"(\d+)/(\d+).*?-\s*(\w{3} \w{3}\s+\d{1,2} \d{2}:\d{2}:\d{2} [A-Z]{2,5} \d{4})",
                lines[1]
            )
            if m_bl:
                sb = float(m_bl.group(1))
                bb = float(m_bl.group(2))
                ts_raw   = m_bl.group(3)
                ts_clean = re.sub(r" [A-Z]{2,5} ", " ", ts_raw).strip()
                try:
                    timestamp = datetime.strptime(ts_clean, "%a %b %d %H:%M:%S %Y")
                except ValueError:
                    pass

        # Table + button
        table_name  = "Unknown"
        button_seat = 1
        for line in lines[:6]:
            m_t = re.search(r"Table \((\d+)\) Table #(\d+).*Seat (\d+) is the button", line)
            if m_t:
                table_name  = f"Table {m_t.group(1)}-{m_t.group(2)}"
                button_seat = int(m_t.group(3))
                break

        # Seats
        seats: list[Player] = []
        for line in lines:
            m_s = re.match(r"Seat (\d+): (\S+) \((\d+)\)\s*$", line.strip())
            if m_s:
                name = m_s.group(2)
                seats.append(Player(
                    name    = name,
                    seat    = int(m_s.group(1)),
                    stack   = float(m_s.group(3)),
                    is_hero = (name == "Hero"),
                ))

        # State-machine parse
        section    = "ante"
        preflop_a  : list[PlayerAction] = []
        flop_cards : list[Card]         = []
        flop_a     : list[PlayerAction] = []
        turn_card  : Optional[Card]     = None
        turn_a     : list[PlayerAction] = []
        river_card : Optional[Card]     = None
        river_a    : list[PlayerAction] = []
        hero_cards : list[Card]         = []
        showdown   : dict[str, list[Card]] = {}
        winners    : dict[str, float]      = {}
        total_pot  = 0.0
        acts_map   = {"preflop": preflop_a, "flop": flop_a, "turn": turn_a, "river": river_a}

        for line in lines:
            raw = line.strip()

            if "** Dealing down cards **" in raw:
                section = "preflop"
                continue
            if "** Dealing Flop **" in raw:
                m = re.search(r"\[ (.+?) \]", raw)
                if m:
                    for cs in re.split(r"[,\s]+", m.group(1)):
                        cs = cs.strip()
                        if cs:
                            try: flop_cards.append(Card.from_str(cs))
                            except: pass
                section = "flop"
                continue
            if "** Dealing Turn **" in raw:
                m = re.search(r"\[ (.+?) \]", raw)
                if m:
                    cs = m.group(1).replace(",", "").strip()
                    try: turn_card = Card.from_str(cs)
                    except: pass
                section = "turn"
                continue
            if "** Dealing River **" in raw:
                m = re.search(r"\[ (.+?) \]", raw)
                if m:
                    cs = m.group(1).replace(",", "").strip()
                    try: river_card = Card.from_str(cs)
                    except: pass
                section = "river"
                continue
            if "** Summary **" in raw:
                section = "summary"
                continue

            # Hero hole cards
            if section == "preflop":
                m_d = re.match(r"Dealt to (\S+) \[ (.+?) \]", raw)
                if m_d:
                    dealt_name = m_d.group(1)
                    for cs in re.split(r"[,\s]+", m_d.group(2)):
                        cs = cs.strip()
                        if cs:
                            try: hero_cards.append(Card.from_str(cs))
                            except: pass
                    for seat in seats:
                        if seat.name == dealt_name:
                            seat.cards   = hero_cards
                            seat.is_hero = True
                    continue

            # Summary section
            if section == "summary":
                for pm in re.finditer(r"(?:Main Pot|Side Pot \d+): (\d+)", raw):
                    total_pot += float(pm.group(1))

                m_w = re.search(r"^(\S+) balance \d+.*?collected (\d+)", raw)
                if m_w:
                    winners[m_w.group(1)] = float(m_w.group(2))

                # Showdown cards embedded in balance line: "Hero balance 0, lost 899196[ Kh, 2h ] [...]"
                m_nm = re.match(r"^(\S+) balance", raw)
                cards_brackets = re.findall(r"\[ ([A-Za-z0-9]+),\s*([A-Za-z0-9]+) \]", raw)
                if m_nm and cards_brackets:
                    name = m_nm.group(1)
                    hc   = []
                    c1, c2 = cards_brackets[0]
                    for cs in (c1, c2):
                        try: hc.append(Card.from_str(cs))
                        except: pass
                    if hc:
                        showdown[name] = hc
                        for seat in seats:
                            if seat.name == name and not seat.cards:
                                seat.cards = hc
                continue

            # Actions
            if section in acts_map:
                act = self._parse_wpn_action(raw, section)
                if act:
                    acts_map[section].append(act)

        return CompletedHand(
            hand_id          = hand_id,
            table_name       = table_name,
            timestamp        = timestamp,
            small_blind      = sb,
            big_blind        = bb,
            seats            = seats,
            button_seat      = button_seat,
            preflop_actions  = preflop_a,
            flop_cards       = flop_cards,
            flop_actions     = flop_a,
            turn_card        = turn_card,
            turn_actions     = turn_a,
            river_card       = river_card,
            river_actions    = river_a,
            showdown         = showdown,
            winners          = winners,
            rake             = 0.0,
            total_pot        = total_pot,
        )

    def _parse_wpn_action(self, line: str, section: str) -> Optional[PlayerAction]:
        street_map = {
            "preflop": Street.PREFLOP,
            "flop":    Street.FLOP,
            "turn":    Street.TURN,
            "river":   Street.RIVER,
        }
        street = street_map.get(section, Street.PREFLOP)

        m = re.match(r"^(\S+) folds\s*$", line)
        if m:
            return PlayerAction(player=m.group(1), action=Action.FOLD, amount=0.0, street=street)

        m = re.match(r"^(\S+) checks\s*$", line)
        if m:
            return PlayerAction(player=m.group(1), action=Action.CHECK, amount=0.0, street=street)

        m = re.match(r"^(\S+) calls \((\d+)\)", line)
        if m:
            return PlayerAction(player=m.group(1), action=Action.CALL, amount=float(m.group(2)), street=street)

        m = re.match(r"^(\S+) raises (\d+) to (\d+)", line)
        if m:
            return PlayerAction(player=m.group(1), action=Action.RAISE, amount=float(m.group(3)), street=street)

        m = re.match(r"^(\S+) bets \((\d+)\)", line)
        if m:
            return PlayerAction(player=m.group(1), action=Action.RAISE, amount=float(m.group(2)), street=street)

        return None

    def _parse_block(self, block: str) -> Optional[CompletedHand]:
        lines = block.split("\n")

        # Header
        m = self._RE_HAND_START.search(lines[0])
        if not m:
            return None

        hand_id = m.group(1)
        sb      = float(m.group(2).replace("$", ""))
        bb      = float(m.group(3).replace("$", ""))
        ts_str  = m.group(4)

        try:
            timestamp = datetime.strptime(ts_str, "%Y/%m/%d %H:%M:%S")
        except ValueError:
            timestamp = datetime.now()

        # Table
        table_name   = "Unknown"
        button_seat  = 1
        m_table = self._RE_TABLE.search(block)
        if m_table:
            table_name  = m_table.group(1)
            button_seat = int(m_table.group(3))

        # Seats
        seats: list[Player] = []
        for line in lines:
            m_seat = self._RE_SEAT.match(line.strip())
            if m_seat:
                seats.append(Player(
                    name   = m_seat.group(2).strip(),
                    seat   = int(m_seat.group(1)),
                    stack  = float(m_seat.group(3)),
                    is_hero= m_seat.group(2).strip() == "Hero",
                ))

        # Cartas do Hero
        hero_cards: list[Card] = []
        m_dealt = self._RE_DEALT.search(block)
        if m_dealt:
            hero_name = m_dealt.group(1).strip()
            for s in m_dealt.group(2).split():
                try: hero_cards.append(Card.from_str(s))
                except: pass
            for p in seats:
                if p.name == hero_name:
                    p.cards   = hero_cards
                    p.is_hero = True

        # Streets
        sections = self._split_sections(block)

        preflop_acts = self._parse_actions(sections.get("preflop", ""), Street.PREFLOP)
        flop_cards   = self._parse_flop_cards(sections.get("flop", ""))
        flop_acts    = self._parse_actions(sections.get("flop",    ""), Street.FLOP)
        turn_card    = self._parse_single_card(sections.get("turn",  ""), "turn")
        turn_acts    = self._parse_actions(sections.get("turn",   ""), Street.TURN)
        river_card   = self._parse_single_card(sections.get("river", ""), "river")
        river_acts   = self._parse_actions(sections.get("river",  ""), Street.RIVER)

        # Showdown e resultado
        showdown: dict[str, list[Card]] = {}
        for m_sd in self._RE_SHOWDOWN.finditer(block):
            name  = m_sd.group(1).strip()
            cards = [Card.from_str(s) for s in m_sd.group(2).split() if len(s) == 2]
            showdown[name] = cards

        winners: dict[str, float] = {}
        for m_w in self._RE_COLLECTED.finditer(block):
            winners[m_w.group(1).strip()] = float(m_w.group(2))

        rake = total_pot = 0.0
        m_pot = self._RE_TOTAL_POT.search(block)
        if m_pot:
            total_pot = float(m_pot.group(1))
            rake      = float(m_pot.group(2))

        return CompletedHand(
            hand_id         = hand_id,
            table_name      = table_name,
            timestamp       = timestamp,
            small_blind     = sb,
            big_blind       = bb,
            seats           = seats,
            button_seat     = button_seat,
            preflop_actions = preflop_acts,
            flop_cards      = flop_cards,
            flop_actions    = flop_acts,
            turn_card       = turn_card,
            turn_actions    = turn_acts,
            river_card      = river_card,
            river_actions   = river_acts,
            showdown        = showdown,
            winners         = winners,
            rake            = rake,
            total_pot       = total_pot,
        )

    def _split_sections(self, block: str) -> dict[str, str]:
        sections: dict[str, str] = {}
        current = "preflop"
        current_lines: list[str] = []

        markers = {
            "*** HOLE CARDS ***":  "preflop",
            "*** FLOP ***":        "flop",
            "*** TURN ***":        "turn",
            "*** RIVER ***":       "river",
            "*** SHOW DOWN ***":   "showdown",
            "*** SUMMARY ***":     "summary",
        }

        for line in block.split("\n"):
            for marker, name in markers.items():
                if marker in line:
                    sections[current] = "\n".join(current_lines)
                    current      = name
                    current_lines = [line]
                    break
            else:
                current_lines.append(line)

        sections[current] = "\n".join(current_lines)
        return sections

    def _parse_actions(self, section: str, street: Street) -> list[PlayerAction]:
        actions: list[PlayerAction] = []
        action_map = {
            "folds":  Action.FOLD,
            "checks": Action.CHECK,
            "calls":  Action.CALL,
            "bets":   Action.RAISE,
            "raises": Action.RAISE,
        }
        for line in section.split("\n"):
            m = self._RE_ACTION.match(line.strip())
            if m:
                player_name = m.group(1).strip()
                act_str     = m.group(2)
                amount_str  = m.group(4) or m.group(3) or "0"
                try: amount = float(amount_str)
                except: amount = 0.0

                actions.append(PlayerAction(
                    player = player_name,
                    action = action_map.get(act_str, Action.CALL),
                    amount = amount,
                    street = street,
                ))
        return actions

    def _parse_flop_cards(self, section: str) -> list[Card]:
        m = self._RE_FLOP.search(section)
        if not m: return []
        return [Card.from_str(s) for s in m.group(1).split() if len(s) == 2]

    def _parse_single_card(self, section: str, street_name: str) -> Optional[Card]:
        pattern = self._RE_TURN if street_name == "turn" else self._RE_RIVER
        m = pattern.search(section)
        if not m: return None
        s = m.group(1).strip()
        return Card.from_str(s) if len(s) == 2 else None


# ─── Writer ───────────────────────────────────────────────────────────────────

class HandHistoryWriter:
    """
    Escreve mãos no formato PokerStars, compatível com HM2/PT4.
    Monitora pasta para que o HM2 detecte automaticamente.
    """

    def __init__(self, output_dir: str | Path, hero_name: str = "Hero"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.hero_name  = hero_name
        self._session_file: Optional[Path] = None
        self._hand_counter = 0

    def start_session(self):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        self._session_file = self.output_dir / f"HH_{ts}.txt"
        self._hand_counter = 0

    def write_hand(self, hand: CompletedHand) -> str:
        """Serializa a mão e escreve no arquivo de sessão."""
        hh_text = self._serialize(hand)

        if not self._session_file:
            self.start_session()

        with open(self._session_file, "a", encoding="utf-8") as f:
            f.write(hh_text + "\n\n")

        self._hand_counter += 1
        return hh_text

    def write_game_state(self, state: GameState) -> Optional[str]:
        """Converte GameState → CompletedHand e escreve."""
        hand = self._state_to_completed(state)
        if hand:
            return self.write_hand(hand)
        return None

    def _state_to_completed(self, state: GameState) -> Optional[CompletedHand]:
        if not state.hero:
            return None

        hand_id = state.hand_id or str(uuid.uuid4().int)[:12]
        flop    = state.board[:3] if len(state.board) >= 3 else []
        turn    = state.board[3]  if len(state.board) >= 4 else None
        river   = state.board[4]  if len(state.board) >= 5 else None

        def filter_street(street: Street) -> list[PlayerAction]:
            return [a for a in state.actions if a.street == street]

        pot = state.pot
        rake = round(pot * 0.05, 2)  # rake estimado 5%

        return CompletedHand(
            hand_id          = hand_id,
            table_name       = state.table_name or "GTO Table",
            timestamp        = datetime.now(),
            small_blind      = state.small_blind,
            big_blind        = state.big_blind,
            seats            = state.players,
            button_seat      = state.button_seat,
            preflop_actions  = filter_street(Street.PREFLOP),
            flop_cards       = flop,
            flop_actions     = filter_street(Street.FLOP),
            turn_card        = turn,
            turn_actions     = filter_street(Street.TURN),
            river_card       = river,
            river_actions    = filter_street(Street.RIVER),
            total_pot        = pot,
            rake             = rake,
        )

    def _serialize(self, hand: CompletedHand) -> str:
        lines: list[str] = []
        ts = hand.timestamp.strftime("%Y/%m/%d %H:%M:%S ET")

        # ── Header ──────────────────────────────────────────────────────────
        lines.append(
            f"PokerStars Hand #{hand.hand_id}: {hand.game_type} "
            f"(${hand.small_blind:.2f}/${hand.big_blind:.2f} USD) - {ts}"
        )
        lines.append(
            f"Table '{hand.table_name}' {len(hand.seats)}-max "
            f"Seat #{hand.button_seat} is the button"
        )

        # ── Assentos ────────────────────────────────────────────────────────
        for p in hand.seats:
            lines.append(f"Seat {p.seat}: {p.name} (${p.stack:.2f} in chips)")

        # ── Blinds ──────────────────────────────────────────────────────────
        if len(hand.seats) >= 2:
            sb_player = hand.seats[0].name
            bb_player = hand.seats[1].name if len(hand.seats) > 1 else hand.seats[0].name
            lines.append(f"{sb_player}: posts small blind ${hand.small_blind:.2f}")
            lines.append(f"{bb_player}: posts big blind ${hand.big_blind:.2f}")

        # ── Cartas do hero ───────────────────────────────────────────────────
        lines.append("*** HOLE CARDS ***")
        for p in hand.seats:
            if p.is_hero and p.cards:
                cards_str = " ".join(str(c) for c in p.cards)
                lines.append(f"Dealt to {p.name} [{cards_str}]")

        for act in hand.preflop_actions:
            lines.append(self._fmt_action(act))

        # ── Flop ────────────────────────────────────────────────────────────
        if hand.flop_cards:
            cards_str = " ".join(str(c) for c in hand.flop_cards)
            lines.append(f"*** FLOP *** [{cards_str}]")
            for act in hand.flop_actions:
                lines.append(self._fmt_action(act))

        # ── Turn ────────────────────────────────────────────────────────────
        if hand.turn_card:
            flop_str = " ".join(str(c) for c in hand.flop_cards)
            lines.append(f"*** TURN *** [{flop_str}] [{hand.turn_card}]")
            for act in hand.turn_actions:
                lines.append(self._fmt_action(act))

        # ── River ───────────────────────────────────────────────────────────
        if hand.river_card:
            flop_str = " ".join(str(c) for c in hand.flop_cards)
            turn_str = str(hand.turn_card) if hand.turn_card else ""
            lines.append(f"*** RIVER *** [{flop_str} {turn_str}] [{hand.river_card}]")
            for act in hand.river_actions:
                lines.append(self._fmt_action(act))

        # ── Showdown ────────────────────────────────────────────────────────
        if hand.showdown:
            lines.append("*** SHOW DOWN ***")
            for name, cards in hand.showdown.items():
                cards_str = " ".join(str(c) for c in cards)
                lines.append(f"{name}: shows [{cards_str}]")

        # ── Sumário ─────────────────────────────────────────────────────────
        lines.append("*** SUMMARY ***")
        lines.append(
            f"Total pot ${hand.total_pot:.2f} | Rake ${hand.rake:.2f}"
        )
        board = hand.board
        if board:
            board_str = " ".join(str(c) for c in board)
            lines.append(f"Board [{board_str}]")

        for name, amount in hand.winners.items():
            lines.append(f"Seat X: {name} collected (${amount:.2f})")

        return "\n".join(lines)

    def _fmt_action(self, act: PlayerAction) -> str:
        if act.action == Action.FOLD:
            return f"{act.player}: folds"
        elif act.action == Action.CHECK:
            return f"{act.player}: checks"
        elif act.action == Action.CALL:
            return f"{act.player}: calls ${act.amount:.2f}"
        elif act.action == Action.RAISE:
            return f"{act.player}: raises ${act.amount:.2f} to ${act.amount:.2f}"
        elif act.action == Action.ALLIN:
            return f"{act.player}: raises ${act.amount:.2f} to ${act.amount:.2f} and is all-in"
        return f"{act.player}: {act.action.label()}"
