"""Visual language: deep purple / black, bright accents, big rounded shapes."""
from __future__ import annotations

BG = "#0B0612"
BG_RAISED = "#140B22"
BG_CARD = "#1B1030"
BORDER = "#2C1B47"
TEXT = "#F3ECFF"
TEXT_DIM = "#A493C4"
TEXT_FAINT = "#6E5C90"
PINK = "#FF3D9A"
VIOLET = "#A855F7"
CYAN = "#3DE7FF"
GOLD = "#FFC43D"
GREEN = "#3DFFA8"
RED = "#FF4D6D"
AMBER = "#FFB020"

FONT_STACK = "'Inter', 'Segoe UI Variable Display', 'Segoe UI', 'SF Pro Display', 'Helvetica Neue', 'Noto Sans', sans-serif"

QSS = f"""
* {{
    font-family: {FONT_STACK};
    color: {TEXT};
}}
QMainWindow, #root {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0E0717, stop:0.55 {BG}, stop:1 #12061C);
}}
QToolTip {{
    background: {BG_CARD}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px 8px; border-radius: 6px;
}}
QLabel#subtitle {{ color: {TEXT_DIM}; font-size: 12px; letter-spacing: 1px; }}
QLabel#sectionTitle {{
    color: {TEXT_FAINT}; font-size: 11px; font-weight: 700; letter-spacing: 2px; padding-top: 6px;
}}
QLabel#hint {{ color: {TEXT_FAINT}; font-size: 11px; }}

/* ---------- settings panel ---------- */
#settingsPanel {{
    background: {BG_RAISED}; border: 1px solid {BORDER}; border-radius: 18px;
}}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 4px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}

QComboBox, QLineEdit {{
    background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 10px; padding: 7px 10px; min-height: 18px;
    selection-background-color: {VIOLET};
}}
QComboBox:hover, QLineEdit:hover {{ border-color: {VIOLET}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {BG_CARD}; border: 1px solid {BORDER}; selection-background-color: #3A1F63; outline: none; padding: 4px;
}}
QSlider::groove:horizontal {{ height: 6px; background: {BORDER}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {VIOLET}, stop:1 {PINK}); border-radius: 3px;
}}
QSlider::handle:horizontal {{
    background: {TEXT}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; border: 2px solid {PINK};
}}
QCheckBox {{ spacing: 8px; color: {TEXT_DIM}; }}
QCheckBox::indicator {{
    width: 18px; height: 18px; border-radius: 6px; border: 1px solid {BORDER}; background: {BG_CARD};
}}
QCheckBox::indicator:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {VIOLET}, stop:1 {PINK}); border-color: {PINK};
}}

/* ---------- small buttons ---------- */
QPushButton#ghost {{
    background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 10px; padding: 8px 14px; color: {TEXT_DIM};
    font-weight: 600;
}}
QPushButton#ghost:hover {{ border-color: {VIOLET}; color: {TEXT}; }}
QPushButton#ghost:checked {{ border-color: {PINK}; color: {TEXT}; background: #2A1240; }}
QPushButton#iconButton {{
    background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 12px; font-size: 18px; padding: 0;
    min-width: 40px; min-height: 40px; max-width: 40px; max-height: 40px;
}}
QPushButton#iconButton:hover, QPushButton#iconButton:checked {{ border-color: {PINK}; background: #2A1240; }}
QPushButton#vcamButton {{
    border-radius: 12px; padding: 10px 18px; font-weight: 800; letter-spacing: 1px; font-size: 13px;
    border: 1px solid {BORDER}; background: {BG_CARD};
}}
QPushButton#vcamButton:hover {{ border-color: {CYAN}; }}
QPushButton#vcamButton[live="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0C5F55, stop:1 #12406E); border-color: {GREEN};
}}

/* ---------- main controls ---------- */
QPushButton[role="big"] {{
    border-radius: 18px; padding: 16px 10px; font-size: 18px; font-weight: 900; letter-spacing: 3px;
    border: 1px solid rgba(255,255,255,0.10); min-height: 34px;
}}
QPushButton[role="big"]:disabled {{ color: rgba(255,255,255,0.35); }}
QPushButton#enterButton {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #11B5A4, stop:1 #2F6BFF); }}
QPushButton#enterButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #19D3BF, stop:1 #4B82FF); }}
QPushButton#exitButton {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF3D9A, stop:1 #A21CAF); }}
QPushButton#exitButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #FF63AE, stop:1 #BE2BCC); }}
QPushButton#randomButton {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #7C3AED, stop:1 #4C1D95); }}
QPushButton#randomButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #9358F5, stop:1 #5B26B0); }}
QPushButton#resetButton {{ background: {BG_CARD}; border: 1px solid {BORDER}; color: {TEXT_DIM}; }}
QPushButton#resetButton:hover {{ border-color: {TEXT_DIM}; color: {TEXT}; }}
QPushButton[role="big"][compact="true"] {{ padding: 9px 8px; font-size: 15px; min-height: 20px; border-radius: 14px; }}
QPushButton[role="big"]:pressed {{ padding-top: 18px; padding-bottom: 14px; }}
"""
