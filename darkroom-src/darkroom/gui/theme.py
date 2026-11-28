"""Elmohamdy Darkroom - dark photo-first theme carrying the author's identity.

Palette grounded from memory/knowledge/preferences/content-style.md: white and
red with yellow for emphasis (his stated style), black + gold from his logo /
cover pieces. Applied as: near-black photo workspace, white text, red primary
accent, gold for values/emphasis. Brand wordmark is styled text; his actual
ME logo file is not on this build machine (noted in reports).
"""

RED = "#c02739"
RED_HOVER = "#d43447"
RED_DARK = "#7e1a27"
GOLD = "#d9a62e"
GOLD_SOFT = "#b98f3f"
PANEL = "#161616"
PANEL_ALT = "#1d1d1d"
CANVAS = "#0a0a0a"
BORDER = "#2b2b2b"
TEXT = "#e8e8e8"
TEXT_DIM = "#9a9a9a"

QSS = f"""
* {{ font-family: "Segoe UI", "Noto Sans", sans-serif; font-size: 12px; }}
QMainWindow, QWidget {{ background: {PANEL}; color: {TEXT}; }}
QGraphicsView {{ background: {CANVAS}; border: none; }}
QDockWidget {{ color: {TEXT_DIM}; font-size: 11px; letter-spacing: 2px; }}
QDockWidget::title {{ background: {PANEL_ALT}; padding: 6px 12px;
                     border-bottom: 2px solid {RED_DARK}; }}
QListWidget {{ background: {PANEL}; border: none; outline: none; }}
QListWidget::item {{ padding: 4px; border-radius: 4px; color: {TEXT_DIM}; }}
QListWidget::item:selected {{ background: #2a1215; border: 1px solid {RED}; color: {TEXT}; }}
QListWidget::item:hover {{ background: #201414; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 6px; margin-top: 16px;
            padding-top: 12px; font-size: 11px; color: {GOLD}; letter-spacing: 2px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 6px; }}
QSlider::groove:horizontal {{ height: 3px; background: #333; border-radius: 1px; }}
QSlider::handle:horizontal {{ width: 12px; height: 12px; margin: -5px 0;
                             border-radius: 6px; background: #c8c8c8; }}
QSlider::handle:horizontal:hover {{ background: #ffffff; }}
QSlider::sub-page:horizontal {{ background: {RED}; border-radius: 1px; }}
QPushButton {{ background: #262626; border: 1px solid #3a3a3a; border-radius: 5px;
              padding: 7px 12px; color: {TEXT}; }}
QPushButton:hover {{ background: #303030; border-color: {GOLD_SOFT}; }}
QPushButton:pressed {{ background: #1c1c1c; }}
QPushButton:disabled {{ color: #666; background: #1e1e1e; border-color: #2a2a2a; }}
QPushButton#accent {{ background: {RED}; border-color: {RED}; color: #fff; font-weight: bold; }}
QPushButton#accent:hover {{ background: {RED_HOVER}; border-color: {RED_HOVER}; }}
/* Toolbar action buttons mirror QPushButton so the QAction-based Main toolbar (overflow-safe) looks identical */
QToolBar QToolButton {{ background: #262626; border: 1px solid #3a3a3a; border-radius: 5px;
              padding: 6px 7px; color: {TEXT}; }}
QToolBar QToolButton:hover {{ background: #303030; border-color: {GOLD_SOFT}; }}
QToolBar QToolButton:pressed, QToolBar QToolButton:checked {{ background: #1c1c1c; }}
QToolBar QToolButton:checked {{ border-color: {GOLD_SOFT}; }}
QToolBar QToolButton:disabled {{ color: #666; background: #1e1e1e; border-color: #2a2a2a; }}
QToolBar QToolButton#accent {{ background: {RED}; border-color: {RED}; color: #fff; font-weight: bold; }}
QToolBar QToolButton#accent:hover {{ background: {RED_HOVER}; border-color: {RED_HOVER}; }}
QToolBar QPushButton {{ padding: 6px 7px; }}
QLabel#value {{ color: {GOLD}; min-width: 36px; font-weight: bold; }}
QLabel#hint {{ color: #888; font-size: 11px; }}
QLabel#brandName {{ color: #ffffff; font-size: 17px; font-weight: bold; letter-spacing: 2px; }}
QLabel#brandSub {{ color: {RED}; font-size: 12px; font-weight: bold; letter-spacing: 3px; }}
QLabel#brandOwner {{ color: {GOLD}; font-size: 10px; letter-spacing: 2px; }}
QFrame#brandRule {{ background: {GOLD}; max-height: 1px; border: none; }}
QToolBar {{ background: {PANEL_ALT}; border-bottom: 1px solid #000; spacing: 8px; padding: 6px; }}
QStatusBar {{ background: {PANEL_ALT}; color: #999; }}
QToolTip {{ background: #222; color: {TEXT}; border: 1px solid {BORDER}; }}
"""

QSS += """
QScrollBar:vertical { background: #141414; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #3a3a3a; min-height: 30px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #555; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #141414; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: #3a3a3a; min-width: 30px; border-radius: 5px; }
QScrollBar::handle:horizontal:hover { background: #555; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollArea { border: none; }
"""

QSS += """
QGroupBox::indicator { width: 12px; height: 12px; }
QGroupBox:!checked { color: #8a8a8a; }
"""

QSS += """
QLineEdit#value { background: #1c1c1c; border: 1px solid #333; border-radius: 3px;
                  padding: 1px 4px; selection-background-color: #7e1a27; }
QLineEdit#value:focus { border-color: #d9a62e; }
"""
