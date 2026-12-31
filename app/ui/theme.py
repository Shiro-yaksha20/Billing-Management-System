"""Application theme and stylesheet."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtGui import QColor, QPalette

COLORS = {
    "page": "#f6f3fa",
    "card": "#ffffff",
    "tint": "#eae4f3",
    "accent": "#6b5594",
    "accent_hover": "#58457c",
    "danger": "#a63a3a",
    "text": "#2b2438",
    "text_soft": "#574d69",
    "border": "#d6cce4",
}

STYLESHEET = """
QMainWindow, QDialog, QMessageBox { background-color: %(page)s; }
QLabel, QCheckBox { color: %(text)s; font-size: 14px; }
QLabel#page_title { font-size: 26px; font-weight: 700; }
QLabel#stat_label { color: %(text_soft)s; font-size: 13px; }
QLabel#stat_value { font-size: 24px; font-weight: 700; }
QLabel#bill_total { font-size: 28px; font-weight: 700; }
QLabel#missing { color: %(text_soft)s; }

QWidget#nav_panel { background-color: %(text)s; }
QLabel#nav_name { color: white; font-size: 16px; font-weight: 700; padding: 18px 20px 4px 20px; }

QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }

QListWidget#nav_sidebar {
    background-color: %(text)s;
    color: #e4ddf0;
    border: none;
    padding-top: 10px;
    font-size: 15px;
    outline: 0;
}
QListWidget#nav_sidebar::item { padding: 13px 20px; }
QListWidget#nav_sidebar::item:hover { background-color: #3a3150; }
QListWidget#nav_sidebar::item:selected {
    background-color: %(accent)s;
    color: white;
}

QFrame#stat_card {
    background-color: %(card)s;
    border: 1px solid %(border)s;
    border-radius: 6px;
}

QGroupBox {
    background-color: %(card)s;
    border: 1px solid %(border)s;
    border-radius: 6px;
    margin-top: 30px;
    padding: 12px;
    font-size: 15px;
    font-weight: 700;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    padding: 4px 0;
    color: %(text)s;
}

QPushButton {
    background-color: %(card)s;
    color: %(text)s;
    border: 1px solid %(accent)s;
    border-radius: 6px;
    padding: 9px 18px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton:hover { background-color: %(tint)s; }
QPushButton:focus { border: 2px solid %(text)s; padding: 8px 17px; }
QPushButton:disabled { color: %(text_soft)s; border-color: %(border)s; }
QPushButton#btn_primary {
    background-color: %(accent)s;
    color: white;
}
QPushButton#btn_primary:hover { background-color: %(accent_hover)s; }
QPushButton#btn_danger { color: %(danger)s; border-color: %(danger)s; }

QLineEdit, QTextEdit, QComboBox, QDateEdit, QSpinBox {
    background-color: %(card)s;
    color: %(text)s;
    border: 1px solid #9a8cb0;
    border-radius: 6px;
    padding: 7px 10px;
    font-size: 14px;
}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QDateEdit:focus {
    border: 2px solid %(accent)s;
    padding: 6px 9px;
}

QComboBox::drop-down, QDateEdit::drop-down { border: none; width: 26px; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url("%(chevron)s"); width: 12px; height: 12px; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #b9abd0; border-radius: 5px; min-height: 32px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }

QTableWidget {
    background-color: %(card)s;
    alternate-background-color: %(page)s;
    color: %(text)s;
    border: 1px solid %(border)s;
    border-radius: 6px;
    qproperty-showGrid: false;
    font-size: 14px;
    selection-background-color: %(tint)s;
    selection-color: %(text)s;
}
QTableWidget::item { padding: 7px 10px; }
QGroupBox QTableWidget, QTabWidget QTableWidget { border: none; border-radius: 0; }
QHeaderView { qproperty-defaultAlignment: 'AlignLeft | AlignVCenter'; background-color: %(card)s; border: none; }
QHeaderView::section {
    background-color: %(card)s;
    color: %(text_soft)s;
    border: none;
    border-bottom: 1px solid %(accent)s;
    padding: 9px 13px;
    font-size: 13px;
    font-weight: 600;
}

QTabWidget::pane { border: 1px solid %(border)s; background-color: %(card)s; }
QTabBar::tab {
    color: %(text_soft)s;
    padding: 10px 18px;
    font-size: 14px;
    border-bottom: 3px solid transparent;
}
QTabBar::tab:selected { color: %(text)s; border-bottom: 3px solid %(accent)s; }
""" % {**COLORS, "chevron": (Path(__file__).parent / "chevron.svg").as_posix()}


def apply_theme(app) -> None:
    """Apply the application theme.

    The palette covers what the stylesheet does not name, so a dark Windows
    theme cannot leak white-on-white text into the app.
    """
    app.setStyle("Fusion")
    role = QPalette.ColorRole
    palette = QPalette()
    for target, name in (
        (role.Window, "page"),
        (role.Base, "card"),
        (role.AlternateBase, "page"),
        (role.Button, "card"),
        (role.Highlight, "accent"),
        (role.WindowText, "text"),
        (role.Text, "text"),
        (role.ButtonText, "text"),
        (role.PlaceholderText, "text_soft"),
    ):
        palette.setColor(target, QColor(COLORS[name]))
    palette.setColor(role.HighlightedText, QColor("white"))
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET)
