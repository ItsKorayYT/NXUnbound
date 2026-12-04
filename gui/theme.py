# SPDX-License-Identifier: GPL-3.0-only
# NXUnbound desktop visual system: obsidian dark surfaces, charcoal cards and violet actions.
import os
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette

COLORS = {
    'canvas': '#0D0E14',
    'sidebar': '#12141C',
    'surface': '#161822',
    'elevated': '#1D202D',
    'control': '#242838',
    'control_hover': '#2E3347',
    'border': '#2A2E40',
    'border_strong': '#3E445E',
    'accent': '#8B5CF6',
    'accent_btn': '#7C3AED',
    'accent_hover': '#8B5CF6',
    'accent_pressed': '#6D28D9',
    'accent_soft': '#B49CFC',
    'accent_wash': 'rgba(139, 92, 246, 0.16)',
    'on_accent': '#FFFFFF',
    'on_badge': '#0D0E14',
    'text': '#F2F3F8',
    'text_secondary': '#A0A5BA',
    'text_muted': '#6E748C',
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
QMainWindow, QDialog, QMessageBox, QWidget#RootCanvas {{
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
QLabel#BrandTitle {{ font-size: 19px; font-weight: 700; color: {COLORS['text']}; }}
QLabel#BrandTagline, QLabel#NavGroup {{ font-size: 11px; color: {COLORS['text_secondary']}; }}
QLabel#NavGroup {{ padding-left: 9px; font-weight: 600; }}
QPushButton[nav="true"], QPushButton#SidebarUtilBtn {{
    background: transparent; color: #D8DCEB; border: 1px solid transparent;
    border-radius: 7px; text-align: left; padding: 10px 9px;
}}
QPushButton[nav="true"]:hover, QPushButton#SidebarUtilBtn:hover {{ background: #1C1F2B; color: #FFFFFF; }}
QPushButton[nav="true"]:checked {{ background: rgba(139, 92, 246, 0.16); color: #FFFFFF; border-color: rgba(139, 92, 246, 0.45); font-weight: 600; }}
QPushButton#SidebarUtilBtn {{ font-size: 12px; padding: 6px 9px; color: {COLORS['text_secondary']}; }}
QPushButton#ReadyPill {{
    background: #191C27; color: #DCE0EE; border: 1px solid {COLORS['border']};
    border-radius: 7px; text-align: left; padding: 8px 10px; font-size: 12px;
}}
QPushButton#ReadyPill[state="ok"] {{ color: {COLORS['ok']}; }}
QPushButton#ReadyPill[state="warn"] {{ color: {COLORS['warn']}; }}
QFrame#SourceCard {{
    background: #181A27;
    border: 1px solid rgba(139, 92, 246, 0.36);
    border-radius: 12px;
}}
QFrame#SourceCard[dragging="true"] {{
    background: #202336;
    border: 2px solid {COLORS['accent']};
}}
QLabel#SourceIcon {{
    background: rgba(139, 92, 246, 0.16);
    border: 1px solid rgba(139, 92, 246, 0.38);
    border-radius: 10px;
}}
QRadioButton[packageFormat="true"] {{
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    padding: 11px 12px;
    background: {COLORS['elevated']};
    color: {COLORS['text_secondary']};
    font-weight: 600;
    spacing: 8px;
}}
QRadioButton[packageFormat="true"]:checked {{
    background: rgba(139, 92, 246, 0.16);
    border-color: {COLORS['accent']};
    color: {COLORS['text']};
}}
QRadioButton[packageFormat="true"]:hover, QRadioButton[packageFormat="true"]:focus {{
    border-color: {COLORS['accent_soft']};
    color: {COLORS['text']};
}}
QRadioButton[packageFormat="true"]::indicator {{
    width: 10px;
    height: 10px;
    border: 2px solid {COLORS['border_strong']};
    border-radius: 7px;
    background: {COLORS['canvas']};
}}
QRadioButton[packageFormat="true"]::indicator:checked {{
    background: {COLORS['accent']};
    border-color: {COLORS['accent']};
}}
QLabel#SourceTitle {{ font-weight: 700; font-size: 18px; color: {COLORS['text']}; }}
QFrame#BuildBar {{ background: {COLORS['sidebar']}; border-top: 1px solid {COLORS['border']}; }}

