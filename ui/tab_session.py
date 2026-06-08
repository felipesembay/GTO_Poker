"""
ui/tab_session.py
─────────────────────────────────────────────────────────────
Aba Sessão — rastreamento de sessão ao vivo com entrada manual
e exportação automática de Hand History.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFileDialog, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QTextEdit,
    QVBoxLayout, QWidget, QFrame, QGridLayout,
)

from core.poker import (Action, Card, GameState, Player,
                         PlayerAction, Street, POSITION_NAMES)
from core.hand_history import CompletedHand, HandHistoryWriter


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


# ─── Widget de log de ações ───────────────────────────────────────────────────

class ActionLogWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QLabel("LOG DE AÇÕES")
        header.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 10px; font-weight: 700; letter-spacing: 2px; padding: 8px 12px; background: {DARK_PANEL}; border-bottom: 1px solid {DARK_BORDER};")
        layout.addWidget(header)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setStyleSheet(f"""
            QTextEdit {{
                background: {DARK_SURFACE};
                color: {TEXT_PRIMARY};
                border: none;
                font-family: 'Consolas', monospace;
                font-size: 12px;
                padding: 8px;
            }}
        """)
        layout.addWidget(self.log)

    def add_entry(self, text: str, color: str = TEXT_PRIMARY):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log.append(
            f'<span style="color:{TEXT_MUTED}">[{ts}]</span> '
            f'<span style="color:{color}">{text}</span>'
        )
        self.log.verticalScrollBar().setValue(
            self.log.verticalScrollBar().maximum()
        )

    def clear(self):
        self.log.clear()


# ─── Widget de mesa visual ────────────────────────────────────────────────────

class TableStatusWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background: {DARK_SURFACE}; border-radius: 10px;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Street indicator
        street_row = QHBoxLayout()
        self.street_label = self._badge("PRÉ-FLOP", ACCENT_BLUE)
        self.pot_label    = self._stat_inline("POT", "$0.00")
        self.hand_label   = self._stat_inline("MÃO #", "—")
        street_row.addWidget(self.street_label)
        street_row.addStretch()
        street_row.addWidget(self.pot_label)
        street_row.addWidget(self.hand_label)
        layout.addLayout(street_row)

        # Board
        board_row = QHBoxLayout()
        self._board_cards: list[QLabel] = []
        for i in range(5):
            lbl = self._card_slot()
            self._board_cards.append(lbl)
            board_row.addWidget(lbl)
        board_row.addStretch()
        layout.addLayout(board_row)

        # Hero hand
        hero_row = QHBoxLayout()
        hero_row.addWidget(QLabel("HERO:").setObjectName("") or self._tiny_lbl("HERO"))
        self._hero_c1 = self._card_slot(small=True)
        self._hero_c2 = self._card_slot(small=True)
        hero_row.addWidget(self._hero_c1)
        hero_row.addWidget(self._hero_c2)
        hero_row.addStretch()

        self.spr_label   = self._tiny_lbl("SPR: —")
        self.stack_label = self._tiny_lbl("Stack: —")
        hero_row.addWidget(self.spr_label)
        hero_row.addWidget(self.stack_label)
        layout.addLayout(hero_row)

    def _badge(self, text: str, color: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"""
            background: {color}22;
            color: {color};
            border: 1px solid {color}44;
            border-radius: 4px;
            padding: 4px 10px;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 1px;
        """)
        return lbl

    def _stat_inline(self, label: str, value: str) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(8, 4, 8, 4)
        h.setSpacing(6)
        h.addWidget(QLabel(label + ":") or self._tiny_lbl(label + ":"))
        lbl_k = QLabel(label + ":")
        lbl_k.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        lbl_v = QLabel(value)
        lbl_v.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 12px; font-weight: 700;")
        h.addWidget(lbl_k)
        h.addWidget(lbl_v)
        setattr(self, f"_{label.lower().replace(' ','_').replace('#','num')}_val", lbl_v)
        return w

    def _card_slot(self, small: bool = False) -> QLabel:
        lbl = QLabel("?")
        size = 44 if small else 52
        lbl.setFixedSize(size, int(size * 1.4))
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(f"""
            background: {DARK_PANEL};
            border: 1px solid {DARK_BORDER};
            border-radius: 6px;
            color: {TEXT_MUTED};
            font-size: {'13px' if small else '15px'};
            font-weight: 700;
            font-family: Georgia, serif;
        """)
        return lbl

    def _tiny_lbl(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; padding: 0 8px;")
        return lbl

    def update_street(self, street: Street):
        names  = {Street.PREFLOP: "PRÉ-FLOP", Street.FLOP: "FLOP",
                  Street.TURN: "TURN", Street.RIVER: "RIVER", Street.SHOWDOWN: "SHOWDOWN"}
        colors = {Street.PREFLOP: ACCENT_BLUE, Street.FLOP: ACCENT_GREEN,
                  Street.TURN: ACCENT_YELLOW, Street.RIVER: ACCENT_RED, Street.SHOWDOWN: "#a855f7"}
        name  = names.get(street, "PRÉ-FLOP")
        color = colors.get(street, ACCENT_BLUE)
        self.street_label.setText(name)
        self.street_label.setStyleSheet(f"""
            background: {color}22; color: {color}; border: 1px solid {color}44;
            border-radius: 4px; padding: 4px 10px;
            font-size: 11px; font-weight: 700; letter-spacing: 1px;
        """)

    def update_board(self, cards: list[str]):
        suit_sym  = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}
        suit_color= {"c": TEXT_PRIMARY, "d": "#e53935", "h": "#e53935", "s": TEXT_PRIMARY}
        for i, lbl in enumerate(self._board_cards):
            if i < len(cards):
                c = cards[i]
                sym = suit_sym.get(c[-1].lower(), c[-1])
                col = suit_color.get(c[-1].lower(), TEXT_PRIMARY)
                lbl.setText(c[0] + sym)
                lbl.setStyleSheet(lbl.styleSheet() + f"color: {col};")
            else:
                lbl.setText("?")
                lbl.setStyleSheet(lbl.styleSheet().replace(lbl.styleSheet().split("color:")[-1], f" {TEXT_MUTED};"))

    def update_hero(self, cards: list[str], stack: float = 0, spr: float = 0):
        suit_sym   = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}
        suit_color = {"c": TEXT_PRIMARY, "d": "#e53935", "h": "#e53935", "s": TEXT_PRIMARY}
        for i, lbl in enumerate([self._hero_c1, self._hero_c2]):
            if i < len(cards):
                c   = cards[i]
                sym = suit_sym.get(c[-1].lower(), c[-1])
                col = suit_color.get(c[-1].lower(), TEXT_PRIMARY)
                lbl.setText(c[0] + sym)
                lbl.setStyleSheet(lbl.styleSheet() + f"color: {col};")
            else:
                lbl.setText("?")
        self.spr_label.setText(f"SPR: {spr:.1f}x")
        self.stack_label.setText(f"Stack: ${stack:.2f}")

    def update_pot(self, pot: float):
        if hasattr(self, "_pot_val"):
            self._pot_val.setText(f"${pot:.2f}")

    def update_hand_id(self, hand_id: str):
        if hasattr(self, "_num_val"):
            self._num_val.setText(hand_id[:8] + "...")


# ─── Aba de sessão ────────────────────────────────────────────────────────────

class SessionTab(QWidget):
    status_changed  = pyqtSignal(bool)     # online/offline
    hand_completed  = pyqtSignal(object)   # CompletedHand

    def __init__(self, parent=None):
        super().__init__(parent)
        self._session_active = False
        self._current_state: GameState | None = None
        self._writer: HandHistoryWriter | None = None
        self._output_dir = Path("./hand_histories")
        self._hands_this_session = 0
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)

        # ── Controles de sessão ────────────────────────────────────────────────
        session_bar = QHBoxLayout()

        self.start_btn = QPushButton("▶  Iniciar Sessão")
        self.start_btn.setObjectName("primary")
        self.start_btn.setFixedHeight(40)
        self.start_btn.clicked.connect(self._toggle_session)

        self.output_btn = QPushButton("📁  Pasta de Saída")
        self.output_btn.setFixedHeight(40)
        self.output_btn.clicked.connect(self._choose_output)

        self.output_label = QLabel(str(self._output_dir))
        self.output_label.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")

        self.hands_label = QLabel("0 mãos")
        self.hands_label.setStyleSheet(f"color: {ACCENT_GREEN}; font-size: 13px; font-weight: 700;")

        session_bar.addWidget(self.start_btn)
        session_bar.addWidget(self.output_btn)
        session_bar.addWidget(self.output_label)
        session_bar.addStretch()
        session_bar.addWidget(self.hands_label)
        layout.addLayout(session_bar)

        # ── Mesa e log ────────────────────────────────────────────────────────
        middle = QHBoxLayout()
        middle.setSpacing(16)

        # Status da mesa
        self.table_status = TableStatusWidget()
        middle.addWidget(self.table_status, stretch=3)

        # Log
        self.action_log = ActionLogWidget()
        middle.addWidget(self.action_log, stretch=2)

        layout.addLayout(middle)

        # ── Entrada de nova mão ───────────────────────────────────────────────
        input_group = QGroupBox("Registrar Ação da Mão")
        input_layout = QGridLayout(input_group)
        input_layout.setSpacing(10)

        # Linha 1: cartas do hero
        input_layout.addWidget(self._lbl("Hero C1"), 0, 0)
        self.hero_c1 = QLineEdit()
        self.hero_c1.setPlaceholderText("ex: Ah")
        self.hero_c1.setFixedWidth(70)
        input_layout.addWidget(self.hero_c1, 0, 1)

        input_layout.addWidget(self._lbl("Hero C2"), 0, 2)
        self.hero_c2 = QLineEdit()
        self.hero_c2.setPlaceholderText("ex: Kd")
        self.hero_c2.setFixedWidth(70)
        input_layout.addWidget(self.hero_c2, 0, 3)

        input_layout.addWidget(self._lbl("Board"), 0, 4)
        self.board_input = QLineEdit()
        self.board_input.setPlaceholderText("ex: 7c 8d Jh")
        self.board_input.setFixedWidth(160)
        input_layout.addWidget(self.board_input, 0, 5)

        # Linha 2: ação
        input_layout.addWidget(self._lbl("Jogador"), 1, 0)
        self.action_player = QLineEdit()
        self.action_player.setPlaceholderText("Hero")
        self.action_player.setFixedWidth(100)
        input_layout.addWidget(self.action_player, 1, 1)

        input_layout.addWidget(self._lbl("Ação"), 1, 2)
        self.action_combo = QComboBox()
        self.action_combo.addItems(["Fold", "Check", "Call", "Raise", "All-In"])
        self.action_combo.setFixedWidth(110)
        input_layout.addWidget(self.action_combo, 1, 3)

        input_layout.addWidget(self._lbl("Valor ($)"), 1, 4)
        self.action_amount = QDoubleSpinBox()
        self.action_amount.setRange(0, 100_000)
        self.action_amount.setDecimals(2)
        self.action_amount.setFixedWidth(100)
        input_layout.addWidget(self.action_amount, 1, 5)

        # Linha 3: pot e botões
        input_layout.addWidget(self._lbl("Pot ($)"), 2, 0)
        self.pot_input = QDoubleSpinBox()
        self.pot_input.setRange(0, 100_000)
        self.pot_input.setDecimals(2)
        self.pot_input.setFixedWidth(100)
        input_layout.addWidget(self.pot_input, 2, 1)

        input_layout.addWidget(self._lbl("Street"), 2, 2)
        self.street_combo = QComboBox()
        self.street_combo.addItems(["Preflop", "Flop", "Turn", "River"])
        self.street_combo.setFixedWidth(110)
        input_layout.addWidget(self.street_combo, 2, 3)

        reg_btn = QPushButton("+ Registrar Ação")
        reg_btn.setObjectName("primary")
        reg_btn.setFixedHeight(36)
        reg_btn.clicked.connect(self._register_action)
        input_layout.addWidget(reg_btn, 2, 4, 1, 2)

        # Linha 4: finalizar mão
        finish_layout = QHBoxLayout()
        new_hand_btn = QPushButton("Nova Mão")
        new_hand_btn.setFixedHeight(36)
        new_hand_btn.clicked.connect(self._new_hand)

        finish_btn = QPushButton("✓  Finalizar Mão")
        finish_btn.setFixedHeight(36)
        finish_btn.clicked.connect(self._finish_hand)

        finish_layout.addStretch()
        finish_layout.addWidget(new_hand_btn)
        finish_layout.addWidget(finish_btn)
        input_layout.addLayout(finish_layout, 3, 0, 1, 6)

        layout.addWidget(input_group)

    def _lbl(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        return lbl

    def _toggle_session(self):
        if not self._session_active:
            self._start_session()
        else:
            self._stop_session()

    def _start_session(self):
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._writer = HandHistoryWriter(self._output_dir)
        self._writer.start_session()
        self._session_active = True
        self._hands_this_session = 0

        self.start_btn.setText("⏹  Parar Sessão")
        self.start_btn.setObjectName("danger")
        self.start_btn.setStyleSheet("")
        self.status_changed.emit(True)
        self.action_log.add_entry("Sessão iniciada.", ACCENT_GREEN)
        self.action_log.add_entry(f"Saída: {self._writer._session_file}", TEXT_MUTED)
        self._new_hand()

    def _stop_session(self):
        self._session_active = False
        self.start_btn.setText("▶  Iniciar Sessão")
        self.start_btn.setObjectName("primary")
        self.start_btn.setStyleSheet("")
        self.status_changed.emit(False)
        self.action_log.add_entry(
            f"Sessão encerrada — {self._hands_this_session} mãos registradas.", ACCENT_YELLOW
        )

    def _new_hand(self):
        self._current_state = GameState(
            hand_id     = str(uuid.uuid4().int)[:10],
            table_name  = "GTO Table 1",
            small_blind = 0.50,
            big_blind   = 1.00,
            street      = Street.PREFLOP,
        )
        self.table_status.update_street(Street.PREFLOP)
        self.table_status.update_board([])
        self.table_status.update_hero([], 100.0, 0.0)
        self.action_log.add_entry(
            f"── Nova Mão #{self._current_state.hand_id[:8]} ──", ACCENT_BLUE
        )

    def _register_action(self):
        if not self._current_state:
            self._new_hand()

        # Atualiza cartas do hero
        c1 = self.hero_c1.text().strip()
        c2 = self.hero_c2.text().strip()
        hero_cards = []
        for c in [c1, c2]:
            if len(c) == 2:
                try:
                    hero_cards.append(Card.from_str(c))
                except: pass

        # Atualiza board
        board_str = self.board_input.text().strip()
        board_cards = []
        for s in board_str.split():
            if len(s) == 2:
                try:
                    board_cards.append(Card.from_str(s))
                except: pass

        # Street
        street_map = {
            "Preflop": Street.PREFLOP, "Flop": Street.FLOP,
            "Turn": Street.TURN, "River": Street.RIVER,
        }
        street = street_map[self.street_combo.currentText()]

        # Ação
        action_map = {
            "Fold": Action.FOLD, "Check": Action.CHECK,
            "Call": Action.CALL, "Raise": Action.RAISE, "All-In": Action.ALLIN,
        }
        player_name = self.action_player.text().strip() or "Hero"
        action      = action_map[self.action_combo.currentText()]
        amount      = self.action_amount.value()
        pot         = self.pot_input.value()

        # Atualiza estado
        self._current_state.street = street
        self._current_state.board  = board_cards
        self._current_state.pot    = pot

        # Garante que o hero existe
        hero_player = self._current_state.hero
        if not hero_player:
            hero_player = Player(name="Hero", seat=1, stack=100.0, is_hero=True)
            if hero_cards:
                hero_player.cards = hero_cards
            self._current_state.players.append(hero_player)
        elif hero_cards:
            hero_player.cards = hero_cards

        act = PlayerAction(
            player = player_name,
            action = action,
            amount = amount,
            street = street,
        )
        self._current_state.actions.append(act)

        # Atualiza UI
        self.table_status.update_street(street)
        self.table_status.update_board([str(c) for c in board_cards])
        spr = hero_player.stack / pot if pot > 0 else 0
        self.table_status.update_hero(
            [str(c) for c in hero_player.cards],
            hero_player.stack,
            spr,
        )

        color_map = {
            Action.FOLD: ACCENT_RED, Action.CHECK: TEXT_PRIMARY,
            Action.CALL: ACCENT_GREEN, Action.RAISE: ACCENT_YELLOW,
            Action.ALLIN: "#ff6b35",
        }
        log_color = color_map.get(action, TEXT_PRIMARY)
        amount_str = f" ${amount:.2f}" if amount > 0 else ""
        self.action_log.add_entry(
            f"{player_name}: {action.label()}{amount_str} (pot: ${pot:.2f})",
            log_color,
        )

    def _finish_hand(self):
        if not self._current_state or not self._writer:
            return

        try:
            hh_text = self._writer.write_game_state(self._current_state)
            self._hands_this_session += 1
            self.hands_label.setText(f"{self._hands_this_session} mãos")

            self.action_log.add_entry(
                f"✓ Mão #{self._current_state.hand_id[:8]} salva no HH", ACCENT_GREEN
            )

            # Emite para aba histórico
            from core.hand_history import HandHistoryWriter
            if hh_text:
                self.hand_completed.emit(self._current_state)

        except Exception as e:
            self.action_log.add_entry(f"Erro ao salvar: {e}", ACCENT_RED)

    def _choose_output(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Escolher pasta de saída", str(self._output_dir)
        )
        if folder:
            self._output_dir = Path(folder)
            self.output_label.setText(str(self._output_dir))
