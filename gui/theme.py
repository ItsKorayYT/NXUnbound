# SPDX-License-Identifier: GPL-3.0-only
# NXUnbound desktop visual system: obsidian dark-first surfaces, subtle violet accent, crisp hierarchy.
import os
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette

COLORS = {
    'canvas': '#0A0A0F',
    'sidebar': '#0E0E15',
    'surface': '#12121A',
    'elevated': '#191924',
    'control': '#222232',
    'control_hover': '#2B2B3F',
    'border': '#262638',
    'border_strong': '#383852',
    'accent': '#8B5CF6',
    'accent_hover': '#7C3AED',
    'accent_pressed': '#6D28D9',
    'accent_soft': '#A78BFA',
    'accent_wash': 'rgba(139, 92, 246, 0.16)',
    'text': '#F4F4F8',
    'text_secondary': '#A1A1B5',
    'text_muted': '#6E6E85',
    'ok': '#34D399',
    'ok_bg': 'rgba(52, 211, 153, 0.14)',
    'warn': '#FBBF24',
    'warn_bg': 'rgba(251, 191, 36, 0.14)',
    'error': '#F87171',
    'error_bg': 'rgba(248, 113, 113, 0.14)',
    'info': '#60A5FA',
}

STATUS_COLOUR = {
    'playable': COLORS['ok'],
    'wip': COLORS['warn'],
    'boots': COLORS['warn'],
    'experimental': COLORS['accent_soft'],
    'ios only': COLORS['text_muted'],
    'not supported': COLORS['error'],
}

