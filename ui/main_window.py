"""
ui/main_window.py
─────────────────────────────────────────────────────────────
Janela principal do GTO Solver.
Interface completa com abas: Analisador, Sessão, Histórico, Treinamento.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PyQt6.QtCore import (QSize, Qt, QThread, QTimer, pyqtSignal)
from PyQt6.QtGui import (QColor, QFont, QIcon, QPalette)
from PyQt6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel,
    QMainWindow, QMessageBox, QProgressBar, QPushButton,
    QSizePolicy, QSplitter, QStatusBar, QTabWidget,
    QVBoxLayout, QWidget,
)

# ── Tabs ──────────────────────────────────────────────────────────────────────
from .tab_analyzer import AnalyzerTab
from .tab_history  import HistoryTab
from .tab_trainer  import TrainerTab


# ─── Paleta de cores ──────────────────────────────────────────────────────────

DARK_BG       = "#0d0f14"
DARK_SURFACE  = "#161a22"
DARK_PANEL    = "#1d2230"
DARK_BORDER   = "#2a3040"
ACCENT_GREEN  = "#00e5a0"
ACCENT_BLUE   = "#3d8ef0"
ACCENT_RED    = "#f03d5f"
ACCENT_YELLOW = "#f5c842"
TEXT_PRIMARY  = "#e8eaf0"
TEXT_MUTED    = "#6b7280"

STYLESHEET = f"""
/* ── Base ── */
QMainWindow, QWidget {{
    background-color: {DARK_BG};
    color: {TEXT_PRIMARY};
    font-family: 'JetBrains Mono', 'Consolas', 'Courier New', monospace;
    font-size: 13px;
}}

/* ── Tabs ── */
QTabWidget::pane {{
    border: 1px solid {DARK_BORDER};
    background: {DARK_SURFACE};
    border-radius: 8px;
}}
QTabBar::tab {{
    background: {DARK_PANEL};
    color: {TEXT_MUTED};
    padding: 10px 24px;
    border: none;
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}}
QTabBar::tab:selected {{
    background: {DARK_SURFACE};
    color: {ACCENT_GREEN};
    border-bottom: 2px solid {ACCENT_GREEN};
}}
QTabBar::tab:hover:!selected {{
    color: {TEXT_PRIMARY};
    background: #222840;
}}

/* ── Botões ── */
QPushButton {{
    background: {DARK_PANEL};
    color: {TEXT_PRIMARY};
    border: 1px solid {DARK_BORDER};
    border-radius: 6px;
    padding: 8px 20px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton:hover {{
    background: #252d3d;
    border-color: {ACCENT_BLUE};
    color: {ACCENT_BLUE};
}}
QPushButton:pressed {{ background: #1a2030; }}
QPushButton:disabled {{ color: #3a4050; border-color: #2a3040; }}

QPushButton#primary {{
    background: {ACCENT_GREEN};
    color: #0a1a14;
    border: none;
}}
QPushButton#primary:hover {{ background: #00ffb3; }}

QPushButton#danger {{
    background: {ACCENT_RED};
    color: white;
    border: none;
}}
QPushButton#danger:hover {{ background: #ff4d6a; }}

/* ── Inputs ── */
QLineEdit, QTextEdit, QPlainTextEdit {{
    background: {DARK_PANEL};
    color: {TEXT_PRIMARY};
    border: 1px solid {DARK_BORDER};
    border-radius: 6px;
    padding: 8px 12px;
    selection-background-color: {ACCENT_BLUE};
}}
QLineEdit:focus, QTextEdit:focus {{
    border-color: {ACCENT_BLUE};
}}

/* ── ComboBox ── */
QComboBox {{
    background: {DARK_PANEL};
    color: {TEXT_PRIMARY};
    border: 1px solid {DARK_BORDER};
    border-radius: 6px;
    padding: 7px 12px;
    min-width: 120px;
}}
QComboBox:hover {{ border-color: {ACCENT_BLUE}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{
    background: {DARK_PANEL};
    color: {TEXT_PRIMARY};
    border: 1px solid {DARK_BORDER};
    selection-background-color: {ACCENT_BLUE};
}}

/* ── Tabela ── */
QTableWidget {{
    background: {DARK_SURFACE};
    color: {TEXT_PRIMARY};
    border: 1px solid {DARK_BORDER};
    gridline-color: {DARK_BORDER};
    border-radius: 6px;
}}
QTableWidget::item {{ padding: 6px 12px; }}
QTableWidget::item:selected {{
    background: #1e3050;
    color: {TEXT_PRIMARY};
}}
QHeaderView::section {{
    background: {DARK_PANEL};
    color: {TEXT_MUTED};
    padding: 8px 12px;
    border: none;
    border-bottom: 1px solid {DARK_BORDER};
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}}

/* ── Scroll ── */
QScrollBar:vertical {{
    background: {DARK_SURFACE};
    width: 8px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical {{
    background: {DARK_BORDER};
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: {TEXT_MUTED}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}

/* ── Progress Bar ── */
QProgressBar {{
    background: {DARK_PANEL};
    border: 1px solid {DARK_BORDER};
    border-radius: 4px;
    height: 8px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT_GREEN}, stop:1 {ACCENT_BLUE});
    border-radius: 4px;
}}

/* ── Labels especiais ── */
QLabel#title {{
    font-size: 22px;
    font-weight: 700;
    color: {TEXT_PRIMARY};
    letter-spacing: -0.5px;
}}
QLabel#subtitle {{
    font-size: 12px;
    color: {TEXT_MUTED};
    letter-spacing: 1px;
    text-transform: uppercase;
}}
QLabel#stat_value {{
    font-size: 28px;
    font-weight: 700;
    color: {ACCENT_GREEN};
}}
QLabel#stat_label {{
    font-size: 10px;
    color: {TEXT_MUTED};
    text-transform: uppercase;
    letter-spacing: 1px;
}}

