"""
ui/tab_analyzer.py
─────────────────────────────────────────────────────────────
Aba Analisador — entrada de mão manual e visualização GTO.
"""

from __future__ import annotations

import sys
import os
import uuid
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QBrush
from PyQt6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QGroupBox, QHBoxLayout,
    QLabel, QProgressBar, QPushButton, QScrollArea,
    QSizePolicy, QSpinBox, QSplitter, QVBoxLayout,
    QWidget, QGridLayout, QFrame,
)

from core.poker import RANKS, SUITS, Card, Action, GameState, Player, PlayerAction, Street
from core.equity import EquityCalculator
from core.cfr import HoldemCFR, SolverResult
from core.hand_history import HandHistoryWriter


# ─── Cores ────────────────────────────────────────────────────────────────────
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


# ─── Worker thread para cálculos pesados ──────────────────────────────────────

class AnalysisWorker(QThread):
    result_ready = pyqtSignal(dict)
    error        = pyqtSignal(str)

    def __init__(self, hero_hand, board, position, street, stack, pot, bb, n_players):
        super().__init__()
        self.hero_hand  = hero_hand
        self.board      = board
        self.position   = position
        self.street     = street
        self.stack      = stack
        self.pot        = pot
        self.bb         = bb
        self.n_players  = n_players

    def run(self):
        try:
            calc    = EquityCalculator()
            solver  = HoldemCFR(small_blind=self.bb / 2, big_blind=self.bb)

            equity_result = calc.calculate(
                hero_hand  = self.hero_hand,
                board      = self.board,
                n_players  = self.n_players,
                n_sims     = 8000,
            )

            hand_str = self._normalize(self.hero_hand)
            gto      = solver.get_strategy_for_spot(
                hand_str = hand_str,
                board    = self.board,
                position = self.position,
                street   = self.street.lower(),
            )

            spr     = self.stack / self.pot if self.pot > 0 else 0
            pot_odds = calc.pot_odds(self.bb, self.pot)

            self.result_ready.emit({
                "equity":    equity_result,
                "gto":       gto,
                "spr":       spr,
                "pot_odds":  pot_odds,
            })
        except Exception as e:
            self.error.emit(str(e))

    def _normalize(self, hand: list[str]) -> str:
        if len(hand) < 2: return "??"
        r1 = "23456789TJQKA".index(hand[0][0]) if hand[0] else 0
        r2 = "23456789TJQKA".index(hand[1][0]) if hand[1] else 0
        if r1 < r2: hand = [hand[1], hand[0]]
        suited = "s" if len(hand[0]) > 1 and len(hand[1]) > 1 and hand[0][1] == hand[1][1] else "o"
        return f"{hand[0][0]}{hand[1][0]}{suited}"


# ─── Widget de carta ──────────────────────────────────────────────────────────