/* Page Headers */
QLabel#PageTitle {{
    font-size: 28px;
    font-weight: 700;
    color: {COLORS['text']};
    letter-spacing: -0.3px;
}}
QLabel#PageSubtitle {{
    font-size: 13px;
    color: {COLORS['text_secondary']};
}}
QLabel#SectionTitle {{
    font-size: 15px;
    font-weight: 650;
    color: {COLORS['text']};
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
    background-color: rgba(139, 92, 246, 0.10);
    border: 1px solid rgba(139, 92, 246, 0.28);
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
    selection-color: {COLORS['on_accent']};
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{
    border-color: {COLORS['border_strong']};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border-color: {COLORS['accent']};
    background-color: #212536;
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{
    background-color: #141620;
    color: {COLORS['text_muted']};
    border-color: #232636;
}}
QComboBox::drop-down {{
    border: none;
    width: 26px;
}}
QComboBox QAbstractItemView {{
    background-color: {COLORS['elevated']};
    color: {COLORS['text']};
    border: 1px solid {COLORS['border_strong']};
    selection-background-color: {COLORS['accent_btn']};
    selection-color: {COLORS['on_accent']};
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
    background-color: #151722;
    color: {COLORS['text_muted']};
    border-color: #232636;
}}
QPushButton[variant="primary"] {{
    background-color: {COLORS['accent_btn']};
    color: {COLORS['on_accent']};
    border: 1px solid {COLORS['accent']};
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
    background-color: #222534;
    color: #6B7087;
    border-color: #2C3044;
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
    background-color: #151722;
    color: {COLORS['text_muted']};
    border-color: #232636;
}}
QPushButton[variant="pill"] {{
    background-color: {COLORS['elevated']};
    color: {COLORS['text_secondary']};
    border: 1px solid {COLORS['border']};
    border-radius: 7px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 500;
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
    font-size: 13px;
    font-weight: 600;
}}
QPushButton[variant="disclosure"]:hover {{
    color: {COLORS['text']};
}}

QPushButton:focus, QPushButton[nav="true"]:focus, QPushButton#SidebarUtilBtn:focus, QPushButton#ReadyPill:focus,
QPushButton[variant="primary"]:focus, QPushButton[variant="disclosure"]:focus, QPushButton[variant="pill"]:focus {{
    border: 2px solid {COLORS['accent']};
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
    background-color: {COLORS['accent']};
    border-radius: 5px;
}}

/* Tables, Trees & Logs */
QTableWidget, QTreeWidget {{
    background-color: {COLORS['elevated']};
    alternate-background-color: #191C28;
    color: {COLORS['text']};
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    gridline-color: {COLORS['border']};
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
    background-color: #10121A;
    color: #D9DCEA;
    border: 1px solid {COLORS['border']};
    border-radius: 8px;
    padding: 8px;
    selection-background-color: {COLORS['accent']};
    selection-color: {COLORS['on_accent']};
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
    background: #363B52;
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: #4F5678;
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
    background: #363B52;
    border-radius: 4px;
    min-width: 28px;
}}
QScrollBar::handle:horizontal:hover {{
    background: #4F5678;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none;
    width: 0px;
}}
"""


def apply_theme(app):
    """Apply the NXUnbound dark violet palette, font stack, and QSS stylesheet to QApplication."""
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
    pal.setColor(QPalette.AlternateBase, QColor('#191C28'))
    pal.setColor(QPalette.ToolTipBase, QColor(COLORS['elevated']))
    pal.setColor(QPalette.ToolTipText, QColor(COLORS['text']))
    pal.setColor(QPalette.Text, QColor(COLORS['text']))
    pal.setColor(QPalette.PlaceholderText, QColor(COLORS['text_muted']))
    pal.setColor(QPalette.Button, QColor(COLORS['control']))
    pal.setColor(QPalette.ButtonText, QColor(COLORS['text']))
    pal.setColor(QPalette.Highlight, QColor(COLORS['accent_btn']))
    pal.setColor(QPalette.HighlightedText, QColor(COLORS['on_accent']))
    pal.setColor(QPalette.Link, QColor(COLORS['accent_soft']))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET)
