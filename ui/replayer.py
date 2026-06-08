"""
ui/replayer.py
Hand replayer: visual poker table + GTO range grid.
"""
from __future__ import annotations
import math
from typing import Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QFontMetrics, QPainter, QPen, QBrush, QRadialGradient,
)
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from core.hand_history import CompletedHand
from core.poker import Action, Card, PlayerAction, Street, RANKS
from core.cfr import HoldemCFR

# ── colours ──────────────────────────────────────────────────────────────────
DARK_BG      = "#0d0f14"
DARK_SURFACE = "#161a22"
DARK_PANEL   = "#1d2230"
DARK_BORDER  = "#2a3040"
ACCENT_GREEN = "#00e5a0"
ACCENT_BLUE  = "#3d8ef0"
ACCENT_RED   = "#f03d5f"
ACCENT_YELLOW= "#f5c842"
TEXT_PRIMARY = "#e8eaf0"
TEXT_MUTED   = "#6b7280"

C_RAISE = (232, 184,   0)
C_CALL  = (  0, 200, 120)
C_FOLD  = ( 26,  32,  48)

RANKS_DESC = list(reversed(RANKS))   # A K Q J T 9 8 7 6 5 4 3 2

_POS = {
    2: ["BTN/SB","BB"],
    3: ["BTN","SB","BB"],
    4: ["BTN","SB","BB","CO"],
    5: ["BTN","SB","BB","UTG","CO"],
    6: ["BTN","SB","BB","UTG","HJ","CO"],
    7: ["BTN","SB","BB","UTG","UTG+1","HJ","CO"],
    8: ["BTN","SB","BB","UTG","UTG+1","UTG+2","HJ","CO"],
    9: ["BTN","SB","BB","UTG","UTG+1","UTG+2","UTG+3","HJ","CO"],
}

# Hero always at bottom (90°), others clockwise (screen Y-down: CW = increasing angle)
_HERO_ANGLES = {
    2: [90, 270],
    3: [90, 210, 330],
    4: [90, 180, 270, 0],
    5: [90, 162, 234, 306, 18],
    6: [90, 150, 210, 270, 330, 30],
    7: [90, 141, 192, 243, 294, 345, 36],
    8: [90, 135, 180, 225, 270, 315, 0, 45],
    9: [90, 130, 170, 210, 250, 290, 330, 10, 50],
}

_SUIT_SYM = {"c":"♣","d":"♦","h":"♥","s":"♠"}
_SUIT_RED  = QColor("#C0392B")
_SUIT_BLK  = QColor("#111111")


# ── helpers ───────────────────────────────────────────────────────────────────

def _cell_hand(r: int, c: int) -> str:
    ra, ca = RANKS_DESC[r], RANKS_DESC[c]
    if r == c: return ra + ra
    if r < c:  return ra + ca + "s"
    return ca + ra + "o"


def _normalize(cards: list[Card]) -> str:
    if len(cards) < 2: return "??"
    r0, r1 = RANKS.index(cards[0].rank), RANKS.index(cards[1].rank)
    hi, lo = (cards[0], cards[1]) if r0 >= r1 else (cards[1], cards[0])
    if hi.rank == lo.rank: return hi.rank + lo.rank
    return hi.rank + lo.rank + ("s" if hi.suit == lo.suit else "o")


def _mix(strat: dict) -> QColor:
    rf = strat.get("Raise",0) + strat.get("All-In",0)
    cf = strat.get("Call",0)  + strat.get("Check",0)
    ff = strat.get("Fold",0)
    t  = rf + cf + ff
    if t < 0.01: return QColor(*C_FOLD)
    rf /= t; cf /= t; ff /= t
    r = int(C_RAISE[0]*rf + C_CALL[0]*cf + C_FOLD[0]*ff)
    g = int(C_RAISE[1]*rf + C_CALL[1]*cf + C_FOLD[1]*ff)
    b = int(C_RAISE[2]*rf + C_CALL[2]*cf + C_FOLD[2]*ff)
    return QColor(max(0,min(255,r)), max(0,min(255,g)), max(0,min(255,b)))


def _act_color(a: Action) -> str:
    return {Action.FOLD:ACCENT_RED, Action.CHECK:ACCENT_BLUE,
            Action.CALL:ACCENT_GREEN, Action.RAISE:ACCENT_YELLOW,
            Action.ALLIN:"#ff6b35"}.get(a, TEXT_MUTED)