class CardButton(QPushButton):
    _SUIT_SYM   = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}
    _SUIT_RED   = "#C0392B"
    _SUIT_BLACK = "#111111"

    def __init__(self, card_str: str = "?", size: tuple = (80, 112), parent=None):
        super().__init__(parent)
        self.card_str  = card_str
        self._selected = False
        self.setFixedSize(*size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setStyleSheet("QPushButton { border: none; background: transparent; }")

    def set_card(self, card_str: str):
        self.card_str = card_str
        self.update()

    def set_selected(self, selected: bool):
        self._selected = selected
        self.update()

    def _suit_color(self) -> str:
        if len(self.card_str) < 2:
            return TEXT_MUTED
        return self._SUIT_RED if self.card_str[1].lower() in ("h", "d") else self._SUIT_BLACK

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        sh = 3  # shadow offset

        is_known = len(self.card_str) == 2

        if not is_known:
            # Empty slot
            border = QColor(ACCENT_GREEN if self._selected else DARK_BORDER)
            p.setPen(QPen(border, 2))
            p.setBrush(QBrush(QColor(DARK_PANEL)))
            p.drawRoundedRect(1, 1, w - 2, h - 2, 8, 8)
            p.setPen(QPen(QColor(TEXT_MUTED)))
            f = QFont("Arial", h // 5, QFont.Weight.Bold)
            p.setFont(f)
            fm = QFontMetrics(f)
            p.drawText(
                (w - fm.horizontalAdvance("?")) // 2,
                (h + fm.ascent() - fm.descent()) // 2,
                "?"
            )
            return

        rank   = self.card_str[0]
        suit   = self.card_str[1].lower()
        sym    = self._SUIT_SYM.get(suit, "")
        color  = QColor(self._SUIT_RED if suit in ("h", "d") else self._SUIT_BLACK)

        # Drop shadow
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(0, 0, 0, 60)))
        p.drawRoundedRect(sh, sh, w - sh, h - sh, 8, 8)

        # Card face
        border_c = QColor(ACCENT_GREEN) if self._selected else QColor("#BBBBBB")
        p.setPen(QPen(border_c, 2.5 if self._selected else 1.0))
        p.setBrush(QBrush(QColor("#FEFEFE")))
        p.drawRoundedRect(0, 0, w - sh, h - sh, 8, 8)

        # Font sizes proportional to card height
        f_rank = QFont("Georgia", max(11, h // 7),  QFont.Weight.Bold)
        f_sm   = QFont("Arial",   max(9,  h // 9))
        f_lg   = QFont("Arial",   max(22, h // 3))

        fm_rank = QFontMetrics(f_rank)
        fm_sm   = QFontMetrics(f_sm)
        fm_lg   = QFontMetrics(f_lg)

        p.setPen(QPen(color))

        # Top-left: rank
        p.setFont(f_rank)
        p.drawText(5, 5 + fm_rank.ascent(), rank)

        # Top-left: suit (small, below rank)
        p.setFont(f_sm)
        p.drawText(5, 5 + fm_rank.height() + fm_sm.ascent(), sym)

        # Centre: large suit
        cx = (w - sh - fm_lg.horizontalAdvance(sym)) // 2
        cy = (h - sh) // 2 - fm_lg.height() // 2 + fm_lg.ascent()
        p.setFont(f_lg)
        p.drawText(cx, cy, sym)

        # Bottom-right: rotated 180°
        p.save()
        p.translate(w - sh, h - sh)
        p.rotate(180.0)
        p.setFont(f_rank)
        p.drawText(5, 5 + fm_rank.ascent(), rank)
        p.setFont(f_sm)
        p.drawText(5, 5 + fm_rank.height() + fm_sm.ascent(), sym)
        p.restore()


# ─── Seletor de carta ─────────────────────────────────────────────────────────

class CardSelector(QWidget):
    card_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup)
        self.setFixedSize(360, 260)
        self.setStyleSheet(f"""
            QWidget {{
                background: {DARK_PANEL};
                border: 1px solid {DARK_BORDER};
                border-radius: 10px;
            }}
            QPushButton {{
                background: {DARK_SURFACE};
                border: 1px solid {DARK_BORDER};
                border-radius: 4px;
                padding: 4px;
                font-size: 13px;
                font-weight: 700;
                min-width: 34px;
                min-height: 34px;
            }}
            QPushButton:hover {{ background: #253040; border-color: {ACCENT_BLUE}; }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)

        title = QLabel("Selecionar carta")
        title.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 1px;")
        layout.addWidget(title)

        grid = QGridLayout()
        grid.setSpacing(4)

        suits_sym = [("s", "♠", TEXT_PRIMARY), ("h", "♥", "#e53935"),
                     ("d", "♦", "#e53935"),    ("c", "♣", TEXT_PRIMARY)]

        for col, (suit, sym, color) in enumerate(suits_sym):
            lbl = QLabel(sym)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(f"color: {color}; font-size: 16px; font-weight: bold;")
            grid.addWidget(lbl, 0, col + 1)

        for row, rank in enumerate(reversed(RANKS)):
            rank_lbl = QLabel(rank)
            rank_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            rank_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-weight: 700; font-size: 12px;")
            grid.addWidget(rank_lbl, row + 1, 0)

            for col, (suit, sym, color) in enumerate(suits_sym):
                card_str = rank + suit
                btn = QPushButton(rank + sym)
                btn.setStyleSheet(btn.styleSheet() + f"color: {color};")
                btn.clicked.connect(lambda checked, c=card_str: self._on_card(c))
                grid.addWidget(btn, row + 1, col + 1)

        layout.addLayout(grid)

    def _on_card(self, card_str: str):
        self.card_selected.emit(card_str)
        self.hide()


# ─── Barra de frequência GTO ──────────────────────────────────────────────────

class FrequencyBar(QWidget):
    def __init__(self, label: str, color: str, parent=None):
        super().__init__(parent)
        self.label    = label
        self.color    = color
        self._value   = 0.0
        self.setFixedHeight(52)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, v: float):
        self._value = max(0.0, min(1.0, v))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()

        # Fundo
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(DARK_PANEL)))
        p.drawRoundedRect(0, 20, w, 22, 4, 4)

        # Barra preenchida
        fill_w = int((w - 2) * self._value)
        if fill_w > 0:
            p.setBrush(QBrush(QColor(self.color)))
            p.drawRoundedRect(1, 21, fill_w, 20, 3, 3)

        # Texto label
        p.setPen(QPen(QColor(TEXT_MUTED)))
        font = QFont("Consolas", 10, QFont.Weight.Bold)
        p.setFont(font)
        p.drawText(0, 0, w // 2, 18, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.label)

        # Porcentagem
        p.setPen(QPen(QColor(self.color)))
        font2 = QFont("Consolas", 12, QFont.Weight.Bold)
        p.setFont(font2)
        pct = f"{self._value * 100:.0f}%"
        p.drawText(w // 2, 0, w // 2, 18, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, pct)


# ─── Painel de resultado ──────────────────────────────────────────────────────

class ResultPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background: {DARK_SURFACE}; border-radius: 10px;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        # Título
        title = QLabel("ESTRATÉGIA GTO")
        title.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 10px; font-weight: 700; letter-spacing: 2px;")
        layout.addWidget(title)

        # Recomendação principal
        self.recommendation = QLabel("—")
        self.recommendation.setStyleSheet(f"""
            color: {ACCENT_GREEN};
            font-size: 28px;
            font-weight: 700;
            letter-spacing: -0.5px;
        """)
        layout.addWidget(self.recommendation)

        # Barras de frequência
        self.bars: dict[str, FrequencyBar] = {}
        bar_configs = [
            ("Fold",   ACCENT_RED),
            ("Check",  ACCENT_BLUE),
            ("Call",   ACCENT_GREEN),
            ("Raise",  ACCENT_YELLOW),
            ("All-In", "#ff6b35"),
        ]
        for label, color in bar_configs:
            bar = FrequencyBar(label, color)
            self.bars[label] = bar
            layout.addWidget(bar)

        layout.addSpacing(10)

        # Stats adicionais
        stats_layout = QHBoxLayout()
        self.ev_label       = self._stat("EV", "—")
        self.equity_label   = self._stat("EQUITY", "—")
        self.spr_label      = self._stat("SPR", "—")
        self.pot_odds_label = self._stat("POT ODDS", "—")

        for w in [self.ev_label, self.equity_label, self.spr_label, self.pot_odds_label]:
            stats_layout.addWidget(w)

        layout.addLayout(stats_layout)
        layout.addStretch()

    def _stat(self, label: str, value: str) -> QWidget:
        w = QWidget()
        w.setStyleSheet(f"background: {DARK_PANEL}; border-radius: 8px; padding: 8px;")
        vl = QVBoxLayout(w)
        vl.setSpacing(2)
        vl.setContentsMargins(12, 10, 12, 10)

        val_lbl = QLabel(value)
        val_lbl.setObjectName("stat_value")
        val_lbl.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {ACCENT_GREEN};")

        lbl = QLabel(label)
        lbl.setObjectName("stat_label")
        lbl.setStyleSheet(f"font-size: 10px; color: {TEXT_MUTED}; text-transform: uppercase; letter-spacing: 1px;")

        vl.addWidget(val_lbl)
        vl.addWidget(lbl)
        setattr(self, f"_{label.lower().replace(' ','_')}_val", val_lbl)
        return w

    def update_result(self, data: dict):
        gto: SolverResult = data.get("gto")
        equity = data.get("equity")
        spr    = data.get("spr", 0)
        pot_odds = data.get("pot_odds", 0)

        if gto:
            self.recommendation.setText(gto.recommendation())
            for action, bar in self.bars.items():
                bar.set_value(gto.strategy.get(action, 0.0))

            ev_text = f"+{gto.ev:.2f}bb" if gto.ev >= 0 else f"{gto.ev:.2f}bb"
            self._ev_val.setText(ev_text)
            self._ev_val.setStyleSheet(
                f"font-size: 20px; font-weight: 700; color: {'#00e5a0' if gto.ev >= 0 else ACCENT_RED};"
            )

        if equity:
            self._equity_val.setText(f"{equity.equity_percent:.1f}%")

        self._spr_val.setText(f"{spr:.1f}x")
        self._pot_odds_val.setText(f"{pot_odds*100:.0f}%")

    def clear(self):
        self.recommendation.setText("—")
        for bar in self.bars.values():
            bar.set_value(0.0)


# ─── Aba principal ────────────────────────────────────────────────────────────

class AnalyzerTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._hero_cards: list[str]  = []
        self._board_cards: list[str] = []
        self._worker: AnalysisWorker | None = None
        self._card_selector = CardSelector(self)
        self._active_card_btn: CardButton | None = None

        self._build_ui()
        self._card_selector.card_selected.connect(self._on_card_selected)

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(20)

        # ── Painel esquerdo: input ────────────────────────────────────────────
        left = QWidget()
        left.setFixedWidth(420)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(16)

        # Mão do Hero
        hero_group = QGroupBox("Mão do Hero")
        hero_layout = QHBoxLayout(hero_group)
        hero_layout.setSpacing(10)
        self._hero_btn1 = CardButton("?", size=(80, 112))
        self._hero_btn2 = CardButton("?", size=(80, 112))
        self._hero_btn1.clicked.connect(lambda: self._open_selector(self._hero_btn1))
        self._hero_btn2.clicked.connect(lambda: self._open_selector(self._hero_btn2))
        hero_layout.addWidget(self._hero_btn1)
        hero_layout.addWidget(self._hero_btn2)
        hero_layout.addStretch()
        left_layout.addWidget(hero_group)

        # Board
        board_group = QGroupBox("Board (opcional)")
        board_layout = QHBoxLayout(board_group)
        board_layout.setSpacing(6)
        self._board_btns: list[CardButton] = []
        for i in range(5):
            btn = CardButton("?", size=(60, 84))
            btn.clicked.connect(lambda checked, b=btn: self._open_selector(b))
            self._board_btns.append(btn)
            board_layout.addWidget(btn)
        board_layout.addStretch()
        left_layout.addWidget(board_group)

        # Parâmetros do jogo
        params_group = QGroupBox("Parâmetros")
        params_grid  = QGridLayout(params_group)
        params_grid.setSpacing(10)

        # Posição
        params_grid.addWidget(self._lbl("Posição"), 0, 0)
        self.position_combo = QComboBox()
        self.position_combo.addItems(["BTN", "SB", "BB", "CO", "MP", "UTG"])
        params_grid.addWidget(self.position_combo, 0, 1)

        # Street
        params_grid.addWidget(self._lbl("Street"), 1, 0)
        self.street_combo = QComboBox()
        self.street_combo.addItems(["Preflop", "Flop", "Turn", "River"])
        params_grid.addWidget(self.street_combo, 1, 1)

        # Nº de jogadores
        params_grid.addWidget(self._lbl("Jogadores"), 2, 0)
        self.players_spin = QSpinBox()
        self.players_spin.setRange(2, 9)
        self.players_spin.setValue(2)
        params_grid.addWidget(self.players_spin, 2, 1)

        # Stack (em BB)
        params_grid.addWidget(self._lbl("Stack (BB)"), 3, 0)
        self.stack_spin = QDoubleSpinBox()
        self.stack_spin.setRange(1, 500)
        self.stack_spin.setValue(100)
        self.stack_spin.setDecimals(1)
        params_grid.addWidget(self.stack_spin, 3, 1)

        # Pot (em BB)
        params_grid.addWidget(self._lbl("Pot (BB)"), 4, 0)
        self.pot_spin = QDoubleSpinBox()
        self.pot_spin.setRange(1, 500)
        self.pot_spin.setValue(6)
        self.pot_spin.setDecimals(1)
        params_grid.addWidget(self.pot_spin, 4, 1)

        # Big Blind ($)
        params_grid.addWidget(self._lbl("Big Blind ($)"), 5, 0)
        self.bb_spin = QDoubleSpinBox()
        self.bb_spin.setRange(0.01, 1000)
        self.bb_spin.setValue(1.0)
        self.bb_spin.setDecimals(2)
        params_grid.addWidget(self.bb_spin, 5, 1)

        left_layout.addWidget(params_group)

        # Botões de ação
        btn_layout = QHBoxLayout()
        self.analyze_btn = QPushButton("▶  ANALISAR")
        self.analyze_btn.setObjectName("primary")
        self.analyze_btn.setFixedHeight(44)
        self.analyze_btn.clicked.connect(self._run_analysis)

        self.clear_btn = QPushButton("Limpar")
        self.clear_btn.setFixedHeight(44)
        self.clear_btn.clicked.connect(self._clear)

        btn_layout.addWidget(self.analyze_btn)
        btn_layout.addWidget(self.clear_btn)
        left_layout.addLayout(btn_layout)

        # Loading bar
        self.loading_bar = QProgressBar()
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setVisible(False)
        self.loading_bar.setFixedHeight(6)
        left_layout.addWidget(self.loading_bar)

        # Separador
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"background: {DARK_BORDER}; border: none; max-height: 1px; margin: 4px 0;")
        left_layout.addWidget(sep)

        # Salvar mão
        save_layout = QHBoxLayout()
        save_layout.setSpacing(8)
        save_layout.addWidget(self._lbl("Ação"))
        self._save_action_combo = QComboBox()
        self._save_action_combo.addItems(["Fold", "Check", "Call", "Raise", "All-In"])
        save_layout.addWidget(self._save_action_combo)
        save_layout.addWidget(self._lbl("Valor ($)"))
        self._save_amount_spin = QDoubleSpinBox()
        self._save_amount_spin.setRange(0, 100_000)
        self._save_amount_spin.setDecimals(2)
        self._save_amount_spin.setFixedWidth(90)
        save_layout.addWidget(self._save_amount_spin)
        self._save_btn = QPushButton("Salvar Mão")
        self._save_btn.setFixedHeight(36)
        self._save_btn.clicked.connect(self._save_hand)
        save_layout.addWidget(self._save_btn)
        left_layout.addLayout(save_layout)

        self._save_confirm = QLabel("")
        self._save_confirm.setStyleSheet(f"color: {ACCENT_GREEN}; font-size: 11px;")
        self._save_confirm.setVisible(False)
        left_layout.addWidget(self._save_confirm)

        left_layout.addStretch()

        # ── Painel direito: resultado ─────────────────────────────────────────
        self.result_panel = ResultPanel()

        layout.addWidget(left)
        layout.addWidget(self.result_panel, stretch=1)

    def _lbl(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        return lbl

    def _open_selector(self, btn: CardButton):
        self._active_card_btn = btn
        btn.set_selected(True)

        # Posiciona o seletor próximo ao botão
        pos = btn.mapToGlobal(btn.rect().bottomLeft())
        self._card_selector.move(pos)
        self._card_selector.show()

    def _on_card_selected(self, card_str: str):
        if self._active_card_btn:
            self._active_card_btn.set_card(card_str)
            self._active_card_btn.set_selected(False)
            self._active_card_btn = None

    def _get_hero_cards(self) -> list[str]:
        cards = []
        for btn in [self._hero_btn1, self._hero_btn2]:
            if btn.card_str != "?":
                cards.append(btn.card_str)
        return cards

    def _get_board(self) -> list[str]:
        cards = []
        for btn in self._board_btns:
            if btn.card_str != "?":
                cards.append(btn.card_str)
        return cards

    def _run_analysis(self):
        hero = self._get_hero_cards()
        if len(hero) < 2:
            return

        board = self._get_board()
        self.loading_bar.setVisible(True)
        self.analyze_btn.setEnabled(False)
        self.result_panel.clear()

        self._worker = AnalysisWorker(
            hero_hand  = hero,
            board      = board,
            position   = self.position_combo.currentText(),
            street     = self.street_combo.currentText(),
            stack      = self.stack_spin.value(),
            pot        = self.pot_spin.value(),
            bb         = self.bb_spin.value(),
            n_players  = self.players_spin.value(),
        )
        self._worker.result_ready.connect(self._on_result)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(lambda: self._on_worker_done())
        self._worker.start()

    def _on_result(self, data: dict):
        self.result_panel.update_result(data)

    def _on_error(self, msg: str):
        print(f"[Analyzer] Erro: {msg}")

    def _on_worker_done(self):
        self.loading_bar.setVisible(False)
        self.analyze_btn.setEnabled(True)

    def _save_hand(self):
        hero = self._get_hero_cards()
        if len(hero) < 2:
            return

        board = self._get_board()
        bb = self.bb_spin.value()

        street_map = {
            "Preflop": Street.PREFLOP, "Flop": Street.FLOP,
            "Turn": Street.TURN, "River": Street.RIVER,
        }
        action_map = {
            "Fold": Action.FOLD, "Check": Action.CHECK,
            "Call": Action.CALL, "Raise": Action.RAISE, "All-In": Action.ALLIN,
        }

        street = street_map[self.street_combo.currentText()]
        action = action_map[self._save_action_combo.currentText()]
        amount = self._save_amount_spin.value()

        state = GameState(
            hand_id=str(uuid.uuid4().int)[:10],
            table_name="GTO Table",
            small_blind=bb / 2,
            big_blind=bb,
            street=street,
            pot=self.pot_spin.value() * bb,
        )
        hero_player = Player(
            name="Hero",
            seat=1,
            stack=self.stack_spin.value() * bb,
            position=self.position_combo.currentText(),
            cards=[Card.from_str(c) for c in hero],
            is_hero=True,
        )
        state.players.append(hero_player)
        state.board = [Card.from_str(c) for c in board]
        state.actions.append(PlayerAction(
            player="Hero", action=action, amount=amount, street=street,
        ))

        output_dir = Path("data/hand_histories")
        output_dir.mkdir(parents=True, exist_ok=True)
        writer = HandHistoryWriter(output_dir)
        writer.write_game_state(state)

        filename = writer._session_file.name if writer._session_file else "HH.txt"
        self._save_confirm.setText(f"Salvo: {filename}")
        self._save_confirm.setVisible(True)
        QTimer.singleShot(4000, lambda: self._save_confirm.setVisible(False))

    def _clear(self):
        for btn in [self._hero_btn1, self._hero_btn2] + self._board_btns:
            btn.set_card("?")
        self.result_panel.clear()
