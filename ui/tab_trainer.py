"""
ui/tab_trainer.py
"""

from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass, field
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QBrush
from PyQt6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFileDialog, QGroupBox, QHBoxLayout, QLabel,
    QProgressBar, QPushButton, QSpinBox, QTabWidget, QTextEdit,
    QVBoxLayout, QWidget, QGridLayout, QFrame,
)

from core.cfr import HoldemCFR, SolverResult
from core.poker import POSITION_NAMES, deal_board, random_hand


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


# ─── Training worker ──────────────────────────────────────────────────────────

class TrainWorker(QThread):
    progress    = pyqtSignal(int, int, float)
    finished    = pyqtSignal(object)
    log_message = pyqtSignal(str)

    def __init__(self, n_iterations: int, sb: float, bb: float):
        super().__init__()
        self.n_iterations = n_iterations
        self.sb = sb
        self.bb = bb
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        solver = HoldemCFR(self.sb, self.bb)
        t0     = time.time()
        self.log_message.emit(f"Iniciando CFR+ — {self.n_iterations:,} iterações")
        self.log_message.emit(f"Blinds: ${self.sb:.2f}/${self.bb:.2f}")

        def cb(current, total):
            if self._stop:
                return
            elapsed = time.time() - t0
            self.progress.emit(current, total, elapsed)
            if current % max(1, total // 10) == 0:
                rate = current / elapsed if elapsed > 0 else 0
                self.log_message.emit(
                    f"  {current/total*100:.0f}% — {current:,}/{total:,} "
                    f"({rate:.0f} iter/s) — {elapsed:.1f}s"
                )

        solver.train(self.n_iterations, progress_callback=cb)
        elapsed = time.time() - t0
        self.log_message.emit(f"")
        self.log_message.emit(f"Concluído em {elapsed:.1f}s — {len(solver.nodes):,} info sets")
        self.finished.emit(solver)


# ─── Convergence chart ────────────────────────────────────────────────────────

class ConvergenceChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(160)
        self._points: list[float] = []
        self.setStyleSheet(f"background: {DARK_SURFACE}; border-radius: 8px;")

    def add_point(self, value: float):
        self._points.append(value)
        if len(self._points) > 100:
            self._points.pop(0)
        self.update()

    def clear(self):
        self._points.clear()
        self.update()

    def paintEvent(self, event):
        if len(self._points) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        pad = 24
        mn, mx = min(self._points), max(self._points)
        rng = mx - mn if mx != mn else 1.0

        p.setPen(QPen(QColor(DARK_BORDER), 1))
        for i in range(5):
            y = pad + (h - 2 * pad) * i // 4
            p.drawLine(pad, y, w - pad, y)

        def sc(i, v):
            x = pad + (w - 2 * pad) * i / (len(self._points) - 1)
            y = h - pad - (h - 2 * pad) * (v - mn) / rng
            return int(x), int(y)

        p.setPen(QPen(QColor(ACCENT_GREEN), 2))
        for i in range(1, len(self._points)):
            p.drawLine(*sc(i - 1, self._points[i - 1]), *sc(i, self._points[i]))

        lx, ly = sc(len(self._points) - 1, self._points[-1])
        p.setBrush(QBrush(QColor(ACCENT_GREEN)))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(lx - 4, ly - 4, 8, 8)

        p.setPen(QPen(QColor(TEXT_MUTED)))
        p.setFont(QFont("Consolas", 9))
        p.drawText(2, pad + 4, f"{mx:.0f}")
        p.drawText(2, h - pad + 4, f"{mn:.0f}")
        p.drawText(pad, h - 4, "Iterações →")


class StatCard(QWidget):
    def __init__(self, label: str, value: str = "—", color: str = ACCENT_GREEN, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"QWidget {{ background: {DARK_PANEL}; border-radius: 8px; border: 1px solid {DARK_BORDER}; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)
        self.value_lbl = QLabel(value)
        self.value_lbl.setStyleSheet(f"color: {color}; font-size: 22px; font-weight: 700;")
        self.key_lbl = QLabel(label.upper())
        self.key_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 10px; letter-spacing: 1px;")
        layout.addWidget(self.value_lbl)
        layout.addWidget(self.key_lbl)

    def set_value(self, v: str):
        self.value_lbl.setText(v)


# ─── Practice simulator dataclasses ───────────────────────────────────────────

@dataclass
class HandResult:
    hand_str:      str
    board:         list[str]
    position:      str
    street:        str
    gto_action:    str
    player_action: str
    gto_ev:        float
    player_ev:     float

    @property
    def ev_delta(self) -> float:
        return self.player_ev - self.gto_ev

    @property
    def is_correct(self) -> bool:
        return self.player_action == self.gto_action


@dataclass
class PracticeSession:
    n_players: int = 2
    hands: list[HandResult] = field(default_factory=list)

    @property
    def n_hands(self) -> int:
        return len(self.hands)

    @property
    def gto_match_pct(self) -> float:
        if not self.hands:
            return 0.0
        return 100.0 * sum(1 for h in self.hands if h.is_correct) / len(self.hands)

    @property
    def total_ev_delta(self) -> float:
        return sum(h.ev_delta for h in self.hands)

    @property
    def avg_ev_delta(self) -> float:
        return self.total_ev_delta / self.n_hands if self.n_hands else 0.0


# ─── Card display (read-only) ──────────────────────────────────────────────────

class MiniCard(QWidget):
    _SYM  = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}
    _RED  = "#C0392B"
    _BLK  = "#111111"

    def __init__(self, size=(70, 98), parent=None):
        super().__init__(parent)
        self._card = ""
        self.setFixedSize(*size)

    def set_card(self, s: str):
        self._card = s
        self.update()

    def clear(self):
        self._card = ""
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        if len(self._card) != 2:
            p.setPen(QPen(QColor(DARK_BORDER), 2))
            p.setBrush(QBrush(QColor(DARK_PANEL)))
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            p.setPen(QPen(QColor(TEXT_MUTED)))
            f = QFont("Arial", max(9, h // 6))
            p.setFont(f)
            fm = QFontMetrics(f)
            p.drawText((w - fm.horizontalAdvance("?")) // 2,
                       (h + fm.ascent() - fm.descent()) // 2, "?")
            return

        rank = self._card[0]
        suit = self._card[1].lower()
        sym  = self._SYM.get(suit, "?")
        col  = QColor(self._RED if suit in ("h", "d") else self._BLK)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(0, 0, 0, 50)))
        p.drawRoundedRect(2, 2, w - 2, h - 2, 7, 7)

        p.setPen(QPen(QColor("#CCCCCC"), 1))
        p.setBrush(QBrush(QColor("#FEFEFE")))
        p.drawRoundedRect(0, 0, w - 2, h - 2, 7, 7)

        p.setPen(QPen(col))
        fr = QFont("Georgia", max(10, h // 7), QFont.Weight.Bold)
        fs = QFont("Arial",   max(8,  h // 9))
        fc = QFont("Arial",   max(18, h // 3))
        fmr, fms, fmc = QFontMetrics(fr), QFontMetrics(fs), QFontMetrics(fc)

        p.setFont(fr); p.drawText(4, 4 + fmr.ascent(), rank)
        p.setFont(fs); p.drawText(4, 4 + fmr.height() + fms.ascent(), sym)

        p.setFont(fc)
        cx = (w - 2 - fmc.horizontalAdvance(sym)) // 2
        cy = (h - 2) // 2 - fmc.height() // 2 + fmc.ascent()
        p.drawText(cx, cy, sym)

        p.save()
        p.translate(w - 2, h - 2)
        p.rotate(180.0)
        p.setFont(fr); p.drawText(4, 4 + fmr.ascent(), rank)
        p.restore()


# ─── Practice simulator widget ────────────────────────────────────────────────

class SimulatorWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._solver  = HoldemCFR()
        self._session: PracticeSession | None = None
        self._gto:     SolverResult | None    = None
        self._hand:    list[str] = []
        self._board:   list[str] = []
        self._position = "BTN"
        self._street   = "preflop"
        self._pot_bb   = 0.0
        self._build_ui()

    # ── UI construction ───────────────────────────────────────────────────────

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 12, 0, 0)
        root.setSpacing(20)
        root.addWidget(self._make_left_panel(), 0)
        root.addWidget(self._make_right_panel(), 1)

    def _make_left_panel(self) -> QWidget:
        w = QWidget()
        w.setFixedWidth(250)
        ll = QVBoxLayout(w)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(10)

        cfg = QGroupBox("Configuração da Sessão")
        g = QGridLayout(cfg)
        g.setSpacing(8)

        g.addWidget(self._lbl("Jogadores"), 0, 0)
        self._players_spin = QSpinBox()
        self._players_spin.setRange(2, 9)
        self._players_spin.setValue(2)
        g.addWidget(self._players_spin, 0, 1)

        g.addWidget(self._lbl("Street"), 1, 0)
        self._street_combo = QComboBox()
        self._street_combo.addItems(["Aleatória", "Preflop", "Flop", "Turn", "River"])
        g.addWidget(self._street_combo, 1, 1)

        g.addWidget(self._lbl("Big Blind ($)"), 2, 0)
        self._bb_spin = QDoubleSpinBox()
        self._bb_spin.setRange(0.01, 1000)
        self._bb_spin.setValue(1.0)
        self._bb_spin.setDecimals(2)
        g.addWidget(self._bb_spin, 2, 1)

        g.addWidget(self._lbl("Stack (BB)"), 3, 0)
        self._stack_spin = QSpinBox()
        self._stack_spin.setRange(10, 500)
        self._stack_spin.setValue(100)
        g.addWidget(self._stack_spin, 3, 1)

        ll.addWidget(cfg)

        self._start_btn = QPushButton("▶  Iniciar Sessão")
        self._start_btn.setObjectName("primary")
        self._start_btn.setFixedHeight(40)
        self._start_btn.clicked.connect(self._start_session)
        ll.addWidget(self._start_btn)

        self._next_btn = QPushButton("→  Nova Mão")
        self._next_btn.setFixedHeight(38)
        self._next_btn.setEnabled(False)
        self._next_btn.clicked.connect(self._new_hand)
        ll.addWidget(self._next_btn)

        self._end_btn = QPushButton("⏹  Encerrar Sessão")
        self._end_btn.setObjectName("danger")
        self._end_btn.setFixedHeight(38)
        self._end_btn.setEnabled(False)
        self._end_btn.clicked.connect(self._end_session)
        ll.addWidget(self._end_btn)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"background: {DARK_BORDER}; max-height: 1px; border: none;")
        ll.addWidget(sep)

        stats = QGroupBox("Sessão Atual")
        sg = QVBoxLayout(stats)
        sg.setSpacing(6)
        self._s_hands    = self._stat_row(sg, "Mãos jogadas",   "0")
        self._s_gto      = self._stat_row(sg, "Acertos GTO",    "0%")
        self._s_ev_total = self._stat_row(sg, "EV delta total", "0.00 bb")
        self._s_ev_avg   = self._stat_row(sg, "EV delta / mão", "0.00 bb")
        ll.addWidget(stats)
        ll.addStretch()
        return w

    def _make_right_panel(self) -> QWidget:
        w = QWidget()
        rl = QVBoxLayout(w)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(10)

        # Info bar
        info = QHBoxLayout()
        info.setSpacing(12)
        self._pos_badge    = self._badge("—",        ACCENT_BLUE)
        self._street_badge = self._badge("PRÉ-FLOP", ACCENT_GREEN)
        self._pot_lbl      = QLabel("Pot: —")
        self._pot_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        info.addWidget(self._lbl("Posição:"))
        info.addWidget(self._pos_badge)
        info.addSpacing(12)
        info.addWidget(self._lbl("Street:"))
        info.addWidget(self._street_badge)
        info.addSpacing(12)
        info.addWidget(self._pot_lbl)
        info.addStretch()
        rl.addLayout(info)

        # Board
        board_grp = QGroupBox("Board")
        br = QHBoxLayout(board_grp)
        br.setSpacing(8)
        self._board_cards: list[MiniCard] = []
        for _ in range(5):
            c = MiniCard(size=(62, 87))
            self._board_cards.append(c)
            br.addWidget(c)
        br.addStretch()
        rl.addWidget(board_grp)

        # Hero hand
        hero_grp = QGroupBox("Sua Mão")
        hr = QHBoxLayout(hero_grp)
        hr.setSpacing(10)
        self._hero_c1 = MiniCard(size=(80, 112))
        self._hero_c2 = MiniCard(size=(80, 112))
        hr.addWidget(self._hero_c1)
        hr.addWidget(self._hero_c2)
        hr.addStretch()
        rl.addWidget(hero_grp)

        # Actions
        act_grp = QGroupBox("Escolha uma Ação")
        al = QVBoxLayout(act_grp)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._act_btns: dict[str, QPushButton] = {}
        configs = [
            ("Fold",   ACCENT_RED,    "danger"),
            ("Check",  ACCENT_BLUE,   ""),
            ("Call",   ACCENT_GREEN,  "primary"),
            ("Raise",  ACCENT_YELLOW, ""),
            ("All-In", "#ff6b35",     ""),
        ]
        for label, color, obj_name in configs:
            btn = QPushButton(label)
            btn.setFixedHeight(48)
            btn.setEnabled(False)
            if obj_name:
                btn.setObjectName(obj_name)
            btn.clicked.connect(lambda checked, a=label: self._on_action(a))
            self._act_btns[label] = btn
            btn_row.addWidget(btn)
        al.addLayout(btn_row)

        raise_row = QHBoxLayout()
        raise_row.addWidget(self._lbl("Valor do Raise ($):"))
        self._raise_spin = QDoubleSpinBox()
        self._raise_spin.setRange(0, 100_000)
        self._raise_spin.setDecimals(2)
        self._raise_spin.setFixedWidth(110)
        raise_row.addWidget(self._raise_spin)
        raise_row.addStretch()
        al.addLayout(raise_row)
        rl.addWidget(act_grp)

        # Result panel
        self._result_panel = self._make_result_panel()
        self._result_panel.setVisible(False)
        rl.addWidget(self._result_panel)
        rl.addStretch()
        return w

    def _make_result_panel(self) -> QWidget:
        panel = QWidget()
        panel.setStyleSheet(f"background: {DARK_SURFACE}; border-radius: 8px;")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(16, 12, 16, 12)
        pl.setSpacing(8)

        pl.addWidget(self._section_title("ANÁLISE GTO"))

        self._verdict_lbl = QLabel("")
        self._verdict_lbl.setStyleSheet("font-size: 20px; font-weight: 700;")
        pl.addWidget(self._verdict_lbl)

        self._gto_rec_lbl = QLabel("")
        self._gto_rec_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        pl.addWidget(self._gto_rec_lbl)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"background: {DARK_BORDER}; max-height: 1px; border: none;")
        pl.addWidget(sep)

        # Frequency table
        freq_grid = QGridLayout()
        freq_grid.setSpacing(4)
        self._freq_vals: dict[str, QLabel] = {}
        acts   = ["Fold", "Check", "Call", "Raise", "All-In"]
        colors = [ACCENT_RED, ACCENT_BLUE, ACCENT_GREEN, ACCENT_YELLOW, "#ff6b35"]
        for i, (act, col) in enumerate(zip(acts, colors)):
            name_lbl = QLabel(act)
            name_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; min-width: 52px;")
            pct_lbl = QLabel("0%")
            pct_lbl.setStyleSheet(f"color: {col}; font-size: 13px; font-weight: 700; min-width: 44px;")
            bar_bg = QWidget()
            bar_bg.setFixedHeight(8)
            bar_bg.setStyleSheet(f"background: {DARK_PANEL}; border-radius: 4px;")
            self._freq_vals[act] = pct_lbl
            setattr(self, f"_bar_{i}", bar_bg)
            freq_grid.addWidget(name_lbl, i, 0)
            freq_grid.addWidget(pct_lbl,  i, 1)
            freq_grid.addWidget(bar_bg,   i, 2)
        pl.addLayout(freq_grid)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet(f"background: {DARK_BORDER}; max-height: 1px; border: none;")
        pl.addWidget(sep2)

        # EV comparison
        ev_row = QHBoxLayout()
        ev_row.setSpacing(8)
        self._ev_player_lbl = QLabel("—")
        self._ev_gto_lbl    = QLabel("—")
        self._ev_delta_lbl  = QLabel("—")
        for val_lbl, title in [
            (self._ev_player_lbl, "Seu EV"),
            (self._ev_gto_lbl,    "EV GTO"),
            (self._ev_delta_lbl,  "Delta"),
        ]:
            box = QWidget()
            box.setStyleSheet(f"background: {DARK_PANEL}; border-radius: 6px;")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 8, 12, 8)
            bl.setSpacing(2)
            val_lbl.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {ACCENT_GREEN};")
            t = QLabel(title.upper())
            t.setStyleSheet(f"font-size: 10px; color: {TEXT_MUTED}; letter-spacing: 1px;")
            bl.addWidget(val_lbl)
            bl.addWidget(t)
            ev_row.addWidget(box)
        pl.addLayout(ev_row)
        return panel

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _lbl(self, text: str) -> QLabel:
        l = QLabel(text)
        l.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        return l

    def _badge(self, text: str, color: str) -> QLabel:
        l = QLabel(text)
        l.setStyleSheet(f"""
            background: {color}22; color: {color};
            border: 1px solid {color}44; border-radius: 4px;
            padding: 3px 8px; font-size: 11px; font-weight: 700;
        """)
        return l

    def _section_title(self, text: str) -> QLabel:
        l = QLabel(text)
        l.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 10px; font-weight: 700; letter-spacing: 2px;")
        return l

    def _stat_row(self, layout: QVBoxLayout, label: str, default: str) -> QLabel:
        row = QHBoxLayout()
        lbl = QLabel(label)
        lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        val = QLabel(default)
        val.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 11px; font-weight: 700;")
        row.addWidget(lbl)
        row.addStretch()
        row.addWidget(val)
        layout.addLayout(row)
        return val

    def _normalize(self, hand: list[str]) -> str:
        if len(hand) < 2:
            return "??"
        r1 = "23456789TJQKA".index(hand[0][0])
        r2 = "23456789TJQKA".index(hand[1][0])
        h  = hand if r1 >= r2 else [hand[1], hand[0]]
        suited = "s" if h[0][1] == h[1][1] else "o"
        return f"{h[0][0]}{h[1][0]}{suited}"

    def _fmt_ev(self, v: float) -> str:
        return f"+{v:.2f}" if v >= 0 else f"{v:.2f}"

    def _ev_color(self, v: float) -> str:
        return ACCENT_GREEN if v >= 0 else ACCENT_RED

    # ── Session logic ─────────────────────────────────────────────────────────

    def _start_session(self):
        self._session = PracticeSession(n_players=self._players_spin.value())
        self._start_btn.setEnabled(False)
        self._next_btn.setEnabled(True)
        self._end_btn.setEnabled(True)
        self._players_spin.setEnabled(False)
        self._street_combo.setEnabled(False)
        self._update_stats()
        self._new_hand()

    def _end_session(self):
        self._session = None
        self._start_btn.setEnabled(True)
        self._next_btn.setEnabled(False)
        self._end_btn.setEnabled(False)
        self._players_spin.setEnabled(True)
        self._street_combo.setEnabled(True)
        for btn in self._act_btns.values():
            btn.setEnabled(False)
        self._result_panel.setVisible(False)
        self._clear_table()
        self._update_stats()

    def _new_hand(self):
        if not self._session:
            return
        self._result_panel.setVisible(False)

        c1, c2 = random_hand()
        self._hand = [str(c1), str(c2)]

        choice = self._street_combo.currentText()
        if choice == "Aleatória":
            self._street = random.choices(
                ["preflop", "flop", "turn", "river"],
                weights=[30, 35, 20, 15]
            )[0]
        else:
            self._street = choice.lower()

        n_board = {"preflop": 0, "flop": 3, "turn": 4, "river": 5}[self._street]
        if n_board:
            self._board = [str(c) for c in deal_board(self._hand, n=n_board)]
        else:
            self._board = []

        pot_ranges = {"preflop": (2, 10), "flop": (6, 20), "turn": (12, 40), "river": (20, 80)}
        lo, hi = pot_ranges[self._street]
        self._pot_bb = random.uniform(lo, hi)

        positions = POSITION_NAMES.get(self._session.n_players, ["BTN", "BB"])
        self._position = random.choice(positions)

        hand_str = self._normalize(self._hand)
        self._gto = self._solver.get_strategy_for_spot(
            hand_str=hand_str,
            board=self._board,
            position=self._position,
            street=self._street,
        )

        self._update_table()

        avail = (["Fold", "Call", "Raise", "All-In"] if self._street == "preflop"
                 else ["Fold", "Check", "Call", "Raise", "All-In"])
        for act, btn in self._act_btns.items():
            btn.setEnabled(act in avail)

    def _on_action(self, action: str):
        if not self._gto or not self._session:
            return
        for btn in self._act_btns.values():
            btn.setEnabled(False)

        hand_str   = self._normalize(self._hand)
        gto_ev     = self._gto.ev
        player_ev  = self._solver._estimate_ev(hand_str, self._board, {action: 1.0})
        gto_action = self._gto.best_action

        result = HandResult(
            hand_str=hand_str, board=self._board, position=self._position,
            street=self._street, gto_action=gto_action, player_action=action,
            gto_ev=gto_ev, player_ev=player_ev,
        )
        self._session.hands.append(result)
        self._update_stats()
        self._show_result(result)

    def _show_result(self, result: HandResult):
        if result.is_correct:
            self._verdict_lbl.setText("Decisão correta!")
            self._verdict_lbl.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {ACCENT_GREEN};")
        else:
            self._verdict_lbl.setText(f"GTO prefere: {result.gto_action}")
            self._verdict_lbl.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {ACCENT_RED};")

        self._gto_rec_lbl.setText(f"Recomendação GTO: {self._gto.recommendation()}")

        strategy = self._gto.strategy
        for act, lbl in self._freq_vals.items():
            pct = strategy.get(act, 0.0) * 100
            lbl.setText(f"{pct:.0f}%")

        self._ev_player_lbl.setText(f"{self._fmt_ev(result.player_ev)} bb")
        self._ev_player_lbl.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {self._ev_color(result.player_ev)};"
        )
        self._ev_gto_lbl.setText(f"{self._fmt_ev(result.gto_ev)} bb")
        self._ev_gto_lbl.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {self._ev_color(result.gto_ev)};"
        )
        delta = result.ev_delta
        self._ev_delta_lbl.setText(f"{self._fmt_ev(delta)} bb")
        self._ev_delta_lbl.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {self._ev_color(delta)};"
        )

        self._result_panel.setVisible(True)
        self._next_btn.setEnabled(True)

    def _update_table(self):
        self._pos_badge.setText(self._position)

        street_names  = {"preflop": "PRÉ-FLOP", "flop": "FLOP", "turn": "TURN", "river": "RIVER"}
        street_colors = {"preflop": ACCENT_BLUE, "flop": ACCENT_GREEN, "turn": ACCENT_YELLOW, "river": ACCENT_RED}
        sn = street_names.get(self._street, "PRÉ-FLOP")
        sc = street_colors.get(self._street, ACCENT_BLUE)
        self._street_badge.setText(sn)
        self._street_badge.setStyleSheet(f"""
            background: {sc}22; color: {sc}; border: 1px solid {sc}44;
            border-radius: 4px; padding: 3px 8px; font-size: 11px; font-weight: 700;
        """)
        bb = self._bb_spin.value()
        self._pot_lbl.setText(f"Pot: {self._pot_bb:.1f} BB  (${self._pot_bb * bb:.2f})")

        self._hero_c1.set_card(self._hand[0] if self._hand else "")
        self._hero_c2.set_card(self._hand[1] if len(self._hand) > 1 else "")

        for i, card_w in enumerate(self._board_cards):
            card_w.set_card(self._board[i]) if i < len(self._board) else card_w.clear()

    def _clear_table(self):
        self._hero_c1.clear()
        self._hero_c2.clear()
        for c in self._board_cards:
            c.clear()
        self._pos_badge.setText("—")
        self._pot_lbl.setText("Pot: —")
        self._street_badge.setText("PRÉ-FLOP")

    def _update_stats(self):
        if not self._session:
            for lbl in [self._s_hands, self._s_gto, self._s_ev_total, self._s_ev_avg]:
                lbl.setText("0")
            return
        s = self._session
        self._s_hands.setText(str(s.n_hands))
        self._s_gto.setText(f"{s.gto_match_pct:.0f}%")
        col = self._ev_color(s.total_ev_delta)
        self._s_ev_total.setText(f"{self._fmt_ev(s.total_ev_delta)} bb")
        self._s_ev_total.setStyleSheet(f"color: {col}; font-size: 11px; font-weight: 700;")
        self._s_ev_avg.setText(f"{self._fmt_ev(s.avg_ev_delta)} bb")
        self._s_ev_avg.setStyleSheet(f"color: {col}; font-size: 11px; font-weight: 700;")


# ─── Main trainer tab ─────────────────────────────────────────────────────────

class TrainerTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker: TrainWorker | None = None
        self._solver: HoldemCFR | None  = None
        self._build_ui()

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 20)
        outer.setSpacing(0)

        self.inner_tabs = QTabWidget()
        self.inner_tabs.addTab(self._make_train_panel(), "Treinar Modelo CFR")
        self.inner_tabs.addTab(SimulatorWidget(),        "Simulador de Prática")
        outer.addWidget(self.inner_tabs)

    def _make_train_panel(self) -> QWidget:
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 16, 0, 0)
        layout.setSpacing(20)

        # Left: controls
        left = QWidget()
        left.setFixedWidth(320)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(16)

        params = QGroupBox("Parâmetros do Treinamento")
        pg = QGridLayout(params)
        pg.setSpacing(10)

        pg.addWidget(self._lbl("Iterações"), 0, 0)
        self.iter_spin = QSpinBox()
        self.iter_spin.setRange(1_000, 1_000_000)
        self.iter_spin.setValue(50_000)
        self.iter_spin.setSingleStep(10_000)
        self.iter_spin.setGroupSeparatorShown(True)
        pg.addWidget(self.iter_spin, 0, 1)

        pg.addWidget(self._lbl("Small Blind"), 1, 0)
        self.sb_spin = QDoubleSpinBox()
        self.sb_spin.setRange(0.01, 100)
        self.sb_spin.setValue(0.5)
        self.sb_spin.setDecimals(2)
        pg.addWidget(self.sb_spin, 1, 1)

        pg.addWidget(self._lbl("Big Blind"), 2, 0)
        self.bb_spin = QDoubleSpinBox()
        self.bb_spin.setRange(0.01, 100)
        self.bb_spin.setValue(1.0)
        self.bb_spin.setDecimals(2)
        pg.addWidget(self.bb_spin, 2, 1)

        ll.addWidget(params)

        self.train_btn = QPushButton("▶  Iniciar Treinamento")
        self.train_btn.setObjectName("primary")
        self.train_btn.setFixedHeight(44)
        self.train_btn.clicked.connect(self._start_training)

        self.stop_btn = QPushButton("⏹  Parar")
        self.stop_btn.setFixedHeight(44)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop_training)

        btn_row = QHBoxLayout()
        btn_row.addWidget(self.train_btn)
        btn_row.addWidget(self.stop_btn)
        ll.addLayout(btn_row)

        io_grp = QGroupBox("Modelo Salvo")
        io_l = QVBoxLayout(io_grp)
        self.save_btn = QPushButton("Salvar Modelo")
        self.save_btn.setFixedHeight(38)
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self._save_model)
        self.load_btn = QPushButton("Carregar Modelo")
        self.load_btn.setFixedHeight(38)
        self.load_btn.clicked.connect(self._load_model)
        self.model_path_lbl = QLabel("Nenhum modelo carregado")
        self.model_path_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        self.model_path_lbl.setWordWrap(True)
        io_l.addWidget(self.save_btn)
        io_l.addWidget(self.load_btn)
        io_l.addWidget(self.model_path_lbl)
        ll.addWidget(io_grp)
        ll.addStretch()

        # Right: stats + chart + log
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(16)

        stats_row = QHBoxLayout()
        self.stat_iters   = StatCard("Iterações", "0",  ACCENT_BLUE)
        self.stat_nodes   = StatCard("Info Sets", "0",  ACCENT_GREEN)
        self.stat_speed   = StatCard("Iter/s",    "0",  ACCENT_YELLOW)
        self.stat_elapsed = StatCard("Tempo",      "0s", TEXT_MUTED)
        for s in [self.stat_iters, self.stat_nodes, self.stat_speed, self.stat_elapsed]:
            stats_row.addWidget(s)
        rl.addLayout(stats_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(10)
        self.progress_bar.setValue(0)
        rl.addWidget(self.progress_bar)

        chart_lbl = QLabel("CONVERGÊNCIA")
        chart_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 10px; font-weight: 700; letter-spacing: 2px;")
        rl.addWidget(chart_lbl)

        self.chart = ConvergenceChart()
        rl.addWidget(self.chart)

        log_lbl = QLabel("LOG")
        log_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 10px; font-weight: 700; letter-spacing: 2px;")
        rl.addWidget(log_lbl)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setStyleSheet(f"""
            QTextEdit {{
                background: {DARK_BG}; color: {TEXT_PRIMARY};
                border: 1px solid {DARK_BORDER}; border-radius: 6px;
                font-family: 'Consolas', monospace; font-size: 12px; padding: 10px;
            }}
        """)
        rl.addWidget(self.log)

        layout.addWidget(left)
        layout.addWidget(right, stretch=1)
        return container

    def _lbl(self, text: str) -> QLabel:
        l = QLabel(text)
        l.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        return l

    def _start_training(self):
        self.train_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.save_btn.setEnabled(False)
        self.progress_bar.setValue(0)
        self.chart.clear()
        self.log.clear()
        self._t0 = time.time()
        self._worker = TrainWorker(self.iter_spin.value(), self.sb_spin.value(), self.bb_spin.value())
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.log_message.connect(self._on_log)
        self._worker.start()

    def _stop_training(self):
        if self._worker:
            self._worker.stop()
        self.stop_btn.setEnabled(False)

    def _on_progress(self, current: int, total: int, elapsed: float):
        self.progress_bar.setValue(int(current / total * 100))
        rate = current / elapsed if elapsed > 0 else 0
        self.stat_iters.set_value(f"{current:,}")
        self.stat_speed.set_value(f"{rate:.0f}")
        self.stat_elapsed.set_value(f"{elapsed:.0f}s")
        self.chart.add_point(rate)

    def _on_finished(self, solver: HoldemCFR):
        self._solver = solver
        self.train_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.save_btn.setEnabled(True)
        self.progress_bar.setValue(100)
        self.stat_nodes.set_value(f"{len(solver.nodes):,}")

    def _on_log(self, msg: str):
        self.log.append(f'<span style="color:{TEXT_PRIMARY}">{msg}</span>')
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def _save_model(self):
        if not self._solver:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Salvar modelo", "gto_model.pkl", "Pickle (*.pkl)")
        if path:
            self._solver.save(path)
            self.model_path_lbl.setText(f"Salvo: {Path(path).name}")

    def _load_model(self):
        path, _ = QFileDialog.getOpenFileName(self, "Carregar modelo", "", "Pickle (*.pkl)")
        if path:
            try:
                solver = HoldemCFR()
                solver.load(path)
                self._solver = solver
                self.save_btn.setEnabled(True)
                self.model_path_lbl.setText(f"Carregado: {Path(path).name}")
                self.stat_nodes.set_value(f"{len(solver.nodes):,}")
                self._on_log(f"Modelo carregado: {Path(path).name} — {len(solver.nodes):,} info sets")
            except Exception as e:
                self._on_log(f"Erro ao carregar: {e}")
