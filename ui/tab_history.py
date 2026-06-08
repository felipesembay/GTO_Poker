"""
ui/tab_history.py
─────────────────────────────────────────────────────────────
Aba Histórico — visualizador de mãos importadas com análise
de desvio GTO por mão.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QFileDialog, QGroupBox, QHBoxLayout, QLabel,
    QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
    QTextEdit, QVBoxLayout, QWidget, QHeaderView, QProgressBar,
)

from core.hand_history import CompletedHand, HandHistoryParser
from core.poker import GameState, Action, Street
from ui.replayer import HandReplayerWidget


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


# ─── Worker de importação ─────────────────────────────────────────────────────

class ImportWorker(QThread):
    progress  = pyqtSignal(int, int)
    finished  = pyqtSignal(list)
    error     = pyqtSignal(str)

    def __init__(self, filepath: str):
        super().__init__()
        self.filepath = filepath

    def run(self):
        try:
            parser = HandHistoryParser()
            hands  = parser.parse_file(self.filepath)
            self.finished.emit(hands)
        except Exception as e:
            self.error.emit(str(e))


# ─── Visualizador de mão ──────────────────────────────────────────────────────

class HandDetailWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QLabel("DETALHES DA MÃO")
        header.setStyleSheet(f"""
            color: {TEXT_MUTED}; font-size: 10px; font-weight: 700;
            letter-spacing: 2px; padding: 10px 16px;
            background: {DARK_PANEL}; border-bottom: 1px solid {DARK_BORDER};
        """)
        layout.addWidget(header)

        # Cards / info
        info_bar = QWidget()
        info_bar.setStyleSheet(f"background: {DARK_SURFACE}; padding: 12px;")
        info_layout = QHBoxLayout(info_bar)
        info_layout.setContentsMargins(16, 10, 16, 10)

        self.hand_id_lbl  = self._info("ID", "—")
        self.hero_lbl     = self._info("HERO", "—")
        self.board_lbl    = self._info("BOARD", "—")
        self.pot_lbl      = self._info("POT", "—")
        self.result_lbl   = self._info("RESULTADO", "—")

        for w in [self.hand_id_lbl, self.hero_lbl, self.board_lbl, self.pot_lbl, self.result_lbl]:
            info_layout.addWidget(w)
        info_layout.addStretch()
        layout.addWidget(info_bar)

        # Raw HH
        self.hh_text = QTextEdit()
        self.hh_text.setReadOnly(True)
        self.hh_text.setStyleSheet(f"""
            QTextEdit {{
                background: {DARK_BG};
                color: {TEXT_PRIMARY};
                border: none;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 12px;
                padding: 12px;
                line-height: 1.6;
            }}
        """)
        layout.addWidget(self.hh_text)

    def _info(self, label: str, value: str) -> QWidget:
        w = QWidget()
        w.setStyleSheet(f"background: {DARK_PANEL}; border-radius: 6px; margin: 2px;")
        vl = QVBoxLayout(w)
        vl.setContentsMargins(10, 6, 10, 6)
        vl.setSpacing(2)

        val_lbl = QLabel(value)
        val_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 13px; font-weight: 700;")
        key_lbl = QLabel(label)
        key_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 10px; text-transform: uppercase; letter-spacing: 1px;")

        vl.addWidget(val_lbl)
        vl.addWidget(key_lbl)
        setattr(self, f"_{label.lower().replace(' ','_').replace('#','num')}_val", val_lbl)
        return w

    def show_hand(self, hand: CompletedHand):
        self._id_val.setText(f"#{hand.hand_id[:10]}")

        hero = next((p for p in hand.seats if p.is_hero), None)
        if hero and hero.cards:
            cards_str = " ".join(
                c.rank + {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}.get(c.suit, c.suit)
                for c in hero.cards
            )
            self._hero_val.setText(cards_str)
        else:
            self._hero_val.setText("?")

        board = hand.board
        if board:
            sym = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}
            board_str = " ".join(c.rank + sym.get(c.suit, c.suit) for c in board)
            self._board_val.setText(board_str)
        else:
            self._board_val.setText("—")

        self._pot_val.setText(f"${hand.total_pot:.2f}")

        if hand.winners:
            w_name = list(hand.winners.keys())[0]
            w_amt  = list(hand.winners.values())[0]
            self._resultado_val.setText(f"{w_name} +${w_amt:.2f}")
        else:
            self._resultado_val.setText("—")

        # Raw HH
        self.hh_text.setPlainText(self._build_raw(hand))

    def _build_raw(self, hand: CompletedHand) -> str:
        lines = [
            f"PokerStars Hand #{hand.hand_id}",
            f"Table: {hand.table_name}",
            f"Blinds: ${hand.small_blind:.2f}/${hand.big_blind:.2f}",
            f"Date: {hand.timestamp.strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "SEATS:",
        ]
        for p in hand.seats:
            hero_tag = " [HERO]" if p.is_hero else ""
            lines.append(f"  Seat {p.seat}: {p.name} ${p.stack:.2f}{hero_tag}")

        lines.append("")
        lines.append("*** HOLE CARDS ***")
        for p in hand.seats:
            if p.is_hero and p.cards:
                cards_str = " ".join(str(c) for c in p.cards)
                lines.append(f"  Dealt to {p.name}: [{cards_str}]")

        def fmt_acts(acts):
            for a in acts:
                amt = f" ${a.amount:.2f}" if a.amount else ""
                lines.append(f"  {a.player}: {a.action.label()}{amt}")

        fmt_acts(hand.preflop_actions)

        if hand.flop_cards:
            fc = " ".join(str(c) for c in hand.flop_cards)
            lines += ["", f"*** FLOP *** [{fc}]"]
            fmt_acts(hand.flop_actions)

        if hand.turn_card:
            fc = " ".join(str(c) for c in hand.flop_cards)
            lines += ["", f"*** TURN *** [{fc}] [{hand.turn_card}]"]
            fmt_acts(hand.turn_actions)

        if hand.river_card:
            fc = " ".join(str(c) for c in hand.flop_cards)
            tc = str(hand.turn_card) if hand.turn_card else ""
            lines += ["", f"*** RIVER *** [{fc} {tc}] [{hand.river_card}]"]
            fmt_acts(hand.river_actions)

        lines += ["", "*** SUMMARY ***", f"Total pot: ${hand.total_pot:.2f} | Rake: ${hand.rake:.2f}"]
        if hand.winners:
            for name, amt in hand.winners.items():
                lines.append(f"  {name} collected ${amt:.2f}")

        return "\n".join(lines)

    def show_game_state(self, state: GameState):
        """Mostra um GameState (de sessão ao vivo) em vez de CompletedHand."""
        self.hh_text.setPlainText(
            f"Mão ao vivo #{state.hand_id}\n"
            + f"Street: {state.street.name}\n"
            + f"Pot: ${state.pot:.2f}\n"
            + f"Board: {' '.join(str(c) for c in state.board)}\n\n"
            + "Ações:\n"
            + "\n".join(f"  {a}" for a in state.actions)
        )


# ─── Tabela de mãos ──────────────────────────────────────────────────────────

class HandsTableWidget(QTableWidget):
    hand_selected = pyqtSignal(object)   # CompletedHand ou GameState

    COLUMNS = ["#", "Data", "Blinds", "Hero", "Board", "Pot", "Resultado"]

    def __init__(self, parent=None):
        super().__init__(0, len(self.COLUMNS), parent)
        self.setHorizontalHeaderLabels(self.COLUMNS)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.setStyleSheet(f"""
            QTableWidget {{
                alternate-background-color: #191e28;
            }}
        """)
        self.itemSelectionChanged.connect(self._on_selection)
        self._hands: list = []

    def add_hand(self, hand) -> int:
        row = self.rowCount()
        self.insertRow(row)
        self._hands.append(hand)

        if isinstance(hand, CompletedHand):
            self._fill_completed(row, hand)
        else:
            self._fill_state(row, hand)
        return row

    def _fill_completed(self, row: int, hand: CompletedHand):
        hero = next((p for p in hand.seats if p.is_hero), None)
        hero_str = ""
        if hero and hero.cards:
            sym = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}
            hero_str = " ".join(c.rank + sym.get(c.suit, c.suit) for c in hero.cards)

        board_str = " ".join(str(c) for c in hand.board) if hand.board else "—"

        # Resultado na perspectiva do hero
        hero_won = hero and hero.name in hand.winners
        if hero_won:
            collected = hand.winners[hero.name]
            result_str   = f"+{collected:,.0f}"
            result_color = ACCENT_GREEN
        elif hero:
            result_str   = "−"
            result_color = ACCENT_RED
        else:
            result_str   = "—"
            result_color = TEXT_MUTED

        # Formato dos blinds: chips grandes sem '$'
        bb = hand.big_blind
        sb = hand.small_blind
        blind_str = (f"{sb:.2f}/{bb:.2f}" if bb < 10
                     else f"{sb:,.0f}/{bb:,.0f}")

        data = [
            f"#{hand.hand_id[:8]}",
            hand.timestamp.strftime("%H:%M:%S"),
            blind_str,
            hero_str or "?",
            board_str,
            f"{hand.total_pot:,.0f}",
            result_str,
        ]
        self._fill_row(row, data, result_color=result_color)

    def _fill_state(self, row: int, state: GameState):
        hero = state.hero
        hero_str = ""
        if hero and hero.cards:
            sym = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}
            hero_str = " ".join(c.rank + sym.get(c.suit, c.suit) for c in hero.cards)

        data = [
            f"#{state.hand_id[:8]}",
            "ao vivo",
            f"${state.small_blind:.2f}/${state.big_blind:.2f}",
            hero_str or "?",
            " ".join(str(c) for c in state.board) or "—",
            f"${state.pot:.2f}",
            state.street.name,
        ]
        self._fill_row(row, data, result_color=ACCENT_BLUE)

    def _fill_row(self, row: int, data: list[str], result_color: str = TEXT_PRIMARY):
        for col, text in enumerate(data):
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if col == len(data) - 1:
                item.setForeground(QColor(result_color))
            self.setItem(row, col, item)

    def _on_selection(self):
        rows = self.selectedIndexes()
        if not rows:
            return
        row = rows[0].row()
        if 0 <= row < len(self._hands):
            self.hand_selected.emit(self._hands[row])

    def clear_hands(self):
        self.setRowCount(0)
        self._hands.clear()




# ─── Aba principal ────────────────────────────────────────────────────────────

class HistoryTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._import_worker: ImportWorker | None = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)

        # ── Toolbar ───────────────────────────────────────────────────────────
        toolbar = QHBoxLayout()

        import_btn = QPushButton("📥  Importar HH")
        import_btn.setObjectName("primary")
        import_btn.setFixedHeight(38)
        import_btn.clicked.connect(self._import_file)

        clear_btn = QPushButton("Limpar")
        clear_btn.setFixedHeight(38)
        clear_btn.clicked.connect(self._clear)

        self.hand_count_lbl = QLabel("0 mãos")
        self.hand_count_lbl.setStyleSheet(f"color: {ACCENT_GREEN}; font-weight: 700;")

        self.loading_bar = QProgressBar()
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setVisible(False)
        self.loading_bar.setFixedWidth(180)
        self.loading_bar.setFixedHeight(8)

        toolbar.addWidget(import_btn)
        toolbar.addWidget(clear_btn)
        toolbar.addWidget(self.loading_bar)
        toolbar.addStretch()
        toolbar.addWidget(self.hand_count_lbl)
        layout.addLayout(toolbar)

        # ── Splitter: tabela + replayer ───────────────────────────────────────
        splitter = QSplitter(Qt.Orientation.Vertical)

        self.hands_table = HandsTableWidget()
        splitter.addWidget(self.hands_table)

        self.replayer = HandReplayerWidget()
        splitter.addWidget(self.replayer)

        splitter.setSizes([300, 500])
        layout.addWidget(splitter)

        self.hands_table.hand_selected.connect(self._on_hand_selected)

    def add_hand(self, hand):
        """Chamado pela aba de sessão quando uma mão é completada."""
        row = self.hands_table.add_hand(hand)
        self.hand_count_lbl.setText(f"{self.hands_table.rowCount()} mãos")
        self.hands_table.selectRow(row)

    def _import_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Importar Hand History", "",
            "Hand History (*.txt *.hh);;Todos os arquivos (*)"
        )
        if not path:
            return
        self.loading_bar.setVisible(True)
        self._import_worker = ImportWorker(path)
        self._import_worker.finished.connect(self._on_import_done)
        self._import_worker.error.connect(self._on_import_error)
        self._import_worker.start()

    def _on_import_done(self, hands: list[CompletedHand]):
        self.loading_bar.setVisible(False)
        for hand in hands:
            self.hands_table.add_hand(hand)
        self.hand_count_lbl.setText(f"{self.hands_table.rowCount()} mãos")

    def _on_import_error(self, msg: str):
        self.loading_bar.setVisible(False)
        print(f"[History] Erro de importação: {msg}")

    def _on_hand_selected(self, hand):
        if isinstance(hand, CompletedHand):
            self.replayer.show_hand(hand)
        elif isinstance(hand, GameState):
            self.replayer.show_game_state(hand)

    def _clear(self):
        self.hands_table.clear_hands()
        self.hand_count_lbl.setText("0 mãos")