# ── range worker ──────────────────────────────────────────────────────────────

class RangeWorker(QThread):
    finished = pyqtSignal(dict)

    def __init__(self, position: str, street: str, board: list[str]):
        super().__init__()
        self._pos, self._st, self._bd = position, street, board

    def run(self):
        try:
            solver = HoldemCFR()
            out: dict[str, dict] = {}
            for r in range(13):
                for c in range(13):
                    h = _cell_hand(r, c)
                    try:
                        sr = solver.get_strategy_for_spot(h, self._bd, self._pos, self._st)
                        out[h] = dict(sr.strategy)
                    except Exception:
                        out[h] = {"Fold": 1.0}
            self.finished.emit(out)
        except Exception:
            self.finished.emit({})


# ── range grid ────────────────────────────────────────────────────────────────

_CS = 26   # cell size px

class RangeGridWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._strats:    dict[str, dict]       = {}
        self._hero_hand: str                   = ""
        self._loading:   bool                  = False
        self._worker:    Optional[RangeWorker] = None
        self.setFixedSize(13 * _CS + 2, 13 * _CS + 2)

    def load_range(self, position: str, street: str, board: list[str], hero: str = ""):
        self._hero_hand = hero
        self._strats    = {}
        self._loading   = True
        self.update()
        if self._worker and self._worker.isRunning():
            self._worker.quit()
        self._worker = RangeWorker(position, street, board)
        self._worker.finished.connect(self._done)
        self._worker.start()

    def set_hero(self, hand: str):
        self._hero_hand = hand
        self.update()

    def _done(self, data: dict):
        self._strats  = data
        self._loading = False
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f  = QFont("Arial", 7, QFont.Weight.Bold)
        fm = QFontMetrics(f)
        p.setFont(f)

        if self._loading:
            p.setPen(QColor(TEXT_MUTED))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "calculando…")
            return

        for r in range(13):
            for c in range(13):
                hand = _cell_hand(r, c)
                x, y = c * _CS + 1, r * _CS + 1
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(_mix(self._strats.get(hand, {}))))
                p.drawRect(x, y, _CS - 1, _CS - 1)

                if hand == self._hero_hand:
                    p.setPen(QPen(QColor(ACCENT_BLUE), 2))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRect(x + 1, y + 1, _CS - 3, _CS - 3)

                tw = fm.horizontalAdvance(hand)
                p.setPen(QColor("#FFFFFF"))
                p.drawText(x + (_CS - tw) // 2,
                           y + (_CS + fm.ascent() - fm.descent()) // 2, hand)


# ── poker table ───────────────────────────────────────────────────────────────

class PokerTableWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._hand:   Optional[CompletedHand] = None
        self._step:   int                     = 0
        self._events: list[dict]              = []
        self.setMinimumSize(440, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet(f"background: {DARK_BG};")

    def set_hand(self, hand: CompletedHand, step: int = 0):
        self._hand   = hand
        self._events = self._build_events(hand)
        self._step   = max(0, min(step, len(self._events) - 1))
        self.update()

    def set_step(self, step: int):
        self._step = max(0, min(step, len(self._events) - 1))
        self.update()

    def total_steps(self) -> int:
        return len(self._events)

    def step_label(self) -> str:
        if not self._events: return ""
        return self._events[min(self._step, len(self._events)-1)].get("label","")

    # ── event list ────────────────────────────────────────────────────────────

    def _build_events(self, h: CompletedHand) -> list[dict]:
        evs = [{"type":"deal","label":"Pré-flop","board":[]}]
        for a in h.preflop_actions:
            evs.append({"type":"action","label":"Pré-flop","action":a,"board":[]})
        if h.flop_cards:
            b2 = list(h.flop_cards)
            evs.append({"type":"street","label":"Flop","board":b2})
            for a in h.flop_actions:
                evs.append({"type":"action","label":"Flop","action":a,"board":b2})
        if h.turn_card:
            b3 = list(h.flop_cards) + [h.turn_card]
            evs.append({"type":"street","label":"Turn","board":b3})
            for a in h.turn_actions:
                evs.append({"type":"action","label":"Turn","action":a,"board":b3})
        if h.river_card:
            b4 = list(h.flop_cards) + ([h.turn_card] if h.turn_card else []) + [h.river_card]
            evs.append({"type":"street","label":"River","board":b4})
            for a in h.river_actions:
                evs.append({"type":"action","label":"River","action":a,"board":b4})
        final_board = (list(h.flop_cards)
                       + ([h.turn_card]  if h.turn_card  else [])
                       + ([h.river_card] if h.river_card else []))
        evs.append({"type":"result","label":"Resultado","board":final_board})
        return evs

    # ── paint ─────────────────────────────────────────────────────────────────

    def paintEvent(self, event):
        if not self._hand: return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        rx, ry = w * 0.36, h * 0.30

        # Rail
        p.setPen(QPen(QColor("#5a3218"), 8))
        p.setBrush(QBrush(QColor("#3d2010")))
        p.drawEllipse(int(cx-rx-10), int(cy-ry-10), int(2*rx+20), int(2*ry+20))

        # Felt
        g = QRadialGradient(cx, cy, max(rx, ry))
        g.setColorAt(0.0, QColor("#1e7035"))
        g.setColorAt(0.7, QColor("#1a5c2e"))
        g.setColorAt(1.0, QColor("#103d1e"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(int(cx-rx), int(cy-ry), int(2*rx), int(2*ry))

        ev    = self._events[self._step] if self._events else {}
        board = ev.get("board", [])

        self._draw_board(p, cx, cy, board)
        self._draw_pot(p, cx, cy, ev)
        self._draw_players(p, cx, cy, rx, ry, ev)

    def _draw_board(self, p: QPainter, cx: float, cy: float, board: list[Card]):
        if not board: return
        cw, ch = 34, 46
        gap    = 5
        tw     = len(board) * cw + (len(board)-1) * gap
        x0     = cx - tw / 2
        y0     = cy - ch / 2 + 8
        for i, card in enumerate(board):
            self._card(p, int(x0 + i*(cw+gap)), int(y0), cw, ch, card, True)

    def _draw_pot(self, p: QPainter, cx: float, cy: float, ev: dict):
        acts_so_far = [e["action"] for e in self._events[:self._step+1] if "action" in e]
        pot = sum(a.amount for a in acts_so_far if a.amount) or 0
        if ev.get("type") == "result":
            pot = self._hand.total_pot
        p.setPen(QColor(ACCENT_YELLOW))
        f = QFont("Consolas", 10, QFont.Weight.Bold)
        p.setFont(f)
        txt = f"Pot: {pot:,.0f}"
        fm  = QFontMetrics(f)
        p.drawText(int(cx - fm.horizontalAdvance(txt)/2), int(cy - 14), txt)

    def _draw_players(self, p: QPainter, cx: float, cy: float,
                      rx: float, ry: float, ev: dict):
        hand   = self._hand
        seats  = sorted(hand.seats, key=lambda s: s.seat)
        n      = len(seats)
        angles = _HERO_ANGLES.get(n, _HERO_ANGLES[6])

        hero_idx = next((i for i,s in enumerate(seats) if s.is_hero), 0)
        btn_idx  = next((i for i,s in enumerate(seats) if s.seat == hand.button_seat), 0)
        pos_names = _POS.get(n, _POS[6])

        cur_act: Optional[PlayerAction] = ev.get("action")
        is_result = ev.get("type") == "result"

        for i, seat in enumerate(seats):
            dist_hero = (i - hero_idx) % n
            dist_btn  = (i - btn_idx)  % n
            angle_deg = angles[dist_hero % len(angles)]
            pos_name  = pos_names[dist_btn % len(pos_names)]

            rad = math.radians(angle_deg)
            sx  = cx + (rx + 60) * math.cos(rad)
            sy  = cy + (ry + 38) * math.sin(rad)

            bw, bh = 110, 74
            bx, by = int(sx - bw/2), int(sy - bh/2)

            is_active = bool(cur_act and cur_act.player == seat.name)
            is_hero   = seat.is_hero
            folded    = self._is_folded(seat.name)

            # Box background
            if is_active:
                border_c, bg_c = QColor(ACCENT_BLUE),  QColor("#1a2e40")
                bw_pen = 2.5
            elif is_hero:
                border_c, bg_c = QColor(ACCENT_GREEN), QColor("#162a1e")
                bw_pen = 2.0
            elif folded:
                border_c, bg_c = QColor(DARK_BORDER),  QColor("#12161e")
                bw_pen = 1.0
            else:
                border_c, bg_c = QColor(DARK_BORDER),  QColor(DARK_PANEL)
                bw_pen = 1.0

            p.setPen(QPen(border_c, bw_pen))
            p.setBrush(QBrush(bg_c))
            p.drawRoundedRect(bx, by, bw, bh, 6, 6)

            # Position badge
            badge_clr = ACCENT_YELLOW if pos_name=="BTN" else ("#3a7bd5" if pos_name in ("SB","BB") else "#2a4060")
            fm_b = QFontMetrics(QFont("Arial", 8, QFont.Weight.Bold))
            bw2  = fm_b.horizontalAdvance(pos_name) + 8
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(badge_clr)))
            p.drawRoundedRect(bx+3, by+3, bw2, 13, 3, 3)
            p.setPen(QColor("#fff" if pos_name!="BTN" else "#000"))
            p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
            p.drawText(bx+7, by+13, pos_name)

            # Name
            p.setPen(QColor(ACCENT_GREEN if is_hero else (TEXT_MUTED if folded else TEXT_PRIMARY)))
            p.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
            p.drawText(bx+4, by+26, seat.name[:13])

            # Stack
            p.setPen(QColor(TEXT_MUTED))
            p.setFont(QFont("Consolas", 8))
            p.drawText(bx+4, by+38, f"{seat.stack:,.0f}")

            # Mini-cards
            show_face = is_hero or is_result
            cards = seat.cards if (is_hero or seat.name in hand.showdown) else None
            for j in range(2):
                card = cards[j] if cards and j < len(cards) else None
                self._card(p, bx+4+j*26, by+50, 24, 20, card, show_face)

            # BTN chip
            if seat.seat == hand.button_seat:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(QColor(ACCENT_YELLOW)))
                p.drawEllipse(bx+bw-12, by+bh-12, 11, 11)
                p.setPen(QColor("#000"))
                p.setFont(QFont("Arial", 6, QFont.Weight.Bold))
                p.drawText(bx+bw-10, by+bh-4, "D")

            # Action badge
            if is_active and cur_act:
                lbl = cur_act.action.label()
                if cur_act.amount: lbl += f" {cur_act.amount:,.0f}"
                ac  = _act_color(cur_act.action)
                f_a = QFont("Consolas", 9, QFont.Weight.Bold)
                fm_a = QFontMetrics(f_a)
                aw   = fm_a.horizontalAdvance(lbl) + 12
                ax   = int(sx - aw/2)
                ay   = by - 18
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(QColor(ac)))
                p.drawRoundedRect(ax, ay, aw, 16, 4, 4)
                text_clr = "#000" if ac == ACCENT_YELLOW else "#fff"
                p.setPen(QColor(text_clr))
                p.setFont(f_a)
                p.drawText(ax+6, ay+12, lbl)

    def _is_folded(self, name: str) -> bool:
        """Has this player folded before the current step?"""
        for ev in self._events[:self._step]:
            if "action" in ev:
                a = ev["action"]
                if a.player == name and a.action == Action.FOLD:
                    return True
        return False

    def _card(self, p: QPainter, x: int, y: int, w: int, h: int,
              card: Optional[Card], face_up: bool):
        if not face_up or card is None:
            p.setPen(QPen(QColor("#444"), 1))
            p.setBrush(QBrush(QColor("#1e2a40")))
            p.drawRoundedRect(x, y, w, h, 2, 2)
            return
        is_red = card.suit in ("h","d")
        color  = _SUIT_RED if is_red else _SUIT_BLK
        sym    = _SUIT_SYM.get(card.suit, "")
        p.setPen(QPen(QColor("#BBBBBB"), 1))
        p.setBrush(QBrush(QColor("#FEFEFE")))
        p.drawRoundedRect(x, y, w, h, 2, 2)
        p.setPen(QPen(color))
        f_r = QFont("Arial", max(6, h//6), QFont.Weight.Bold)
        p.setFont(f_r)
        fm_r = QFontMetrics(f_r)
        p.drawText(x+2, y+2+fm_r.ascent(), card.rank)
        f_s = QFont("Arial", max(8, h//3))
        p.setFont(f_s)
        fm_s = QFontMetrics(f_s)
        p.drawText(x+(w-fm_s.horizontalAdvance(sym))//2,
                   y+(h+fm_s.ascent()-fm_s.descent())//2, sym)


# ── replayer widget ───────────────────────────────────────────────────────────

class HandReplayerWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._hand: Optional[CompletedHand] = None
        self._step = 0
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Nav bar
        nav = QWidget()
        nav.setFixedHeight(42)
        nav.setStyleSheet(f"background:{DARK_PANEL}; border-bottom:1px solid {DARK_BORDER};")
        nl = QHBoxLayout(nav)
        nl.setContentsMargins(12, 4, 12, 4)
        nl.setSpacing(8)

        self._hand_lbl = QLabel("—")
        self._hand_lbl.setStyleSheet(f"color:{TEXT_MUTED}; font-size:11px;")

        self._b_first = self._nbtn("⏮")
        self._b_prev  = self._nbtn("◀")
        self._step_lbl = QLabel("—")
        self._step_lbl.setStyleSheet(
            f"color:{TEXT_PRIMARY}; font-size:12px; font-weight:600; "
            f"min-width:200px; qproperty-alignment:AlignCenter;"
        )
        self._b_next = self._nbtn("▶")
        self._b_last = self._nbtn("⏭")

        self._b_first.clicked.connect(lambda: self._go(0))
        self._b_prev.clicked.connect(lambda:  self._go(self._step - 1))
        self._b_next.clicked.connect(lambda:  self._go(self._step + 1))
        self._b_last.clicked.connect(lambda:  self._go(9999))

        nl.addWidget(self._hand_lbl)
        nl.addStretch()
        for w in (self._b_first, self._b_prev, self._step_lbl, self._b_next, self._b_last):
            nl.addWidget(w)
        nl.addStretch()
        root.addWidget(nav)

        # Content row
        content = QWidget()
        content.setStyleSheet(f"background:{DARK_SURFACE};")
        cl = QHBoxLayout(content)
        cl.setContentsMargins(10, 10, 10, 10)
        cl.setSpacing(10)

        self._table = PokerTableWidget()
        cl.addWidget(self._table, stretch=3)

        # Right panel
        rp = QWidget()
        rp.setFixedWidth(350)
        rp.setStyleSheet(f"background:{DARK_SURFACE};")
        rl = QVBoxLayout(rp)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)

        # Spot info chip
        spot_w = QWidget()
        spot_w.setStyleSheet(f"background:{DARK_PANEL}; border-radius:6px;")
        spl = QHBoxLayout(spot_w)
        spl.setContentsMargins(10, 6, 10, 6)
        self._hero_chip = QLabel("—")
        self._hero_chip.setStyleSheet(f"color:{ACCENT_GREEN}; font-size:13px; font-weight:700;")
        self._spot_chip = QLabel("—")
        self._spot_chip.setStyleSheet(f"color:{TEXT_MUTED}; font-size:11px;")
        spl.addWidget(self._hero_chip)
        spl.addStretch()
        spl.addWidget(self._spot_chip)
        rl.addWidget(spot_w)

        lbl_rng = QLabel("RANGE GTO")
        lbl_rng.setStyleSheet(
            f"color:{TEXT_MUTED}; font-size:10px; font-weight:700; letter-spacing:2px;"
        )
        rl.addWidget(lbl_rng)

        self._range = RangeGridWidget()
        rl.addWidget(self._range)

        leg = QWidget()
        ll  = QHBoxLayout(leg)
        ll.setContentsMargins(0, 2, 0, 0)
        for lbl, clr in [("■ Raise","#E8B800"),("■ Call","#00C87A"),("■ Fold","#3a4555")]:
            lb = QLabel(lbl)
            lb.setStyleSheet(f"color:{clr}; font-size:10px;")
            ll.addWidget(lb)
        ll.addStretch()
        rl.addWidget(leg)
        rl.addStretch()
        cl.addWidget(rp)
        root.addWidget(content, stretch=1)

        # Action log
        log_bar = QWidget()
        log_bar.setFixedHeight(34)
        log_bar.setStyleSheet(f"background:{DARK_PANEL}; border-top:1px solid {DARK_BORDER};")
        ll2 = QHBoxLayout(log_bar)
        ll2.setContentsMargins(12, 4, 12, 4)
        self._log = QLabel("—")
        self._log.setStyleSheet(f"color:{TEXT_MUTED}; font-size:11px;")
        ll2.addWidget(self._log)
        root.addWidget(log_bar)

    def _nbtn(self, text: str) -> QPushButton:
        b = QPushButton(text)
        b.setFixedSize(30, 26)
        b.setStyleSheet(f"""
            QPushButton {{
                background:{DARK_SURFACE}; color:{TEXT_PRIMARY};
                border:1px solid {DARK_BORDER}; border-radius:4px;
                font-size:12px; font-weight:bold;
            }}
            QPushButton:hover {{ border-color:{ACCENT_BLUE}; }}
            QPushButton:disabled {{ color:{DARK_BORDER}; }}
        """)
        return b

    # ── public API ────────────────────────────────────────────────────────────

    def show_hand(self, hand: CompletedHand):
        self._hand = hand
        self._step = 0
        self._table.set_hand(hand, 0)
        n = len(hand.seats)
        self._hand_lbl.setText(
            f"Mão #{hand.hand_id[:14]}  ·  {hand.small_blind:.0f}/{hand.big_blind:.0f}  ·  {n}p"
        )
        self._refresh()
        self._update_range()

    def show_game_state(self, state):
        self._hand = None
        self._hand_lbl.setText("Mão ao vivo")
        self._step_lbl.setText("—")
        self._log.setText("Sessão ao vivo — replay não disponível")

    # ── internal ──────────────────────────────────────────────────────────────

    def _go(self, step: int):
        if not self._hand: return
        total = self._table.total_steps()
        self._step = max(0, min(step, total - 1))
        self._table.set_step(self._step)
        self._refresh()
        self._update_range()

    def _refresh(self):
        if not self._hand: return
        total = self._table.total_steps()
        lbl   = self._table.step_label()
        self._step_lbl.setText(f"{lbl}  [{self._step+1}/{total}]")
        self._b_prev.setEnabled(self._step > 0)
        self._b_first.setEnabled(self._step > 0)
        self._b_next.setEnabled(self._step < total - 1)
        self._b_last.setEnabled(self._step < total - 1)

        evs   = self._table._events
        parts = []
        for ev in evs[:self._step+1]:
            if "action" in ev:
                a   = ev["action"]
                amt = f" {a.amount:,.0f}" if a.amount else ""
                parts.append(f"{a.player}: {a.action.label()}{amt}")
            elif ev.get("type") == "street" and ev.get("label") != "Pré-flop":
                parts.append(f"── {ev['label']} ──")
        self._log.setText("  |  ".join(parts[-10:]))

    def _update_range(self):
        if not self._hand: return
        hand  = self._hand
        evs   = self._table._events
        ev    = evs[min(self._step, len(evs)-1)] if evs else {}
        lbl   = ev.get("label","Pré-flop").lower()
        board = ev.get("board", [])

        street = ("flop"   if "flop"  in lbl else
                  "turn"   if "turn"  in lbl else
                  "river"  if "river" in lbl else "preflop")

        seats    = sorted(hand.seats, key=lambda s: s.seat)
        n        = len(seats)
        btn_idx  = next((i for i,s in enumerate(seats) if s.seat == hand.button_seat), 0)
        hero_idx = next((i for i,s in enumerate(seats) if s.is_hero), 0)
        dist_btn = (hero_idx - btn_idx) % n
        pos      = (_POS.get(n, _POS[6]))[dist_btn % n]

        hero = next((s for s in hand.seats if s.is_hero), None)
        hero_hand = _normalize(hero.cards) if hero and hero.cards else ""

        if hero and hero.cards:
            cards_str = " ".join(c.rank + _SUIT_SYM.get(c.suit,"") for c in hero.cards)
            self._hero_chip.setText(f"{pos}  [{cards_str}]")
        else:
            self._hero_chip.setText(pos)
        self._spot_chip.setText(f"{street.capitalize()}  ·  {n}p")

        self._range.load_range(pos, street, [str(c) for c in board], hero_hand)