STYLESHEET = f"""
/* Base */
QMainWindow, QWidget#RootCanvas {{
    background-color: {COLORS['canvas']};
    color: {COLORS['text']};
}}
QWidget {{
    color: {COLORS['text']};
    font-size: 13px;
}}
QToolTip {{
    background-color: {COLORS['elevated']};
    color: {COLORS['text']};
    border: 1px solid {COLORS['border_strong']};
    border-radius: 6px;
    padding: 6px 9px;
}}

/* Sidebar Rail */
QFrame#Sidebar {{
    background-color: {COLORS['sidebar']};
    border-right: 1px solid {COLORS['border']};
}}
QLabel#BrandTitle {{
    font-size: 18px;
    font-weight: 700;
    color: {COLORS['text']};
    letter-spacing: -0.3px;
}}
QLabel#BrandTagline {{
    font-size: 11px;
    color: {COLORS['text_muted']};
}}
QLabel#VersionBadge {{
    background-color: {COLORS['elevated']};
    color: {COLORS['accent_soft']};
    border: 1px solid {COLORS['border']};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton[nav="true"] {{
    background-color: transparent;
    color: {COLORS['text_secondary']};
    border: 1px solid transparent;
    border-radius: 8px;
    text-align: left;
    padding: 10px 14px;
    font-size: 13px;
    font-weight: 500;
}}
QPushButton[nav="true"]:hover {{
    background-color: {COLORS['elevated']};
    color: {COLORS['text']};
}}
QPushButton[nav="true"]:checked {{
    background-color: {COLORS['accent_wash']};
    color: {COLORS['text']};
    border: 1px solid rgba(139, 92, 246, 0.38);
    font-weight: 600;
}}
QPushButton#SidebarUtilBtn {{
    background-color: {COLORS['elevated']};
    color: {COLORS['text_secondary']};
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 12px;
    font-weight: 500;
    text-align: center;
}}
QPushButton#SidebarUtilBtn:hover {{
    background-color: {COLORS['control']};
    color: {COLORS['text']};
    border-color: {COLORS['border_strong']};
}}
QLabel#ReadyPill {{
    background-color: {COLORS['elevated']};
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 12px;
    font-weight: 600;
    color: {COLORS['text_secondary']};
}}
QLabel#ReadyPill[state="ok"] {{
    background-color: {COLORS['ok_bg']};
    border-color: rgba(52, 211, 153, 0.32);
    color: {COLORS['ok']};
}}
QLabel#ReadyPill[state="warn"] {{
    background-color: {COLORS['warn_bg']};
    border-color: rgba(251, 191, 36, 0.32);
    color: {COLORS['warn']};
}}

/* Page Headers */
QLabel#PageTitle {{
    font-size: 20px;
    font-weight: 700;
    color: {COLORS['text']};
    letter-spacing: -0.3px;
}}
QLabel#PageSubtitle {{
    font-size: 12.5px;
    color: {COLORS['text_secondary']};
}}
QLabel#SectionTitle {{
    font-size: 12px;
    font-weight: 700;
    color: {COLORS['text_secondary']};
    letter-spacing: 0.6px;
}}
QLabel#MutedHint {{
    color: {COLORS['text_secondary']};
    font-size: 12px;
}}

/* Cards & Wells */
QFrame[card="true"] {{
    background-color: {COLORS['surface']};
    border: 1px solid {COLORS['border']};
    border-radius: 12px;
}}
QFrame[well="true"] {{
    background-color: {COLORS['elevated']};
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
}}
QFrame#InfoBanner {{
    background-color: rgba(139, 92, 246, 0.08);
    border: 1px solid rgba(139, 92, 246, 0.25);
    border-radius: 10px;
}}

/* Inputs */
QLineEdit, QComboBox, QSpinBox {{
    background-color: {COLORS['elevated']};
    color: {COLORS['text']};
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    padding: 7px 11px;
    min-height: 18px;
    selection-background-color: {COLORS['accent']};
    selection-color: #FFFFFF;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{
    border-color: {COLORS['border_strong']};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border-color: {COLORS['accent']};
    background-color: #1D1D2B;
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{
    background-color: #13131B;
    color: {COLORS['text_muted']};
    border-color: #1F1F2D;
}}
QComboBox::drop-down {{
    border: none;
    width: 26px;
}}
QComboBox QAbstractItemView {{
    background-color: {COLORS['elevated']};
    color: {COLORS['text']};
    border: 1px solid {COLORS['border_strong']};
    selection-background-color: {COLORS['accent']};
    selection-color: #FFFFFF;
    outline: none;
    padding: 4px;
}}
QSpinBox::up-button, QSpinBox::down-button {{
    background-color: {COLORS['control']};
    border: none;
    width: 20px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background-color: {COLORS['control_hover']};
}}

/* Buttons */
QPushButton {{
    background-color: {COLORS['control']};
    color: {COLORS['text']};
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: {COLORS['control_hover']};
    border-color: {COLORS['border_strong']};
}}
QPushButton:pressed {{
    background-color: {COLORS['elevated']};
}}
QPushButton:disabled {{
    background-color: #15151F;
    color: {COLORS['text_muted']};
    border-color: #1E1E2C;
}}
QPushButton[variant="primary"] {{
    background-color: {COLORS['accent']};
    color: #FFFFFF;
    border: 1px solid #9F7AEA;
    font-weight: 600;
    padding: 9px 20px;
}}
QPushButton[variant="primary"]:hover {{
    background-color: {COLORS['accent_hover']};
    border-color: {COLORS['accent_soft']};
}}
QPushButton[variant="primary"]:pressed {{
    background-color: {COLORS['accent_pressed']};
}}
QPushButton[variant="primary"]:disabled {{
    background-color: #26213A;
    color: #7D749C;
    border-color: #30284A;
}}
QPushButton[variant="danger"] {{
    background-color: rgba(248, 113, 113, 0.14);
    color: {COLORS['error']};
    border: 1px solid rgba(248, 113, 113, 0.35);
    font-weight: 600;
}}
QPushButton[variant="danger"]:hover {{
    background-color: rgba(248, 113, 113, 0.24);
}}
QPushButton[variant="danger"]:disabled {{
    background-color: #15151F;
    color: {COLORS['text_muted']};
    border-color: #1E1E2C;
}}
QPushButton[variant="pill"] {{
    background-color: {COLORS['elevated']};
    color: {COLORS['text_secondary']};
    border: 1px solid {COLORS['border']};
    border-radius: 14px;
    padding: 4px 12px;
    font-size: 12px;
}}
QPushButton[variant="pill"]:hover {{
    color: {COLORS['text']};
    border-color: {COLORS['border_strong']};
}}
QPushButton[variant="pill"]:checked {{
    background-color: {COLORS['accent_wash']};
    color: {COLORS['accent_soft']};
    border-color: {COLORS['accent']};
    font-weight: 600;
}}
QPushButton[variant="disclosure"] {{
    background-color: transparent;
    color: {COLORS['accent_soft']};
    border: none;
    padding: 4px 2px;
    text-align: left;
    font-size: 12.5px;
    font-weight: 600;
}}
QPushButton[variant="disclosure"]:hover {{
    color: {COLORS['text']};
}}

/* Checkboxes */
QCheckBox {{
    spacing: 8px;
    color: {COLORS['text']};
    padding: 2px 0;
}}
QCheckBox:disabled {{
    color: {COLORS['text_muted']};
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 5px;
    border: 1px solid {COLORS['border_strong']};
    background-color: {COLORS['elevated']};
}}
QCheckBox::indicator:hover {{
    border-color: {COLORS['accent_soft']};
}}
QCheckBox::indicator:checked {{
    background-color: {COLORS['accent']};
    border-color: {COLORS['accent_soft']};
}}

/* Progress Bar */
QProgressBar {{
    background-color: {COLORS['elevated']};
    border: 1px solid {COLORS['border']};
    border-radius: 6px;
    text-align: center;
    color: {COLORS['text']};
    font-size: 11px;
    font-weight: 600;
    min-height: 14px;
    max-height: 16px;
}}
QProgressBar::chunk {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #7C3AED, stop:1 #A78BFA);
    border-radius: 5px;
}}

/* Tables, Trees & Logs */
QTableWidget, QTreeWidget {{
    background-color: {COLORS['elevated']};
    alternate-background-color: #151520;
    color: {COLORS['text']};
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    gridline-color: #202030;
    outline: none;
}}
QTableWidget::item, QTreeWidget::item {{
    padding: 6px 8px;
    border: none;
}}
QTableWidget::item:selected, QTreeWidget::item:selected {{
    background-color: {COLORS['accent_wash']};
    color: {COLORS['text']};
}}
QHeaderView::section {{
    background-color: {COLORS['surface']};
    color: {COLORS['text_secondary']};
    border: none;
    border-bottom: 1px solid {COLORS['border']};
    padding: 7px 9px;
    font-size: 11.5px;
    font-weight: 600;
}}
QPlainTextEdit {{
    background-color: #0D0D14;
    color: #D4D4E4;
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    padding: 8px;
    selection-background-color: {COLORS['accent']};
}}
QSplitter::handle {{
    background-color: {COLORS['border']};
    width: 2px;
    height: 2px;
    margin: 2px 4px;
    border-radius: 1px;
}}

/* Scroll Areas & Bars */
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 9px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #2C2C42;
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: #424262;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 9px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: #2C2C42;
    border-radius: 4px;
    min-width: 28px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none;
    width: 0px;
}}
"""