/* ── Status Bar ── */
QStatusBar {{
    background: {DARK_PANEL};
    color: {TEXT_MUTED};
    border-top: 1px solid {DARK_BORDER};
    padding: 4px 12px;
    font-size: 11px;
}}

/* ── Splitter ── */
QSplitter::handle {{
    background: {DARK_BORDER};
    width: 1px;
    height: 1px;
}}

/* ── Group Box ── */
QGroupBox {{
    color: {TEXT_MUTED};
    border: 1px solid {DARK_BORDER};
    border-radius: 8px;
    margin-top: 16px;
    padding: 12px;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 0 8px;
    left: 12px;
}}

/* ── Slider ── */
QSlider::groove:horizontal {{
    background: {DARK_PANEL};
    height: 4px;
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {ACCENT_BLUE};
    width: 14px;
    height: 14px;
    border-radius: 7px;
    margin: -5px 0;
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT_BLUE};
    border-radius: 2px;
}}

/* ── SpinBox ── */
QSpinBox, QDoubleSpinBox {{
    background: {DARK_PANEL};
    color: {TEXT_PRIMARY};
    border: 1px solid {DARK_BORDER};
    border-radius: 6px;
    padding: 6px 10px;
}}
QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT_BLUE}; }}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    background: {DARK_BORDER};
    border: none;
    width: 16px;
}}
"""


# ─── Header widget ─────────────────────────────────────────────────────────────

class HeaderWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(64)
        self.setStyleSheet(f"background: {DARK_PANEL}; border-bottom: 1px solid {DARK_BORDER};")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 0, 24, 0)

        # Logo / título
        logo_label = QLabel("♠ GTO Solver")
        logo_label.setObjectName("title")
        logo_label.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {ACCENT_GREEN};")

        subtitle = QLabel("v1.0 — Texas Hold'em No Limit")
        subtitle.setObjectName("subtitle")

        left = QVBoxLayout()
        left.setSpacing(1)
        left.addWidget(logo_label)
        left.addWidget(subtitle)

        # Status indicadores
        self.status_label = QLabel("● OFFLINE")
        self.status_label.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700;")

        layout.addLayout(left)
        layout.addStretch()
        layout.addWidget(self.status_label)

    def set_online(self, online: bool):
        if online:
            self.status_label.setText("● AO VIVO")
            self.status_label.setStyleSheet(f"color: {ACCENT_GREEN}; font-size: 11px; font-weight: 700;")
        else:
            self.status_label.setText("● OFFLINE")
            self.status_label.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; font-weight: 700;")


# ─── Janela principal ─────────────────────────────────────────────────────────

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GTO Solver — Texas Hold'em")
        self.setMinimumSize(1280, 820)
        self.resize(1400, 900)
        self.setStyleSheet(STYLESHEET)
        self._build_ui()
        self._setup_status_bar()

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header
        self.header = HeaderWidget()
        root.addWidget(self.header)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)

        self.tab_analyzer = AnalyzerTab()
        self.tab_history  = HistoryTab()
        self.tab_trainer  = TrainerTab()

        self.tabs.addTab(self.tab_analyzer, "  Analisador  ")
        self.tabs.addTab(self.tab_history,  "  Histórico  ")
        self.tabs.addTab(self.tab_trainer,  "  Treinamento CFR  ")

        root.addWidget(self.tabs)

    def _setup_status_bar(self):
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("GTO Solver iniciado — analise uma mão ou importe históricos")

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(180)
        self.progress_bar.setFixedHeight(14)
        self.progress_bar.setVisible(False)
        self.status_bar.addPermanentWidget(self.progress_bar)

    def show_progress(self, value: int, maximum: int = 100):
        self.progress_bar.setVisible(True)
        self.progress_bar.setMaximum(maximum)
        self.progress_bar.setValue(value)
        if value >= maximum:
            QTimer.singleShot(1500, lambda: self.progress_bar.setVisible(False))

    def set_status(self, msg: str):
        self.status_bar.showMessage(msg)


# ─── Entry point ──────────────────────────────────────────────────────────────

def run_app():
    app = QApplication(sys.argv)
    app.setApplicationName("GTO Solver")
    app.setApplicationVersion("1.0")

    # Força modo escuro no sistema
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window,          QColor(DARK_BG))
    palette.setColor(QPalette.ColorRole.WindowText,      QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Base,            QColor(DARK_SURFACE))
    palette.setColor(QPalette.ColorRole.AlternateBase,   QColor(DARK_PANEL))
    palette.setColor(QPalette.ColorRole.Text,            QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Button,          QColor(DARK_PANEL))
    palette.setColor(QPalette.ColorRole.ButtonText,      QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Highlight,       QColor(ACCENT_BLUE))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(TEXT_PRIMARY))
    app.setPalette(palette)

    window = MainWindow()
    window.show()
    sys.exit(app.exec())