def apply_theme(app):
    """Apply the NXUnbound dark-first palette, font stack, and QSS stylesheet to QApplication."""
    app.setStyle('Fusion')
    if os.name == 'nt':
        for fn in ('segoeui.ttf', 'segoeuib.ttf', 'seguisb.ttf'):
            fp = Path(r'C:\Windows\Fonts') / fn
            if fp.is_file():
                QFontDatabase.addApplicationFont(str(fp))
        app.setFont(QFont('Segoe UI', 10))
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(COLORS['canvas']))
    pal.setColor(QPalette.WindowText, QColor(COLORS['text']))
    pal.setColor(QPalette.Base, QColor(COLORS['elevated']))
    pal.setColor(QPalette.AlternateBase, QColor('#151520'))
    pal.setColor(QPalette.ToolTipBase, QColor(COLORS['elevated']))
    pal.setColor(QPalette.ToolTipText, QColor(COLORS['text']))
    pal.setColor(QPalette.Text, QColor(COLORS['text']))
    pal.setColor(QPalette.PlaceholderText, QColor(COLORS['text_muted']))
    pal.setColor(QPalette.Button, QColor(COLORS['control']))
    pal.setColor(QPalette.ButtonText, QColor(COLORS['text']))
    pal.setColor(QPalette.Highlight, QColor(COLORS['accent']))
    pal.setColor(QPalette.HighlightedText, QColor('#FFFFFF'))
    pal.setColor(QPalette.Link, QColor(COLORS['accent_soft']))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET)
