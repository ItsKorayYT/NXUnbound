# SPDX-License-Identifier: GPL-3.0-only
# NXUnbound desktop application: Qt interface for the headless `porter` pipeline.
#   Port Game     pick a Switch game folder or dump (porter inspect), configure options, build & install (porter port --progress json)
#   Setup & Tools inspect required toolchains (porter doctor), one-click tool downloads (porter tools --download), and saved settings (porter.config)
#   Game Library  searchable catalog of supported Android profiles (porter profiles --json)
#   Save Manager  transfer game saves between an Android device and this PC (porter saves)
import html, os, sys, time
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QRadioButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from porter import __version__, config, fontcheck
from gui.runner import Porter, call_json
from gui.theme import COLORS, STATUS_COLOUR, apply_theme

LANGUAGES = [
    ('', 'English (default)'), ('ja', 'Japanese'), ('fr', 'French'), ('de', 'German'),
    ('it', 'Italian'), ('es', 'Spanish'), ('nl', 'Dutch'), ('pt', 'Portuguese'),
    ('ru', 'Russian'), ('ko', 'Korean'), ('zh-Hans', 'Chinese (Simplified)'),
    ('zh-Hant', 'Chinese (Traditional)'),
]


def hms(s):
    s = int(s or 0)
    return f'{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}' if s >= 3600 else f'{s // 60}:{s % 60:02d}'


def size(b):
    for u, d in (('GB', 2**30), ('MB', 2**20), ('KB', 2**10)):
        if b >= d:
            return f'{b / d:.1f} {u}'
    return f'{b} B'


def mono_font(pt=9):
    return QFont('Cascadia Code' if os.name == 'nt' else 'Menlo', pt)


def make_card(parent=None, pad=16, spacing=10):
    card = QFrame(parent)
    card.setProperty('card', True)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(pad, pad, pad, pad)
    lay.setSpacing(spacing)
    return card, lay


def make_page_header(title, subtitle):
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 4)
    lay.setSpacing(3)
    t = QLabel(title)
    t.setObjectName('PageTitle')
    s = QLabel(subtitle)
    s.setObjectName('PageSubtitle')
    s.setWordWrap(True)
    lay.addWidget(t)
    lay.addWidget(s)
    return w


def section_label(text):
    lbl = QLabel(text)
    lbl.setObjectName('SectionTitle')
    return lbl


# Line icons share a 24-unit grid so the sidebar stays legible at small sizes.
def line_icon(name, color, size=20):
    contours = {
        'port': [[(4, 17), (4, 5), (6, 3), (16, 3), (20, 7), (20, 21), (8, 21), (4, 17)],
                 [(8, 6), (14, 6), (16, 8), (16, 12), (8, 12), (8, 6)],
                 [(10, 17), (10, 20)], [(13, 17), (13, 20)], [(16, 17), (16, 20)]],
        'setup': [[(3, 7), (8, 7)], [(13, 7), (21, 7)], [(8, 4), (13, 4), (13, 10), (8, 10), (8, 4)],
                  [(3, 17), (13, 17)], [(18, 17), (21, 17)], [(13, 14), (18, 14), (18, 20), (13, 20), (13, 14)]],
        'library': [[(4, 4), (8, 4), (8, 20), (4, 20), (4, 4)], [(12, 4), (12, 20)], [(16, 5), (20, 19)]],
        'saves': [[(3, 8), (21, 8), (21, 4), (3, 4), (3, 8)], [(5, 8), (5, 20), (19, 20), (19, 8)], [(10, 12), (14, 12)]],
        'diagnostics': [[(2, 13), (7, 13), (10, 5), (14, 19), (17, 11), (22, 11)]],
    }
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(size * 2 / 24, size * 2 / 24)
    painter.setPen(QPen(QColor(color), 1.65, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    for points in contours[name]:
        path = QPainterPath()
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        painter.drawPath(path)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return pixmap


class PackageChoice(QRadioButton):
    def hitButton(self, pos):
        return self.rect().contains(pos)


class GameSourceCard(QFrame):
    def __init__(self, choose):
        super().__init__()
        self.choose = choose
        self.setObjectName('SourceCard')
        self.setAcceptDrops(True)

    def set_dragging(self, active):
        self.setProperty('dragging', active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            path = Path(urls[0].toLocalFile())
            if path.is_dir() or path.suffix.lower() in {'.nsp', '.xci', '.nsz', '.xcz'}:
                self.set_dragging(True)
                event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.set_dragging(False)
        event.accept()

    def dropEvent(self, event):
        self.set_dragging(False)
        self.choose(event.mimeData().urls()[0].toLocalFile())
        event.acceptProposedAction()


def disclosure(layout, label, content):
    button = QPushButton('+  ' + label)
    button.setProperty('variant', 'disclosure')
    button.setCheckable(True)
    content.hide()
    button.toggled.connect(content.setVisible)
    button.toggled.connect(lambda on: button.setText(('−  ' if on else '+  ') + label))
    layout.addWidget(button)
    layout.addWidget(content)


def path_row(edit, pick, pick2=None, label2=None):
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(8)
    b = QPushButton('Browse…')
    b.clicked.connect(pick)
    h.addWidget(edit, 1)
    h.addWidget(b)
    if pick2:
        b2 = QPushButton(label2)
        b2.clicked.connect(pick2)
        h.addWidget(b2)
    return w


def with_info(field, tip, expand=False):
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    badge = QLabel('i')
    badge.setAlignment(Qt.AlignCenter)
    badge.setFixedSize(18, 18)
    badge.setStyleSheet(
        f'background:{COLORS["control"]}; color:{COLORS["accent_soft"]}; '
        f'border:1px solid {COLORS["border_strong"]}; border-radius:9px; font-size:11px; font-weight:700;'
    )
    badge.setCursor(Qt.WhatsThisCursor)
    badge.setToolTip(tip)
    field.setToolTip(tip)
    h.addWidget(field, 1 if expand else 0)
    h.addWidget(badge)
    if not expand:
        h.addStretch(1)
    return w


def sd_warning():
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(6, 2, 8, 2)
    h.setSpacing(6)
    w.setStyleSheet(f'background:{COLORS["warn_bg"]}; border:1px solid rgba(251,191,36,0.35); border-radius:6px;')
    t = QLabel(f'<span style="color:{COLORS["warn"]}; font-size:12px;"><b>Slow</b> to install &amp; uninstall</span>')
    t.setTextFormat(Qt.RichText)
    w.setToolTip('Installing writes many GB to the SD card and uninstalling deletes them again; internal storage is much faster.')
    h.addWidget(t)
    w.setVisible(False)
    return w


# ---------------- Port Game ----------------
class PortTab(QWidget):
    def __init__(self, win, *, defer_startup=False):
        super().__init__()
        self.win, self.info, self.result, self.items, self.t0 = win, None, None, {}, 0
        self.cancelled = False
        self._preset = 'recommended'
        self._package_format = 'nxpack'
        self._rec = None
        self._recommended_rec = None
        self._recommendation_request = 0
        self._applying_rec = False
        self.porter = Porter(self)
        self.porter.event.connect(self.on_event)
        self.porter.finished.connect(self.on_finished)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        body = QWidget()
        scroll.setWidget(body)
        root.addWidget(scroll)
        outer = QVBoxLayout(body)
        outer.setContentsMargins(24, 18, 24, 18)
        outer.setSpacing(12)
        outer.addWidget(make_page_header(
            'Build a game',
            'Turn your Switch game files into an Android package.',
        ))

        # ---- 1. Source Game Card ----
        src_card = GameSourceCard(self.choose_source)
        src_lay = QVBoxLayout(src_card)
        src_lay.setContentsMargins(18, 16, 18, 16)
        src_lay.setSpacing(12)
        src_header = QHBoxLayout()
        symbol = QLabel()
        symbol.setObjectName('SourceIcon')
        symbol.setFixedSize(44, 44)
        symbol.setAlignment(Qt.AlignCenter)
        symbol.setPixmap(line_icon('port', COLORS['accent_soft'], 28))
        src_header.setSpacing(12)
        src_header.addWidget(symbol)
        title = QLabel('Choose your game')
        title.setObjectName('SourceTitle')
        source_labels = QVBoxLayout()
        source_labels.setSpacing(2)
        source_labels.addWidget(title)
        hint = QLabel('Drop a game folder or an NSP, XCI, NSZ or XCZ file here.')
        hint.setObjectName('MutedHint')
        source_labels.addWidget(hint)
        src_header.addLayout(source_labels, 1)
        src_lay.addLayout(src_header)
        source_row = QHBoxLayout()
        self.folder = QLineEdit()
        self.folder.setPlaceholderText('Game file or folder path')
        self.folder.setAccessibleName('Game file or folder path')
        self.folder.setAcceptDrops(False)
        self.folder.editingFinished.connect(self.inspect)
        self.folder.textEdited.connect(self.source_edited)
        source_row.addWidget(self.folder, 1)
        for label, action in [('Choose file…', self.pick_dump), ('Choose folder…', self.pick_folder)]:
            button = QPushButton(label)
            button.clicked.connect(action)
            source_row.addWidget(button)
        src_lay.addLayout(source_row)
        self.card = QLabel()
        self.card.setWordWrap(True)
        self.card.setTextFormat(Qt.RichText)
        self.card.hide()
        src_lay.addWidget(self.card)
        outer.addWidget(src_card)

        # ---- 2. Package & Output Card (essential build options directly visible) ----
        opt_card, opt_lay = make_card(pad=18, spacing=12)
        opt_lay.addWidget(section_label('Package & output'))

        pkg_hdr = QHBoxLayout()
        pkg_hdr.setSpacing(8)
        self._fmt_pills = {}
        for key, label in (
            ('nxpack', 'NXPack'),
            ('standalone', 'Standalone APK'),
            ('standard', 'APK + data folder'),
        ):
            button = PackageChoice(label)
            button.setProperty('packageFormat', True)
            button.setChecked(key == self._package_format)
            button.clicked.connect(lambda _=False, k=key: self.select_package_format(k))
            self._fmt_pills[key] = button
            pkg_hdr.addWidget(button, 1)
        opt_lay.addLayout(pkg_hdr)

        fmt_info_row = QHBoxLayout()
        fmt_info_row.setSpacing(10)
        self.fmt_info = QLabel()
        self.fmt_info.setWordWrap(True)
        self.fmt_info.setTextFormat(Qt.RichText)
        self.get_installer_btn = QPushButton('Get phone installer…')
        self.get_installer_btn.setToolTip('Send NXUnbound Installer to your Android phone over Wi-Fi QR, USB (ADB), or save the APK.')
        self.get_installer_btn.clicked.connect(self.open_installer_dialog)
        fmt_info_row.addWidget(self.fmt_info, 1)
        fmt_info_row.addWidget(self.get_installer_btn, 0, Qt.AlignTop)
        opt_lay.addLayout(fmt_info_row)

        core_grid = QGridLayout()
        core_grid.setHorizontalSpacing(14)
        core_grid.setVerticalSpacing(8)
        core_grid.setColumnStretch(1, 1)
        core_grid.setColumnStretch(3, 1)

        self.app_name = QLineEdit()
        self.app_name.setPlaceholderText('Automatic (game title)')
        self.language = QComboBox()
        for code, name in LANGUAGES:
            self.language.addItem(name, code)
        self.language.addItem('Follow Android system language', 'system')
        self.out = QLineEdit()
        self.out.setPlaceholderText('Same as game folder')

        self.install = QCheckBox('Install when done')
        self.install.setToolTip('Install directly over ADB after building (not used for NXPack).')
        self.device = QComboBox()
        self.device.setMinimumWidth(140)
        refresh = QPushButton('Refresh')
        refresh.clicked.connect(self.refresh_devices)
        dev = QWidget()
        dh = QHBoxLayout(dev)
        dh.setContentsMargins(0, 0, 0, 0)
        dh.setSpacing(8)
        dh.addWidget(self.install)
        dh.addWidget(self.device, 1)
        dh.addWidget(refresh)

        core_grid.addWidget(QLabel('App name'), 0, 0)
        core_grid.addWidget(self.app_name, 0, 1)
        core_grid.addWidget(QLabel('Language'), 0, 2)
        core_grid.addWidget(self.language, 0, 3)
        core_grid.addWidget(QLabel('Output folder'), 1, 0)
        core_grid.addWidget(path_row(self.out, self.pick_out), 1, 1, 1, 3)
        core_grid.addWidget(QLabel('Device'), 2, 0)
        core_grid.addWidget(dev, 2, 1, 1, 3)
        opt_lay.addLayout(core_grid)

        self.install.setEnabled(self._package_format != 'nxpack')
        self._refresh_package_format_info()
        outer.addWidget(opt_card)

        # ---- 3. Performance Preset Card (Recommended / Custom; advanced shown only for Custom) ----
        perf_card, perf_lay = make_card(pad=18, spacing=12)
        rec_hdr = QHBoxLayout()
        rec_hdr.setSpacing(10)
        rec_hdr.addWidget(section_label('Performance preset'))
        self.hw_badge = QLabel(f'<span style="color:{COLORS["text_secondary"]}">Device: checking ADB…</span>')
        self.hw_badge.setTextFormat(Qt.RichText)
        self.hw_badge.setWordWrap(True)
        self.hw_badge.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.detect_btn = QPushButton('Detect device')
        self.detect_btn.clicked.connect(self.detect_device)
        rec_hdr.addWidget(self.hw_badge, 1)
        rec_hdr.addWidget(self.detect_btn)
        perf_lay.addLayout(rec_hdr)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        self._preset_pills = {}
        for key, label in (
            ('recommended', 'Recommended'),
            ('custom', 'Custom'),
        ):
            b = QPushButton(label)
            b.setProperty('variant', 'pill')
            b.setCheckable(True)
            b.setChecked(key == 'recommended')
            b.clicked.connect(lambda _=False, k=key: self.select_preset(k))
            self._preset_pills[key] = b
            preset_row.addWidget(b)
        preset_row.addStretch(1)
        self.apply_rec_btn = QPushButton('Load recommended')
        self.apply_rec_btn.setToolTip('Copy the recommended values into the custom options below.')
        self.apply_rec_btn.clicked.connect(self.apply_recommended)
        self.apply_rec_btn.setEnabled(False)
        self.apply_rec_btn.setVisible(False)
        preset_row.addWidget(self.apply_rec_btn)
        perf_lay.addLayout(preset_row)

        rec_well = QFrame()
        rec_well.setProperty('well', True)
        rw_lay = QVBoxLayout(rec_well)
        rw_lay.setContentsMargins(12, 9, 12, 9)
        self.rec_summary = QLabel(
            f'<span style="color:{COLORS["text_secondary"]}">Connect an Android device via ADB or select a game dump to compute hardware-aware Vulkan and runtime recommendations.</span>'
        )
        self.rec_summary.setWordWrap(True)
        self.rec_summary.setTextFormat(Qt.RichText)
        rw_lay.addWidget(self.rec_summary)
        perf_lay.addWidget(rec_well)

        # Custom / Advanced options (only shown when Custom preset is selected)
        self.render_mode = QComboBox()
        self.render_mode.addItem('Auto (profile default)', 'auto')
        self.render_mode.addItem('Docked (1080p)', 'docked')
        self.render_mode.addItem('Handheld (720p)', 'handheld')
        self.fps_pin = QComboBox()
        self.fps_pin.addItem('Profile default', 0)
        self.fps_pin.addItem('60 FPS', 60)
        self.fps_pin.addItem('40 FPS', 40)
        self.fps_pin.addItem('30 FPS', 30)
        self.super_res = QComboBox()
        self.super_res.addItem('Auto', 'auto')
        self.super_res.addItem('On (SGSR)', 'on')
        self.super_res.addItem('Off', 'off')
        for combo in (self.render_mode, self.fps_pin, self.super_res):
            combo.currentIndexChanged.connect(self._on_manual_override)

        quick_row = QGridLayout()
        quick_row.setHorizontalSpacing(18)
        quick_row.setVerticalSpacing(6)
        self.fps60 = QCheckBox('60 FPS target')
        self.fps60.setToolTip('Use the profile\'s 60 FPS cap, or fetch the community FPSLocker-Warehouse config for this build from GitHub.')
        self.mt_replay = QCheckBox('Multithread replay')
        self.mt_replay.setToolTip('Record the game\'s Vulkan commands on a dedicated thread (can regress ARM Mali vs Phase 4 sync replay + EARLY_KICK).')
        self.touch = QCheckBox('Touch-first game')
        self.touch.setToolTip('Start with the on-screen gamepad hidden so touches pass directly to the game; the pause menu can re-enable it.')
        self.experimental = QCheckBox('Allow experimental / unported titles')
        self.experimental.setToolTip('Enable porting titles without a verified Android profile yet (may not boot).')
        self.perf_recorder = QCheckBox('Performance recorder')
        self.perf_recorder.setToolTip(
            'Enable the low-overhead rolling flight recorder (DM_VK_RECORDER=1) in env.txt.\n'
            'Shows a compact REC badge in-game and captures frame-drop context on a background thread (zero overhead when off).'
        )
        self.experimental.toggled.connect(lambda _: self.update_port_button())
        self.fps60.toggled.connect(self._on_manual_override)
        self.mt_replay.toggled.connect(self._on_override_check)
        self.touch.toggled.connect(self._on_manual_override)
        for index, cb in enumerate((self.fps60, self.mt_replay, self.touch, self.perf_recorder, self.experimental)):
            quick_row.addWidget(cb, index // 2, index % 2)

        self.adv_box = QFrame()
        self.adv_box.setProperty('well', True)
        self.adv_box.setVisible(False)
        adv_form = QFormLayout(self.adv_box)
        adv_form.setContentsMargins(14, 12, 14, 12)
        adv_form.setHorizontalSpacing(14)
        adv_form.setVerticalSpacing(8)

        self.romfs_at = QLineEdit()
        self.romfs_at.setPlaceholderText('Keep device default (or "app" to move RomFS back to internal app folder)')
        romfs_tip = (
            'A folder on the device that already holds this game version\'s RomFS (e.g. /sdcard/<dump>/romfs),\n'
            'avoiding a 7–18 GB duplicate copy. Empty keeps the current location; "app" moves it back to internal storage.'
        )
        self.romfs_push = QCheckBox('Push RomFS into the target device folder (adds files, never deletes)')
        self.romfs_sd = QCheckBox('Store bulky RomFS data on portable SD card')
        self.romfs_sd_warn = sd_warning()
        self.romfs_sd.toggled.connect(
            lambda on: (self.romfs_at.setEnabled(not on), self.romfs_push.setEnabled(not on), self.romfs_sd_warn.setVisible(on))
        )
        romfs = with_info(self.romfs_at, romfs_tip, expand=True)

        self.package = QLineEdit()
        self.package.setPlaceholderText('Profile default (e.g. org.nx2a.<game>)')
        self.package.setToolTip('Install alongside another build under a custom Android package name with separate saves.')
        self.vercode = QSpinBox()
        self.vercode.setRange(0, 65535)
        self.vercode.setSpecialValueText('none')
        self.vercode.setMaximumWidth(120)
        self.vercode.setToolTip('Added to the APK versionCode to allow upgrading over a previous rebuild while keeping saves.')
        self.headroom = QSpinBox()
        self.headroom.setRange(-1, 48)
        self.headroom.setSpecialValueText('Auto')
        self.headroom.setValue(-1)
        self.headroom.setSuffix(' GB')
        self.headroom.setMaximumWidth(120)
        headroom = with_info(
            self.headroom,
            'Extra virtual address space (alias region) for titles hitting AllocateAddressRegion refused (0x1803).\n'
            'Uses zero physical RAM and does not affect speed.',
        )
        self.driver = QLineEdit()
        self.driver.setPlaceholderText('Game profile default (enter “system” for the stock driver)')
        self.driver.setToolTip('Optional custom Vulkan driver library (.so) to bundle in the APK (e.g. Mesa Turnip on Adreno).')
        self.driver.editingFinished.connect(lambda: self._on_override_check() if self.driver.isModified() else None)
        self.shared_font = QLineEdit()
        self.shared_font.setPlaceholderText('Device Roboto (optional CJK .ttf)')
        self.shared_font.setToolTip('Optional TrueType font (.ttf) packed as the system font for games needing CJK glyphs. Games that crash without a font with the square glyph U+25A1 '
                                    '(Kirby\'s Return to Dream Land Deluxe) get one picked automatically; set the field to use your own.')
        self.shared_font.textChanged.connect(lambda _t: self.update_port_button())
        self.no_menu_button = QCheckBox('Hide on-screen menu button')
        self.no_menu_button.setToolTip('Open the pause menu with the Back gesture or controller Home/Menu button.')
        self.debug = QCheckBox('Development build')
        self.debug.setToolTip('Build a debuggable APK with symbols and DM_CTL control hooks.')
        self.debug.toggled.connect(lambda _: self.refresh_recommendation())

        sd_row = QWidget()
        sr = QHBoxLayout(sd_row)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.setSpacing(10)
        sr.addWidget(self.romfs_sd)
        sr.addWidget(self.romfs_sd_warn)
        sr.addStretch(1)

        adv_form.addRow('Render mode', self.render_mode)
        adv_form.addRow('Frame pacing', self.fps_pin)
        adv_form.addRow('Super resolution', self.super_res)
        adv_form.addRow(quick_row)
        adv_form.addRow('Android package', self.package)
        adv_form.addRow('Version code offset', self.vercode)
        adv_form.addRow('Extra address space', headroom)
        adv_form.addRow('RomFS path', romfs)
        adv_form.addRow('', self.romfs_push)
        adv_form.addRow('', sd_row)
        adv_form.addRow('Vulkan driver', path_row(self.driver, self.pick_driver))
        adv_form.addRow('System font', path_row(self.shared_font, self.pick_shared_font))
        adv_form.addRow('', self.no_menu_button)
        adv_form.addRow('', self.debug)
        perf_lay.addWidget(self.adv_box)
        outer.addWidget(perf_card)

        # ---- 3. Build Progress & Diagnostics Card ----
        run_card, run_lay = make_card(pad=16, spacing=10)
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.port_btn = QPushButton('Build package')
        self.port_btn.setProperty('variant', 'primary')
        self.port_btn.setEnabled(False)
        self.port_btn.setMinimumHeight(20)
        self.port_btn.setMinimumWidth(140)
        self.port_btn.clicked.connect(self.start)

        self.cancel_btn = QPushButton('Cancel')
        self.cancel_btn.setProperty('variant', 'danger')
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setMinimumHeight(20)
        self.cancel_btn.clicked.connect(self.cancel)

        self.open_btn = QPushButton('Open Output')
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self.open_out)
        self.inst_btn = QPushButton('Install on Device')
        self.inst_btn.setEnabled(False)
        self.inst_btn.clicked.connect(self.install_now)
        self.copy_log_btn = QPushButton('Copy Log')
        self.copy_log_btn.clicked.connect(self.copy_log)

        self.step = QLabel('Choose a game to begin.')
        self.step.setWordWrap(True)
        self.step.setObjectName('MutedHint')
        footer = QFrame()
        footer.setObjectName('BuildBar')
        bar.setContentsMargins(24, 10, 24, 10)
        footer.setLayout(bar)
        bar.addWidget(self.step, 1)
        bar.addWidget(self.open_btn)
        bar.addWidget(self.inst_btn)
        bar.addWidget(self.cancel_btn)
        bar.addWidget(self.port_btn)
        for button in (self.open_btn, self.inst_btn, self.cancel_btn):
            button.hide()
        root.addWidget(footer)
        run_lay.addWidget(section_label('Build activity'))
        self.prog = QProgressBar()
        self.prog.setTextVisible(True)
        self.prog.setRange(0, 1000)
        self.prog.setValue(0)
        self.prog.setFormat('%p%')
        run_lay.addWidget(self.prog)

        split = QSplitter(Qt.Horizontal)
        self.stages = QTreeWidget()
        self.stages.setHeaderLabels(['', 'Pipeline Stage', 'Summary', 'Time'])
        self.stages.setRootIsDecorated(False)
        self.stages.setAlternatingRowColors(True)
        hh = self.stages.header()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(mono_font(9))
        self.log.setMaximumBlockCount(20000)
        self.log.setPlaceholderText('Build output and diagnostics will appear here…')
        split.addWidget(self.stages)
        split.addWidget(self.log)
        split.setSizes([430, 470])
        split.setMinimumHeight(125)
        run_lay.addWidget(split, 1)
        run_lay.addWidget(self.copy_log_btn, 0, Qt.AlignLeft)
        self.activity_card = run_card
        run_card.hide()
        outer.addWidget(run_card)
        outer.addStretch(1)

        self.tick = QTimer(self)
        self.tick.timeout.connect(self.on_tick)
        self.tick.start(1000)
        self.device.currentIndexChanged.connect(lambda _: self.detect_device())
        if not defer_startup:
            self.refresh_devices()

    def select_package_format(self, fmt):
        self._package_format = fmt
        for k, b in self._fmt_pills.items():
            b.setChecked(k == fmt)
        if fmt == 'nxpack':
            self.install.setChecked(False)
            self.install.setEnabled(False)
        else:
            self.install.setEnabled(True)
        self.get_installer_btn.setVisible(fmt == 'nxpack')
        self._refresh_package_format_info()
        self.update_port_button()

    def open_installer_dialog(self):
        from gui.dialogs import InstallerDialog
        dialog = InstallerDialog(self, device=self.device.currentData() or '')
        dialog.exec()
        dialog.deleteLater()

    def _refresh_package_format_info(self):
        descs = {
            'nxpack': 'Recommended for most games. Copy the .nxpack file to your phone and open it with NXUnbound Installer.',
            'standalone': 'A single APK you can install directly on Android. Fits up to about 1.77 GB.',
            'standard': 'Creates an APK and a separate data folder. Install them over USB with Android debugging enabled.',
        }
        lines = [f'<span style="color:{COLORS["text_secondary"]}">{descs[self._package_format]}</span>']
        ests = (self.info or {}).get('packaging_estimates') or {}
        est = ests.get(self._package_format)
        if est:
            lines.append(
                f'<span style="color:{COLORS["accent_soft"]}; font-size:12px;">'
                f'Estimated output: <b>{size(est["estimated_output_bytes"])}</b> · '
                f'Device free space needed during install: <b>{size(est["device_temp_bytes"])}</b> · '
                f'Final on-device footprint: <b>{size(est["device_final_bytes"])}</b></span>'
            )
            if est.get('warning'):
                lines.append(f'<span style="color:{COLORS["warn"]}; font-size:12px;"><b>Warning:</b> {html.escape(est["warning"])}</span>')
        self.fmt_info.setText('<br>'.join(lines))

    def copy_log(self):
        QApplication.clipboard().setText(self.log.toPlainText())
        self.step.setText('Build log copied to clipboard.')

    # ---- hardware detection & recommended settings ----
    def select_preset(self, key):
        if key not in self._preset_pills:
            key = 'recommended'
        self._preset = key
        for k, b in self._preset_pills.items():
            b.setChecked(k == key)
        is_custom = key == 'custom'
        self.adv_box.setVisible(is_custom)
        self.apply_rec_btn.setVisible(is_custom)
        self.apply_rec_btn.setEnabled(is_custom and bool(self._recommended_rec))
        self.refresh_recommendation()

    def _on_manual_override(self, *_):
        if self._applying_rec:
            return
        if self._preset != 'custom':
            self.select_preset('custom')

    def _on_override_check(self, *_):
        if not self._applying_rec:
            if self._preset != 'custom':
                self.select_preset('custom')
            else:
                self.refresh_recommendation()

    def detect_device(self):
        self.hw_badge.setText(f'<span style="color:{COLORS["accent_soft"]}">Detecting device…</span>')
        self.refresh_recommendation()

    def _show_hardware(self, caps):
        if isinstance(caps, dict) and caps.get('connected'):
            ram_gb = f'{caps["ram_total_gb"]:.0f} GB RAM' if caps.get('ram_total_gb') else ''
            parts = [p for p in (caps.get('model'), caps.get('gpu_family'), ram_gb) if p]
            self.hw_badge.setText(
                f'<span style="color:{COLORS["ok"]}; font-weight:600;">●</span> '
                f'<span style="color:{COLORS["text"]}">{html.escape(" · ".join(parts))}</span>'
            )
            details = [caps.get('soc_display'), f'Android {caps["android_version"]}' if caps.get('android_version') else '',
                       f'CPU {caps["cpu_cores"]} cores ({caps["cpu_topology"] or "topology unavailable"})' if caps.get('cpu_cores') else '',
                       f'{caps["ram_avail_gb"]:.1f} GB available' if caps.get('ram_avail_gb') else '',
                       f'Vulkan {caps["vulkan_api"]}' if caps.get('vulkan_api') else '',
                       f'Vulkan driver {caps["driver_version"]}' if caps.get('driver_version') else '']
            if caps.get('bc_native') is not None:
                details.append('Native BC textures supported' if caps['bc_native'] else 'Native BC textures unavailable')
            self.hw_badge.setToolTip('\n'.join(p for p in details if p))
        else:
            self.hw_badge.setText(f'<span style="color:{COLORS["text_muted"]}">No ADB device detected (using safe defaults)</span>')
            self.hw_badge.setToolTip('')

    def refresh_recommendation(self):
        self._recommendation_request += 1
        request = self._recommendation_request
        self._rec = None
        self.apply_rec_btn.setEnabled(self._preset == 'custom' and bool(self._recommended_rec))
        args = ['recommend', '--preset', self._preset, '--json']
        if self.info and self.info.get('title_id'):
            args += ['--title', self.info['title_id']]
            if self.info.get('pack') and not self.info.get('derived'):
                args += ['--version', self.info['pack']]
        serial = self.device.currentData() or ''
        if serial:
            args += ['--device', serial]
        if self._preset == 'custom':
            if self.mt_replay.isChecked():
                args.append('--mt-replay')
            if self.driver.text().strip():
                args += ['--vulkan-driver', self.driver.text().strip()]
            if self.debug.isChecked():
                args.append('--debug')
        call_json(self, args, lambda rec, code: self._on_recommendation(rec, code)
                  if request == self._recommendation_request else None)

    def _on_recommendation(self, rec, code):
        if code or not isinstance(rec, dict) or rec.get('error'):
            self._show_hardware({})
            self.rec_summary.setText('Recommendations are unavailable. Try Detect device again.')
            return
        self._rec = rec
        if rec.get('preset', self._preset) == 'recommended':
            self._recommended_rec = rec
        self._show_hardware(rec.get('device'))
        self.apply_rec_btn.setEnabled(self._preset == 'custom' and bool(self._recommended_rec))
        s = rec.get('settings') or {}
        preset_labels = {'recommended': 'Recommended', 'custom': 'Custom'}
        preset_lbl = preset_labels.get(rec.get('preset', self._preset), 'Recommended')
        mode_lbl = {'auto': 'Profile render mode', 'docked': 'Docked', 'handheld': 'Handheld'}[s['mode']]
        pin_lbl = f'{s["fps_pin"]} FPS target' if s.get('fps_pin') else 'Profile frame pacing'
        sr_lbl = {'auto': 'Profile upscaling', 'on': 'SGSR on', 'off': 'SGSR off'}[s['super_res']]
        summary = ' · Manual overrides below' if self._preset == 'custom' else f' · {mode_lbl} · {pin_lbl} · {sr_lbl}'
        lines = [
            f'<b style="color:{COLORS["text"]}">{html.escape(preset_lbl)}</b>'
            f'<span style="color:{COLORS["text_secondary"]}">{html.escape(summary)}</span>'
        ]
        for ex in (rec.get('explanations') or [])[:3]:
            if isinstance(ex, dict):
                lines.append(
                    f'<span style="color:{COLORS["text_secondary"]}; font-size:12px;">• '
                    f'<b style="color:{COLORS["text"]}">{html.escape(str(ex.get("setting", "")))} ({html.escape(str(ex.get("value", "")))}):</b> '
                    f'{html.escape(str(ex.get("reason", "")))}</span>'
                )
            else:
                lines.append(f'<span style="color:{COLORS["text_secondary"]}; font-size:12px;">• {html.escape(str(ex))}</span>')
        for w in (rec.get('warnings') or []):
            lines.append(f'<span style="color:{COLORS["warn"]}; font-size:12px;">{html.escape(str(w))}</span>')
        self.rec_summary.setText('<br>'.join(lines))

    def apply_recommended(self):
        rec = self._recommended_rec or self._rec
        if not rec:
            return
        s = rec.get('settings') or {}
        self._applying_rec = True
        try:
            idx = self.render_mode.findData(s.get('mode', 'auto'))
            if idx >= 0:
                self.render_mode.setCurrentIndex(idx)
            idx = self.fps_pin.findData(int(s.get('fps_pin', 0)))
            if idx >= 0:
                self.fps_pin.setCurrentIndex(idx)
            idx = self.super_res.findData(s.get('super_res', 'auto'))
            if idx >= 0:
                self.super_res.setCurrentIndex(idx)
            self.fps60.setChecked(bool(s.get('fps60', False)))
            self.mt_replay.setChecked(bool(s.get('mt_replay', False)))
            self.touch.setChecked(bool(s.get('touch', False)))
            self.driver.setText('system' if s.get('vulkan_driver') == 'system' else '')
        finally:
            self._applying_rec = False
        self.step.setText(f'Loaded recommended values for {rec.get("device_summary", "device")}.')
        self.refresh_recommendation()

    # ---- game folder & pickers ----
    def choose_source(self, path):
        self.folder.setText(path)
        self.inspect()

    def source_edited(self):
        self.info = None
        self._card_rows = None
        self.port_btn.setEnabled(False)
        self.card.hide()
        self._refresh_package_format_info()
        self.step.setText('Press Enter to check this game path.' if self.folder.text().strip() else 'Choose a game to begin.')

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, 'Game folder', self.folder.text() or str(Path.home()))
        if d:
            self.choose_source(d)

    def pick_dump(self):
        p = QFileDialog.getOpenFileName(
            self,
            'Game dump (merged NSP / XCI carries base game, update and DLC)',
            self.folder.text() or str(Path.home()),
            'Game dumps (*.nsp *.xci *.nsz *.xcz)',
        )[0]
        if p:
            self.choose_source(p)

    def pick_driver(self):
        p = QFileDialog.getOpenFileName(self, 'Vulkan driver', self.driver.text() or str(Path.home()), 'Vulkan driver (*.so)')[0]
        if p:
            self.driver.setText(p)
            self._on_override_check()

    def pick_shared_font(self):
        p = QFileDialog.getOpenFileName(self, 'System font', self.shared_font.text() or str(Path.home()), 'TrueType font (*.ttf)')[0]
        if p:
            self.shared_font.setText(p)

    def pick_out(self):
        d = QFileDialog.getExistingDirectory(self, 'Output folder', self.out.text() or self.folder.text() or str(Path.home()))
        if d:
            self.out.setText(d)

    def inspect(self):
        d = self.folder.text().strip()
        self.info = None
        self._card_rows = None
        self.port_btn.setEnabled(False)
        self._rec = None
        self._recommended_rec = None
        self._recommendation_request += 1
        self.apply_rec_btn.setEnabled(False)
        self.rec_summary.setText('Select a game to see title-specific settings.')
        self.card.setVisible(bool(d))
        self.step.setText('Checking game…' if d else 'Choose a game to begin.')
        self._refresh_package_format_info()
        if not d:
            return
        if not Path(d).is_dir() and not Path(d).is_file():
            self.step.setText('Check the game path and try again.')
            self.card.setText(f'<span style="color:{COLORS["error"]}">No game file or folder found at {html.escape(d)}</span>')
            return
        self.card.setText(f'<span style="color:{COLORS["accent_soft"]}">Inspecting game folder…</span>')
        def failed(message, code):
            self.on_inspect({'error': 'Could not inspect the game folder:\n' + message}, code)
        call_json(self, ['inspect', d, '--json'],
                  lambda info, code: self.on_inspect(info, code) if self.folder.text().strip() == d else None,
                  failed=lambda message, code: failed(message, code) if self.folder.text().strip() == d else None)

    def on_inspect(self, info, code):
        err = info
        self.info = info = None if info and info.get('error') else info
        if not info:
            self.step.setText('Choose another game or check the source path.')
            message = (err or {}).get('error') or 'No game found in this folder (an NSP, XCI, NSZ or XCZ with a title ID).'
            self.card.setText(f'<span style="color:{COLORS["error"]}">' + html.escape(message).replace('\n', '<br>') + '</span>')
            return
        a = info.get('android') or {}
        st = a.get('status', 'ios only' if info.get('profile') else 'not supported')
        col = STATUS_COLOUR.get(st, COLORS['error'])
        title = html.escape(info['name']) if info.get('name') else html.escape(info['title_id'])
        tid = html.escape(info['title_id'])
        rows = [
            f'<span style="font-size:15px; font-weight:700; color:{COLORS["text"]}">{title}</span>'
            f' &nbsp; <span style="font-family:Consolas,Menlo,monospace; font-size:12px; color:{COLORS["text_secondary"]}">{tid}</span>'
            f' &nbsp; <span style="background:{col}; color:{COLORS["on_badge"]}; font-weight:700; font-size:11px; padding:2px 8px; border-radius:4px;">&nbsp;{html.escape(st.upper())}&nbsp;</span>'
        ]
        files = ['base game'] + [f'update {u["version"]}' for u in info['updates']] + ([f'{len(info["dlc"])} DLC'] if info['dlc'] else [])
        pack_txt = f' · packs <b>{html.escape(info["pack"])}</b>' if info.get('pack') else ''
        rows.append(f'<span style="color:{COLORS["text_secondary"]}">Detected:</span> ' + html.escape(', '.join(files)) + pack_txt)
        if info.get('compressed'):
            rows.append(f'<span style="color:{COLORS["text_muted"]}">Compressed NSZ / XCZ ({len(info["compressed"])}): decompressed automatically into a temporary folder and cleaned up after extraction.</span>')
        if a.get('tested'):
            rows.append(f'<span style="color:{COLORS["text_secondary"]}">Upstream test:</span> {html.escape(a["tested"])}')
        if info.get('reason'):
            rc = COLORS['warn'] if info['supported'] else COLORS['error']
            rows.append(f'<span style="color:{rc}">{html.escape(info["reason"])}</span>')
        self._card_rows = rows
        self.card.setText('<br>'.join(rows))
        self.app_name.setPlaceholderText(info.get('name') or 'Automatic (game title)')
        self.package.setPlaceholderText(a.get('package') or 'Profile default')
        self._refresh_package_format_info()
        self.update_port_button()
        self.refresh_recommendation()

    def font_state(self):
        """For a game that crashes on launch without a shared font with U+25A1: what the build would do about it (fontcheck.resolve), else None"""
        if not (self.info or {}).get('needs_shared_font'):
            return None
        explicit = self.shared_font.text().strip() if self._preset == 'custom' else ''
        cfg = config.load()
        return fontcheck.resolve(fontcheck.FONT_SYSDATA, cfg.get('firmware'), explicit, cfg.get('shared_font'))

    def font_note_html(self, fs):
        if not fs:
            return ''
        if fs.blocked:
            return f'<span style="color:{COLORS["error"]}; font-weight:700">Cannot build: </span><span style="color:{COLORS["error"]}">{html.escape(fs.message)}</span>'
        return f'<span style="color:{COLORS["text_secondary"]}">System font:</span> {html.escape(fs.message)}'

    def update_port_button(self):
        i = self.info or {}
        fs = self.font_state()
        self.shared_font.setPlaceholderText(f'Automatic: {Path(fs.font).name}' if fs and fs.status in ('auto', 'configured') else
                                            'Console fonts (firmware)' if fs and fs.status == 'firmware' else 'Device Roboto (optional CJK .ttf)')
        if fs and fs.blocked:
            self.step.setText('Cannot build: this game needs a system font. See the warning above.')
            self.port_btn.setEnabled(False)
            self._set_font_warning(fs)
            return
        self._set_font_warning(fs)
        est = ((i.get('packaging_estimates') or {}).get(self._package_format) or {})
        fmt_ok = est.get('supported', True)
        if i and not self.porter.running():
            if not fmt_ok:
                self.step.setText('Choose another package format for this game.')
            elif i.get('supported') or (i.get('experimental') and self.experimental.isChecked()):
                self.step.setText('Ready to build your package.')
            elif i.get('experimental'):
                self.step.setText('Select the Custom preset and allow experimental titles to build this game.')
            else:
                self.step.setText('This game has no supported Android profile.')
        self.port_btn.setEnabled(
            bool(i.get('supported') or (i.get('experimental') and self.experimental.isChecked()))
            and fmt_ok
            and not self.porter.running()
        )

    def refresh_devices(self):
        cur = self.device.currentData() or config.load().get('device')
        def got(rows, code):
            self.device.blockSignals(True)
            self.device.clear()
            ready = [row for row in (rows or []) if row['state'] == 'device']
            for idx, row in enumerate(ready, 1):
                model = next((label[6:].replace('_', ' ') for label in row['info'].split()
                              if label.startswith('model:')), 'Android device')
                label = f'{model} · Device {idx}' if len(ready) > 1 else model
                self.device.addItem(label, row['serial'])
            if not self.device.count():
                self.device.addItem('No ADB device connected', '')
            i = self.device.findData(cur)
            if i >= 0:
                self.device.setCurrentIndex(i)
            self.device.blockSignals(False)
            self.detect_device()
        call_json(self, ['devices', '--json'], got)

    # ---- port execution ----
    def _set_font_warning(self, fs):
        rows = list(getattr(self, '_card_rows', None) or [])
        if rows and fs:
            rows.append(self.font_note_html(fs))
            self.card.setText('<br>'.join(rows))

    def start(self):
        cfg = config.load()
        fs = self.font_state()
        if fs and fs.blocked:   # the button is off already; a shortcut or a stale click still must not build a package that crashes on launch
            QMessageBox.warning(self, 'System font required', fs.message)
            return
        if not cfg.get('keys'):
            QMessageBox.warning(self, 'prod.keys required', 'Set the path to your dumped prod.keys in Setup & Tools first.')
            if self.win:
                self.win.tabs.setCurrentIndex(1)
            return
        args = ['port', self.folder.text().strip(), '--progress', 'json', '--package-format', self._package_format]
        if self.app_name.text().strip():
            args += ['--app-name', self.app_name.text().strip()]
        if self.language.currentData():
            args += ['--language', self.language.currentData()]
        if self.out.text().strip():
            args += ['--out', self.out.text().strip()]
        if self.install.isChecked():
            args.append('--install')
            if self._preset == 'custom':
                args += self.romfs_args()
        if self.device.currentData():
            args += ['--device', self.device.currentData()]
        if self._preset:
            args += ['--preset', self._preset]
        if self._preset == 'custom':
            args += ['--mode', self.render_mode.currentData(), '--fps-pin', str(self.fps_pin.currentData()),
                     '--super-res', self.super_res.currentData()]
            if self.fps60.isChecked():
                args.append('--fps60')
            if self.touch.isChecked():
                args.append('--touch')
            if self.mt_replay.isChecked():
                args.append('--mt-replay')
            if self.driver.text().strip():
                args += ['--vulkan-driver', self.driver.text().strip()]
            if self.package.text().strip():
                args += ['--package', self.package.text().strip()]
            if self.vercode.value():
                args += ['--vercode-offset', str(self.vercode.value())]
            if self.headroom.value() >= 0:
                args += ['--alias-headroom', str(self.headroom.value())]
            if self.no_menu_button.isChecked():
                args.append('--no-menu-button')
            if self.perf_recorder.isChecked():
                args.append('--perf-recorder')
            if self.shared_font.text().strip():
                args += ['--shared-font', self.shared_font.text().strip()]
            if self.debug.isChecked():
                args.append('--debug')
        if self.experimental.isChecked() and not self.info.get('supported'):
            args.append('--experimental')
        self.run(args)

    def install_now(self):
        if not self.result:
            return
        args = ['install', self.result['data'], '--apk', self.result['apk'], '--progress', 'json']
        if self.device.currentData():
            args += ['--device', self.device.currentData()]
        self.run(args + self.romfs_args())

    def romfs_args(self):
        if self.romfs_sd.isChecked():
            return ['--romfs-at', 'sd']
        return (['--romfs-at', self.romfs_at.text().strip()] if self.romfs_at.text().strip() else []) + (['--romfs-push'] if self.romfs_push.isChecked() else [])

    def run(self, args):
        self.activity_card.show()
        self.cancel_btn.show()
        self.open_btn.hide()
        self.inst_btn.hide()
        self.stages.clear()
        self.items = {}
        self.log.clear()
        self.prog.setValue(0)
        self.step.setText('Starting pipeline…')
        self.result = None
        self.t0 = time.time()
        self.cancelled = False
        for b in (self.port_btn, self.open_btn, self.inst_btn):
            b.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.append('$ porter ' + ' '.join(f'"{a}"' if ' ' in a else a for a in args))
        self.porter.start(args)

    def cancel(self):
        self.cancelled = True
        self.porter.cancel()
        self.append('[RED] Cancelled by user')

    def append(self, msg):
        red = msg.startswith('[RED] ')
        text = msg.removeprefix('[RED] ')
        col = COLORS['error'] if red else COLORS['accent_soft'] if text.startswith('$ ') else COLORS['text']
        esc = html.escape(text).replace('\n', '<br>')
        self.log.appendHtml(f'<span style="color:{col}">{esc}</span>')

    def item(self, k, name):
        it = self.items.get(k)
        if not it:
            it = QTreeWidgetItem(['•', name, '', ''])
            self.stages.addTopLevelItem(it)
            self.items[k] = it
        return it

    def on_event(self, ev):
        e = ev.get('ev')
        if e == 'stage':
            self.cur = ev
            it = self.item(ev['k'], ev['name'])
            it.setText(0, '▶')
            it.setForeground(0, QColor(COLORS['accent_soft']))
            it.setData(0, Qt.UserRole, time.time())
            self.step.setText(f'[{ev["k"]}/{ev["n"]}] {ev["name"]}' + (f' · {ev["step"]}' if ev.get('step') else ''))
            self.prog.setRange(0, 0)
        elif e == 'step':
            self.step.setText(f'{ev["name"]} · {ev["step"]}')
            self.prog.setRange(0, 0)
        elif e == 'progress':
            done, total = ev.get('done'), ev.get('total')
            count = '' if done is None else (
                f'{size(done)} / {size(total)}' if ev.get('unit') == 'B' and total
                else f'{done:,}' + (f' / {total:,}' if total else '') + (f' {ev["unit"]}' if ev.get('unit') else '')
            )
            self.step.setText(
                f'{ev["name"]}'
                + (f' · {ev["step"]}' if ev.get('step') else '')
                + (f' · {count}' if count else '')
                + (f' · {ev["note"]}' if ev.get('note') else '')
                + (f' · ETA {hms(ev["eta"])}' if ev.get('eta') else '')
            )
            if ev.get('frac') is not None:
                self.prog.setRange(0, 1000)
                self.prog.setValue(int(ev['frac'] * 1000))
            else:
                self.prog.setRange(0, 0)
        elif e == 'stage_end':
            it = self.item(ev['k'], ev['name'])
            ok = ev.get('ok', True)
            it.setText(0, '✓' if ok else '✗')
            it.setForeground(0, QColor(COLORS['ok'] if ok else COLORS['error']))
            it.setText(2, ev.get('summary', ''))
            it.setText(3, hms(ev.get('elapsed')))
            self.prog.setRange(0, 1000)
            self.prog.setValue(1000 if ok else 0)
        elif e == 'say':
            self.append(ev.get('msg', ''))
        elif e == 'result':
            self.result = ev

    def on_tick(self):
        if not self.porter.running():
            return
        for it in self.items.values():
            t = it.data(0, Qt.UserRole)
            if it.text(0) == '▶' and t:
                it.setText(3, hms(time.time() - t))

    def on_finished(self, code):
        self.cancel_btn.hide()
        self.cancel_btn.setEnabled(False)
        self.update_port_button()
        took = hms(time.time() - self.t0)
        if code == 0:
            self.step.setText(f'Completed successfully in {took}.')
            self.prog.setRange(0, 1000)
            self.prog.setValue(1000)
            if self.result:
                self.open_btn.show()
                self.open_btn.setEnabled(True)
                self.inst_btn.setVisible(self.result.get('package_format', 'standard') == 'standard')
                self.inst_btn.setEnabled(self.result.get('package_format', 'standard') == 'standard')
                if self.result.get('nxpack'):
                    self.step.setText(f'Created {Path(self.result["nxpack"]).name} in {took} — copy to Android and open with NXUnbound Installer.')
                elif self.result.get('package_format') == 'standalone' and self.result.get('apk'):
                    self.step.setText(f'Created standalone APK {Path(self.result["apk"]).name} in {took} — copy to Android and tap to install.')
        else:
            self.step.setText('Cancelled.' if self.cancelled or code == 130 else f'Failed after {took} — inspect the log below for details.')
            self.prog.setRange(0, 1000)
            self.prog.setValue(0)

    def open_out(self):
        if self.result:
            target = self.result.get('nxpack') or self.result.get('apk')
            if target:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(target).parent)))


# ---------------- Setup & Tools ----------------
class SetupTab(QWidget):
    FIELDS = [
        ('keys', 'prod.keys', 'file'),
        ('firmware', 'Console firmware (.nca folder)', 'dir'),
        ('ndk', 'Android NDK r27c', 'dir'),
        ('dotnet', '.NET SDK (dotnet)', 'file'),
        ('adb', 'Platform-tools (adb)', 'file'),
        ('out', 'Default output folder', 'dir'),
        ('device', 'Default ADB serial', 'text'),
        ('update_repo', 'Update repository (owner/repo)', 'text'),
        ('update_channel', 'Update channel', 'text'),
    ]

    def __init__(self, win, *, initial_rows=None):
        super().__init__()
        self.win = win

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(14)

        v.addWidget(make_page_header(
            'Setup and tools',
            'Prepare this computer to build Android packages.',
        ))

        req_card, req_lay = make_card(pad=16, spacing=12)
        req_lay.addWidget(section_label('Build tools'))
        help_text = QLabel('Download any missing tools, then choose the prod.keys file from your Switch below.')
        help_text.setObjectName('MutedHint')
        help_text.setWordWrap(True)
        req_lay.addWidget(help_text)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(['Status', 'Requirement', 'Details'])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.setAlternatingRowColors(True)
        self.table.setMinimumHeight(185)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        req_lay.addWidget(self.table)

        dl = QHBoxLayout()
        dl.setSpacing(10)
        self.dl_btn = QPushButton('Download Missing Tools')
        self.dl_btn.setProperty('variant', 'primary')
        self.dl_btn.clicked.connect(self.download)
        recheck_btn = QPushButton('Recheck')
        recheck_btn.clicked.connect(self.check)
        self.dl_step = QLabel('')
        self.dl_step.setObjectName('MutedHint')
        self.dl_prog = QProgressBar()
        self.dl_prog.setRange(0, 1000)
        self.dl_prog.setVisible(False)
        dl.addWidget(self.dl_btn)
        dl.addWidget(recheck_btn)
        dl.addWidget(self.dl_step, 1)
        dl.addWidget(self.dl_prog, 1)
        req_lay.addLayout(dl)
        self.fetch = Porter(self)
        self.fetch.event.connect(self.on_fetch)
        self.fetch.finished.connect(self.fetched)
        v.addWidget(req_card)

        set_card, set_lay = make_card(pad=16, spacing=12)
        set_lay.addWidget(section_label('Console files'))
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        self.edits = {}
        placeholders = {
            'keys': 'Path to your Switch prod.keys',
            'firmware': 'Optional: NAND SYSTEM Contents/registered (.nca files)',
            'ndk': 'Detected automatically',
            'dotnet': 'Detected automatically',
            'adb': 'Detected automatically',
            'out': 'Default: inside the selected game folder',
            'device': 'Default: only connected ADB device',
            'update_repo': 'Default: ItsKorayYT/NXUnbound (GitHub Releases)',
            'update_channel': 'stable or prerelease',
        }
        defaults = QWidget()
        defaults_form = QFormLayout(defaults)
        defaults_form.setContentsMargins(0, 5, 0, 4)
        for key, label, kind in self.FIELDS:
            e = QLineEdit()
            self.edits[key] = e
            e.setPlaceholderText(placeholders.get(key, ''))
            target = form if key in ('keys', 'firmware') else defaults_form
            target.addRow(label, e if kind == 'text' else path_row(e, lambda _=False, k=key, kd=kind: self.pick(k, kd)))
        set_lay.addLayout(form)
        disclosure(set_lay, 'Tool paths and defaults', defaults)

        row = QHBoxLayout()
        row.addStretch(1)
        save = QPushButton('Save and check setup')
        save.setProperty('variant', 'primary')
        save.clicked.connect(self.save)
        row.addWidget(save)
        set_lay.addLayout(row)
        v.addWidget(set_card)
        v.addStretch(1)

        scroll.setWidget(body)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)
        self.load(check_now=initial_rows is None)
        if initial_rows is not None:
            self._render_rows(initial_rows)

    def download(self):
        self.dl_btn.setEnabled(False)
        self.dl_step.setText('Fetching tool download manifests…')
        call_json(self, ['tools', '--json'], self.confirm_download)

    def confirm_download(self, items, code):
        self.dl_btn.setEnabled(True)
        self.dl_step.setText('')
        if items is None:
            QMessageBox.warning(self, 'Download tools', 'Could not read download lists from Google and Microsoft. Check your internet connection and try again.')
            return
        if not items:
            QMessageBox.information(self, 'Download tools', 'All required tools are already installed.')
            return
        rows = ''.join(f'<li><b>{it["name"]}</b> {it["version"]}, {size(it["size"])}, from {it["url"].split("/")[2]} (<a href="{it["license"]}">license</a>)</li>' for it in items)
        box = QMessageBox(
            QMessageBox.Question,
            'Download Missing Tools',
            f'<p>Download and unpack into your toolchains folder:</p><ul>{rows}</ul>'
            '<p>These tools are provided by Google and Microsoft under their own licenses.</p>',
            QMessageBox.Yes | QMessageBox.No,
            self,
        )
        box.setTextFormat(Qt.RichText)
        if box.exec() != QMessageBox.Yes:
            return
        self.dl_btn.setEnabled(False)
        self.dl_prog.setVisible(True)
        self.dl_prog.setRange(0, 0)
        self.dl_errors = []
        self.fetch.start(['tools', '--download', '--progress', 'json'])

    def on_fetch(self, ev):
        e = ev.get('ev')
        if e == 'stage':
            self.dl_step.setText(f'[{ev["k"]}/{ev["n"]}] {ev["name"]}')
            self.dl_prog.setRange(0, 0)
        elif e == 'progress':
            done, total = ev.get('done'), ev.get('total')
            self.dl_step.setText(
                f'{ev["name"]} · {ev.get("step") or ""}'
                + (f' · {size(done)} / {size(total)}' if ev.get('unit') == 'B' and total and done is not None else '')
            )
            if ev.get('frac') is not None:
                self.dl_prog.setRange(0, 1000)
                self.dl_prog.setValue(int(ev['frac'] * 1000))
            else:
                self.dl_prog.setRange(0, 0)
        elif e == 'say' and ev.get('msg', '').startswith('[RED] '):
            self.dl_errors.append(ev['msg'].removeprefix('[RED] '))

    def fetched(self, code):
        self.dl_btn.setEnabled(True)
        self.dl_prog.setVisible(False)
        self.dl_step.setText('Toolchains ready.' if code == 0 else 'Download failed.')
        if code:
            QMessageBox.warning(self, 'Download failed', '\n'.join(self.dl_errors) or 'The tool download failed.')
        self.load()

    def pick(self, key, kind):
        e = self.edits[key]
        p = QFileDialog.getExistingDirectory(self, key, e.text()) if kind == 'dir' else QFileDialog.getOpenFileName(self, key, e.text())[0]
        if p:
            e.setText(p)

    def load(self, *, check_now=True):
        for k, v in config.load().items():
            if k in self.edits:
                self.edits[k].setText(v)
        if check_now:
            self.check()

    def save(self):
        c = config.load()
        for k, e in self.edits.items():
            c[k] = e.text().strip()
        config.save(c)
        self.check()

    def _render_rows(self, rows):
        self.table.setRowCount(0)
        for r in sorted(rows or [], key=lambda row: row['ok'] or not row['required']):
            i = self.table.rowCount()
            self.table.insertRow(i)
            label = 'Ready' if r['ok'] else ('Missing' if r['required'] else 'Optional')
            mark = QTableWidgetItem(label)
            mark.setForeground(QColor(COLORS['ok'] if r['ok'] else COLORS['error'] if r['required'] else COLORS['warn']))
            self.table.setItem(i, 0, mark)
            self.table.setItem(i, 1, QTableWidgetItem(r['name']))
            detail = r['detail'] + (f'  →  {r["fix"]}' if r['fix'] and not r['ok'] else '')
            self.table.setItem(i, 2, QTableWidgetItem(detail))
        self.table.resizeRowsToContents()
        ready = bool(rows) and all(r['ok'] or not r['required'] for r in rows)
        if self.win:
            self.win._doctor_rows = list(rows or [])
            self.win.set_ready(ready)

    def check(self):
        call_json(self, ['doctor', '--json'], lambda rows, _code: self._render_rows(rows))


# ---------------- Game Library ----------------
class GamesTab(QWidget):
    def __init__(self):
        super().__init__()
        self._all_rows = []
        self._filtered_rows = []
        self._filter_status = 'all'

        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(14)
        v.addWidget(make_page_header(
            'Game library',
            'Find a game and check its tested devices, settings and known issues.',
        ))

        card, lay = make_card(pad=16, spacing=12)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Search by game, title ID or hardware…')
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName('Search games')
        self.search.textChanged.connect(self._apply_filter)
        lay.addWidget(self.search)

        self._pills = {}
        for key, label in (
            ('all', 'All'),
            ('mali_verified', 'Mali Verified'),
            ('playable', 'Upstream Playable'),
        ):
            b = QPushButton(label)
            b.setProperty('variant', 'pill')
            b.setCheckable(True)
            b.setChecked(key == 'all')
            b.clicked.connect(lambda _=False, k=key: self._set_status(k))
            self._pills[key] = b
            bar.addWidget(b)

        self.count_lbl = QLabel('Loading…')
        self.count_lbl.setObjectName('MutedHint')
        bar.addStretch(1)
        bar.addWidget(self.count_lbl)
        self.detail_btn = QPushButton('View Details…')
        self.detail_btn.setProperty('variant', 'primary')
        self.detail_btn.setEnabled(False)
        self.detail_btn.clicked.connect(self.open_selected_detail)
        bar.addWidget(self.detail_btn)
        lay.addLayout(bar)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(['Game', 'Upstream', 'NXUnbound', 'Mali', 'Adreno'])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.itemSelectionChanged.connect(lambda: self.detail_btn.setEnabled(self.table.currentRow() >= 0))
        self.table.cellClicked.connect(lambda row, column: self.open_row_detail(row) if column == 0 else None)
        self.table.itemActivated.connect(lambda item: self.open_row_detail(item.row()))
        hh = self.table.horizontalHeader()
        hh.setSortIndicator(-1, Qt.AscendingOrder)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        lay.addWidget(self.table, 1)
        v.addWidget(card, 1)

        self.reload()

    def reload(self):
        call_json(self, ['compat', 'list', '--json'], self.got)

    def _set_status(self, key):
        self._filter_status = key
        for k, b in self._pills.items():
            b.setChecked(k == key)
        self._apply_filter()

    def got(self, rows, code):
        if code or not isinstance(rows, dict):
            self.count_lbl.setText('Library unavailable')
            return
        self._all_rows = rows.get('games', [])
        self._apply_filter()

    def _matches_filter(self, r):
        st = (r.get('upstream_status') or r.get('status') or '').lower()
        mali = (r.get('mali_status') or 'untested').lower()
        if self._filter_status == 'all':
            return True
        if self._filter_status == 'mali_verified':
            return mali.startswith('verified_')
        return st == self._filter_status

    def _apply_filter(self):
        q = self.search.text().strip().lower()
        rows = [
            r for r in self._all_rows
            if self._matches_filter(r)
            and (
                not q
                or q in r.get('name', '').lower()
                or q in r.get('id', '').lower()
                or q in (r.get('upstream_tested') or r.get('tested') or '').lower()
                or q in (r.get('tested_gpu') or '').lower()
                or q in (r.get('tested_device') or '').lower()
            )
        ]
        self._filtered_rows = rows
        self.count_lbl.setText(f'{len(rows)} of {len(self._all_rows)}')
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            up_st = r.get('upstream_status') or r.get('status') or 'unknown'
            mali_st = r.get('mali_status') or 'untested'
            name_it = QTableWidgetItem(r.get('name', ''))
            name_it.setData(Qt.UserRole, r.get('id', ''))
            name_it.setToolTip(f'{r.get("id", "")}\nClick for game details')

            up_it = QTableWidgetItem(up_st.upper())
            up_it.setForeground(QColor(STATUS_COLOUR.get(up_st, COLORS['text_secondary'])))

            nx, mali, adreno = (QTableWidgetItem(r.get(k, 'untested').replace('_', ' ').capitalize())
                                for k in ('nxunbound_status', 'mali_status', 'adreno_status'))
            for it in (nx, mali, adreno):
                colour = 'ok' if it.text() == 'Verified playable' else 'muted' if it.text() == 'Untested' else 'warn'
                it.setForeground(QColor(COLORS['text_muted' if colour == 'muted' else colour]))
            adreno_up = r.get('upstream_adreno_status', 'unrecorded')
            if adreno.text() == 'Untested' and adreno_up != 'unrecorded':
                adreno.setText('Upstream · ' + adreno_up)
                adreno.setForeground(QColor(COLORS['accent_soft']))
            for j, it in enumerate((name_it, up_it, nx, mali, adreno)):
                self.table.setItem(i, j, it)
        self.table.setSortingEnabled(True)
        self.detail_btn.setEnabled(False)

    def open_selected_detail(self):
        row = self.table.currentRow()
        if row >= 0:
            self.open_row_detail(row)

    def open_row_detail(self, row):
        it = self.table.item(row, 0)
        if not it:
            return
        tid = it.data(Qt.UserRole)
        initial = next((r for r in self._all_rows if r.get('id') == tid), None)
        if tid:
            from gui.dialogs import GameDetailDialog
            GameDetailDialog(tid, self, initial_data=initial).exec()


# ---------------- Save Manager ----------------
class SavesTab(QWidget):
    def __init__(self):
        super().__init__()
        self.busy = None

        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(14)
        v.addWidget(make_page_header(
            'Save Manager',
            'Export and import console-compatible save folders between your Android device and this PC.',
        ))

        info = QFrame()
        info.setObjectName('InfoBanner')
        il = QVBoxLayout(info)
        il.setContentsMargins(14, 10, 14, 10)
        lab = QLabel(
            f'<span style="color:{COLORS["text_secondary"]}">Saves are stored in '
            f'<span style="font-family:Consolas,Menlo,monospace; color:{COLORS["accent_soft"]};">Android/data/&lt;package&gt;/files/saves</span> '
            'using the standard Switch save layout. Importing automatically creates a backup snapshot '
            f'(<span style="font-family:Consolas,Menlo,monospace; color:{COLORS["accent_soft"]};">*-before-import</span>) '
            'on your device before replacing the active save.</span>'
        )
        lab.setWordWrap(True)
        lab.setTextFormat(Qt.RichText)
        il.addWidget(lab)
        v.addWidget(info)

        card, lay = make_card(pad=16, spacing=12)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.app = QComboBox()
        self.app.currentIndexChanged.connect(self.refresh)
        r = QPushButton('Refresh')
        r.clicked.connect(self.load_apps)
        row.addWidget(QLabel('Installed Port'))
        row.addWidget(self.app, 1)
        row.addWidget(r)
        lay.addLayout(row)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['Save Snapshot', 'Created', 'Files', 'Size'])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.setAlternatingRowColors(True)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        lay.addWidget(self.table, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.b_export = QPushButton('Export Active Save…')
        self.b_export.setProperty('variant', 'primary')
        self.b_export.clicked.connect(self.export_new)
        self.b_copy = QPushButton('Copy Selected Snapshot…')
        self.b_copy.clicked.connect(self.export_chosen)
        self.b_import = QPushButton('Import Folder…')
        self.b_import.clicked.connect(lambda: self.import_(False))
        self.b_zip = QPushButton('Import .zip…')
        self.b_zip.clicked.connect(lambda: self.import_(True))
        for w in (self.b_export, self.b_copy, self.b_import, self.b_zip):
            actions.addWidget(w)
        actions.addStretch(1)
        lay.addLayout(actions)

        self.status = QLabel('')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.RichText)
        lay.addWidget(self.status)
        v.addWidget(card, 1)

        self.load_apps()

    def _set_status(self, msg, kind='muted'):
        if not msg:
            self.status.setText('')
            return
        if msg.startswith('[RED] '):
            msg = msg.removeprefix('[RED] ')
            kind = 'error'
        col = {'error': COLORS['error'], 'ok': COLORS['ok'], 'accent': COLORS['accent_soft']}.get(kind, COLORS['text_secondary'])
        self.status.setText(f'<span style="color:{col}">{html.escape(msg)}</span>')

    def pkg(self):
        return self.app.currentData() or ''

    def set_busy(self, msg, show=True):
        if msg and show:
            self._set_status(msg, 'accent')
        elif not msg and self.busy:
            self._set_status('')
        self.busy = msg
        for w in (self.b_export, self.b_copy, self.b_import, self.b_zip, self.app):
            w.setEnabled(not msg and (w is self.app or bool(self.pkg())))

    def load_apps(self):
        def got(rows, code):
            cur = self.pkg()
            self.app.blockSignals(True)
            self.app.clear()
            for pk in rows if isinstance(rows, list) else []:
                self.app.addItem(pk, pk)
            if not self.app.count():
                self.app.addItem('No ported games found on connected device', '')
            i = self.app.findData(cur)
            self.app.setCurrentIndex(max(i, 0))
            self.app.blockSignals(False)
            self.set_busy(None)
            self.refresh()
            if not isinstance(rows, list):
                self._set_status((rows or {}).get('error', 'Could not query installed ports over ADB.'), 'error')
        self.set_busy('Scanning connected Android device…')
        call_json(self, ['saves', 'apps', '--json'], got)

    def refresh(self, show=True):
        self.table.setRowCount(0)
        if not self.pkg():
            return
        def got(rows, code):
            self.set_busy(None)
            if not isinstance(rows, list):
                self._set_status((rows or {}).get('error', 'Could not list device save folders.'), 'error')
                return
            self.table.setRowCount(len(rows))
            for i, r in enumerate(rows):
                cells = (
                    r['name'] + ('  (+ device save)' if r['device'] else ''),
                    time.strftime('%Y-%m-%d %H:%M', time.localtime(r['time'])),
                    str(r['files']),
                    size(r['bytes']),
                )
                for j, c in enumerate(cells):
                    it = QTableWidgetItem(c)
                    it.setData(Qt.UserRole, r['name'])
                    self.table.setItem(i, j, it)
            if not rows:
                self._set_status('No save snapshots on the device yet. Click "Export Active Save…" or export from the in-game pause menu.')
        self.set_busy('Reading save snapshots…', show)
        call_json(self, ['saves', 'list', '--package', self.pkg(), '--json'], got)

    def done(self, what):
        def got(res, code):
            self.set_busy(None)
            if code or not isinstance(res, dict) or res.get('error'):
                self._set_status(f'{what} failed: {(res or {}).get("error", "see porter saves for details")}', 'error')
            elif 'folder' in res:
                self._set_status(f'Exported to {res["folder"]}', 'ok')
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(res['folder']).parent)))
            else:
                extra = f'; previous save backed up as {res["backup"]}' if res.get('backup') else ''
                self._set_status(f'Imported {res.get("name")}{extra}. Reopen the game on your device.', 'ok')
            if not code:
                self.refresh(show=False)
        return got

    def export_new(self):
        d = QFileDialog.getExistingDirectory(self, 'Destination folder for exported save')
        if not d:
            return
        self.set_busy(f'Exporting active save for {self.pkg()}…')
        call_json(self, ['saves', 'export', d, '--package', self.pkg(), '--json'], self.done('Save export'))

    def export_chosen(self):
        it = self.table.item(self.table.currentRow(), 0) if self.table.currentRow() >= 0 else None
        if not it:
            self._set_status('Select a save snapshot from the table first.')
            return
        d = QFileDialog.getExistingDirectory(self, 'Destination folder for save snapshot')
        if not d:
            return
        self.set_busy(f'Copying {it.data(Qt.UserRole)}…')
        call_json(self, ['saves', 'export', d, '--name', it.data(Qt.UserRole), '--package', self.pkg(), '--json'], self.done('Snapshot copy'))

    def import_(self, zipped):
        src = (
            QFileDialog.getOpenFileName(self, 'Select save archive (.zip)', '', 'Zip archives (*.zip)')[0]
            if zipped else QFileDialog.getExistingDirectory(self, 'Select save folder (files at top level)')
        )
        if not src:
            return
        if QMessageBox.question(
            self,
            'Import Save',
            f'Replace {self.pkg()}\'s save on the device with {Path(src).name}?\n\n'
            'The game will be stopped and the current save will be backed up automatically (*-before-import) first.',
        ) != QMessageBox.Yes:
            return
        self.set_busy(f'Importing {Path(src).name}…')
        call_json(self, ['saves', 'import', src, '--package', self.pkg(), '--json'], self.done('Save import'))


# ---------------- Diagnostics Tab ----------------
class DiagnosticsTab(QWidget):
    def __init__(self):
        super().__init__()
        self.busy = None
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 22, 28, 22)
        v.setSpacing(14)

        v.addWidget(make_page_header(
            'Diagnostics & Flight Recorder',
            'Toggle the low-overhead performance flight recorder (DM_VK_RECORDER=1) and export sanitized testing logs over ADB.',
        ))

        card, lay = make_card()
        info = QLabel(
            f'<span style="color:{COLORS["text_secondary"]};">'
            'When enabled, NXUnbound records a 256-frame rolling ring buffer in RAM and writes drop-context windows '
            f'to <span style="font-family:Consolas,Menlo,monospace; color:{COLORS["accent_soft"]};">perf_recorder_summary.txt</span> '
            f'and <span style="font-family:Consolas,Menlo,monospace; color:{COLORS["accent_soft"]};">perf_recorder.tsv</span> '
            'on a background thread (zero gameplay overhead when off). '
            'Exported diagnostic bundles never include saves, ROMs, keys, firmware, or device serial numbers.</span>'
        )
        info.setWordWrap(True)
        info.setTextFormat(Qt.RichText)
        lay.addWidget(info)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(QLabel('Installed Game'))
        self.app = QComboBox()
        self.app.currentIndexChanged.connect(lambda _: self.refresh())
        row.addWidget(self.app, 1)
        r = QPushButton('Refresh')
        r.clicked.connect(self.load_apps)
        row.addWidget(r)
        lay.addLayout(row)

        self.rec_state = QLabel('Select an installed game to inspect flight recorder status.')
        self.rec_state.setWordWrap(True)
        self.rec_state.setTextFormat(Qt.RichText)
        lay.addWidget(self.rec_state)

        self.files_box = QPlainTextEdit()
        self.files_box.setReadOnly(True)
        self.files_box.setMaximumHeight(160)
        self.files_box.setPlaceholderText('Diagnostic files on device will be listed here…')
        lay.addWidget(self.files_box)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.b_enable = QPushButton('Enable Flight Recorder')
        self.b_enable.setProperty('variant', 'primary')
        self.b_enable.clicked.connect(lambda: self.toggle_recorder(True))
        self.b_disable = QPushButton('Disable Flight Recorder')
        self.b_disable.clicked.connect(lambda: self.toggle_recorder(False))
        self.b_export = QPushButton('Export Diagnostics Bundle…')
        self.b_export.setProperty('variant', 'primary')
        self.b_export.clicked.connect(self.export_bundle)
        for w in (self.b_enable, self.b_disable, self.b_export):
            actions.addWidget(w)
        actions.addStretch(1)
        lay.addLayout(actions)

        self.status = QLabel('')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.RichText)
        lay.addWidget(self.status)
        v.addWidget(card, 1)

        self.load_apps()

    def _set_status(self, msg, kind='muted'):
        if not msg:
            self.status.setText('')
            return
        col = {'error': COLORS['error'], 'ok': COLORS['ok'], 'accent': COLORS['accent_soft']}.get(kind, COLORS['text_secondary'])
        self.status.setText(f'<span style="color:{col}">{html.escape(msg)}</span>')

    def pkg(self):
        return self.app.currentData() or ''

    def set_busy(self, msg):
        if msg:
            self._set_status(msg, 'accent')
        elif self.busy:
            self._set_status('')
        self.busy = msg
        for w in (self.b_enable, self.b_disable, self.b_export, self.app):
            w.setEnabled(not msg and (w is self.app or bool(self.pkg())))

    def load_apps(self):
        def got(rows, code):
            cur = self.pkg()
            self.app.blockSignals(True)
            self.app.clear()
            for pk in rows if isinstance(rows, list) else []:
                self.app.addItem(pk, pk)
            if not self.app.count():
                self.app.addItem('No ported games found on connected device', '')
            i = self.app.findData(cur)
            self.app.setCurrentIndex(max(i, 0))
            self.app.blockSignals(False)
            self.set_busy(None)
            self.refresh()
            if not isinstance(rows, list):
                self._set_status((rows or {}).get('error', 'Could not query installed ports over ADB.'), 'error')
        self.set_busy('Scanning connected Android device…')
        call_json(self, ['saves', 'apps', '--json'], got)

    def refresh(self):
        self.files_box.clear()
        if not self.pkg():
            self.rec_state.setText(f'<span style="color:{COLORS["text_secondary"]};">No ported game selected.</span>')
            return
        def got(res, code):
            self.set_busy(None)
            if code or not isinstance(res, dict) or 'error' in res:
                self._set_status((res or {}).get('error', 'Could not read diagnostics status.'), 'error')
                return
            on = bool(res.get('recorder_enabled'))
            badge = f'<b style="color:{COLORS["ok"]};">ENABLED (DM_VK_RECORDER=1)</b>' if on else f'<b style="color:{COLORS["text_secondary"]};">Disabled</b>'
            self.rec_state.setText(f'Flight Recorder for <b>{html.escape(self.pkg())}</b>: {badge}')
            files = res.get('files') or {}
            if files:
                lines = [f'{name:28s} {sz:>12,} bytes' for name, sz in sorted(files.items())]
                self.files_box.setPlainText('\n'.join(lines))
            else:
                self.files_box.setPlainText('No diagnostic logs on device yet. Launch the game to generate log.txt and recorder output.')
        self.set_busy(f'Inspecting {self.pkg()}…')
        call_json(self, ['diagnostics', 'status', '--package', self.pkg(), '--json'], got)

    def toggle_recorder(self, enable):
        if not self.pkg():
            return
        flag = '--on' if enable else '--off'
        def got(res, code):
            self.set_busy(None)
            if code or not isinstance(res, dict) or 'error' in res:
                self._set_status((res or {}).get('error', 'Could not update env.txt.'), 'error')
                return
            state = 'enabled (DM_VK_RECORDER=1)' if enable else 'disabled'
            self._set_status(f'Flight recorder {state} for {self.pkg()}. Restart the game on your phone to apply.', 'ok')
            self.refresh()
        self.set_busy(f'Updating env.txt for {self.pkg()}…')
        call_json(self, ['diagnostics', 'recorder', flag, '--package', self.pkg(), '--json'], got)

    def export_bundle(self):
        if not self.pkg():
            return
        d = QFileDialog.getExistingDirectory(self, 'Destination folder for diagnostics bundle')
        if not d:
            return
        def got(res, code):
            self.set_busy(None)
            if code or not isinstance(res, dict) or 'error' in res:
                self._set_status((res or {}).get('error', 'Diagnostic export failed.'), 'error')
                return
            target = res.get('zip') or res.get('folder') or d
            pulled = res.get('pulled_files') or []
            self._set_status(f'Exported {len(pulled)} device file(s) to {target}', 'ok')
        self.set_busy(f'Exporting diagnostics for {self.pkg()}…')
        call_json(self, ['diagnostics', 'export', d, '--package', self.pkg(), '--json'], got)


# ---------------- Main Window & Sidebar Shell ----------------
class _DoctorCheckThread(QThread):
    """Run toolchain checks in-process off the UI thread so startup avoids spawning an extra frozen process."""
    done = Signal(list)

    def run(self):
        try:
            from porter import toolchain
            rows = [r.as_dict() for r in toolchain.checks()]
        except Exception:
            rows = []
        self.done.emit(rows)


class _NavTabsProxy:
    """Thin tab-like navigation handle so callers can switch pages by index or widget."""
    def __init__(self, stack, buttons, ensure_page=None):
        self._stack = stack
        self._buttons = buttons
        self._ensure_page = ensure_page

    def setCurrentIndex(self, idx):
        if self._ensure_page is not None:
            self._ensure_page(idx)
        self._stack.setCurrentIndex(idx)
        for i, b in enumerate(self._buttons):
            b.setChecked(i == idx)

    def setCurrentWidget(self, w):
        idx = self._stack.indexOf(w)
        if idx >= 0:
            self.setCurrentIndex(idx)

    def currentIndex(self):
        return self._stack.currentIndex()


class Window(QMainWindow):
    def __init__(self, *, defer_startup=True):
        super().__init__()
        self.setWindowTitle(f'NXUnbound  ·  v{__version__}')
        self.resize(1140, 820)
        self.setMinimumSize(940, 680)
        self._doctor_rows = None
        self._doctor_thread = None
        self._startup_timer = None
        self._devices_timer = None

        root = QWidget()
        root.setObjectName('RootCanvas')
        hl = QHBoxLayout(root)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)

        # Left Navigation Sidebar
        sidebar = QFrame()
        sidebar.setObjectName('Sidebar')
        sidebar.setFixedWidth(204)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(16, 20, 16, 16)
        sl.setSpacing(5)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo_lbl = QLabel()
        icon_path = Path(__file__).parent / 'icon.png'
        if icon_path.is_file():
            logo_lbl.setPixmap(QPixmap(str(icon_path)).scaled(36, 36, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        logo_lbl.setFixedSize(36, 36)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(1)
        bt = QLabel('NXUnbound')
        bt.setObjectName('BrandTitle')
        bs = QLabel(f'Version {__version__}')
        bs.setObjectName('BrandTagline')
        brand_text.addWidget(bt)
        brand_text.addWidget(bs)
        brand_row.addWidget(logo_lbl)
        brand_row.addLayout(brand_text, 1)
        sl.addLayout(brand_row)

        sl.addSpacing(30)

        self.stack = QStackedWidget()
        self.port = PortTab(self, defer_startup=defer_startup)
        self._pages = [self.port, None, None, None, None]
        self._page_factories = {
            1: lambda: SetupTab(self, initial_rows=self._doctor_rows),
            2: GamesTab,
            3: SavesTab,
            4: DiagnosticsTab,
        }
        nav_labels = [
            'Build a game',
            'Setup and tools',
            'Game library',
            'Save manager',
            'Diagnostics',
        ]
        self._nav_buttons = []
        for idx, label in enumerate(nav_labels):
            if idx in (0, 3):
                if idx:
                    sl.addSpacing(16)
                group = QLabel('Workspace' if idx == 0 else 'Device')
                group.setObjectName('NavGroup')
                sl.addWidget(group)
            self.stack.addWidget(self.port if idx == 0 else QWidget())
            btn = QPushButton(label)
            icon_name = ('port', 'setup', 'library', 'saves', 'diagnostics')[idx]
            btn.setIcon(QIcon(line_icon(icon_name, '#E0E7E7')))
            btn.setIconSize(QSize(18, 18))
            btn.setProperty('nav', True)
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            btn.clicked.connect(lambda _=False, i=idx: self.tabs.setCurrentIndex(i))
            self._nav_buttons.append(btn)
            sl.addWidget(btn)

        self.tabs = _NavTabsProxy(self.stack, self._nav_buttons, ensure_page=self._ensure_page)
        sl.addStretch(1)

        self.ready_pill = QPushButton('Checking setup…')
        self.ready_pill.setObjectName('ReadyPill')
        self.ready_pill.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        sl.addWidget(self.ready_pill)

        get_inst = QPushButton('Get phone installer…')
        get_inst.setObjectName('SidebarUtilBtn')
        get_inst.setToolTip('Install NXUnbound Installer on your Android phone via Wi-Fi QR code, USB (ADB), or APK file.')
        get_inst.clicked.connect(self.show_installer)
        sl.addWidget(get_inst)

        check_upd = QPushButton('Check for updates…')
        check_upd.setObjectName('SidebarUtilBtn')
        check_upd.setToolTip('Check GitHub Releases for NXUnbound updates and inspect compatibility DB metadata.')
        check_upd.clicked.connect(self.show_updates)
        sl.addWidget(check_upd)

        open_cfg = QPushButton('Open app data folder')
        open_cfg.setObjectName('SidebarUtilBtn')
        open_cfg.setToolTip('Open the folder holding config.json, signing-key.json, and downloaded toolchains.')
        open_cfg.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(config.path().parent))))
        sl.addWidget(open_cfg)

        hl.addWidget(sidebar)
        hl.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        if defer_startup:
            self._startup_timer = QTimer(self)
            self._startup_timer.setSingleShot(True)
            self._startup_timer.timeout.connect(self._start_deferred_probes)
            self._startup_timer.start(0)

    def _ensure_page(self, idx):
        if idx < 0 or idx >= len(self._pages):
            return None
        page = self._pages[idx]
        if page is None:
            factory = self._page_factories[idx]
            page = factory()
            self._pages[idx] = page
            placeholder = self.stack.widget(idx)
            self.stack.insertWidget(idx, page)
            if placeholder is not None:
                self.stack.removeWidget(placeholder)
                placeholder.deleteLater()
        return page

    @property
    def setup(self):
        return self._ensure_page(1)

    @property
    def games(self):
        return self._ensure_page(2)

    @property
    def saves(self):
        return self._ensure_page(3)

    @property
    def diagnostics(self):
        return self._ensure_page(4)

    def _start_deferred_probes(self):
        # Run toolchain check in-process off the UI thread so the sidebar badge updates
        # quickly without spawning an extra frozen nxunbound.exe subprocess.
        if self._doctor_thread is None:
            th = _DoctorCheckThread(self)
            th.done.connect(self._on_doctor_checked)
            self._doctor_thread = th
            th.start()
        # Start ADB device discovery shortly after the first frame is painted.
        self._devices_timer = QTimer(self)
        self._devices_timer.setSingleShot(True)
        self._devices_timer.timeout.connect(self.port.refresh_devices)
        self._devices_timer.start(40)

    def _on_doctor_checked(self, rows):
        self._doctor_rows = list(rows or [])
        ready = bool(rows) and all(r['ok'] or not r['required'] for r in rows)
        self.set_ready(ready)
        if self._pages[1] is not None:
            self._pages[1]._render_rows(rows)

    def closeEvent(self, event):
        for timer in (self._startup_timer, self._devices_timer):
            if timer is not None and timer.isActive():
                timer.stop()
        th = self._doctor_thread
        if th is not None and th.isRunning():
            th.wait(2000)
        super().closeEvent(event)

    def show_installer(self):
        self.port.open_installer_dialog()

    def show_updates(self):
        from gui.dialogs import UpdateDialog
        dialog = UpdateDialog(self)
        dialog.metadata_updated.connect(lambda: self._pages[2].reload() if self._pages[2] is not None else None)
        dialog.metadata_updated.connect(self.port.refresh_recommendation)
        dialog.exec()
        dialog.deleteLater()

    def set_ready(self, ok):
        self.ready_pill.setText('Tools ready' if ok else 'Finish setup…')
        self.ready_pill.setProperty('state', 'ok' if ok else 'warn')
        self.ready_pill.style().unpolish(self.ready_pill)
        self.ready_pill.style().polish(self.ready_pill)



def _set_windows_app_id():
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('org.nxunbound.desktop')
    except Exception:
        pass


def _find_app_ico():
    gui_dir = Path(__file__).resolve().parent
    for cand in (gui_dir / 'nxunbound.ico', gui_dir.parent / 'packaging' / 'nxunbound.ico'):
        if cand.is_file():
            return cand
    return None


def _load_app_icon():
    ico_path = _find_app_ico()
    if ico_path is not None:
        ic = QIcon(str(ico_path))
        if not ic.isNull():
            return ic, ico_path
    png_path = Path(__file__).resolve().parent / 'icon.png'
    ic = QIcon()
    if png_path.is_file():
        pm = QPixmap(str(png_path))
        if not pm.isNull():
            for sz in (16, 24, 32, 48, 64, 128, 256):
                ic.addPixmap(pm.scaled(sz, sz, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    return ic, None


def _apply_windows_taskbar_icon(window, ico_path):
    """Apply native multi-size Win32 HICONs to both HWND and window class for crisp Windows 10/11 taskbar icons."""
    if sys.platform != 'win32' or ico_path is None:
        return
    try:
        import ctypes
        u32 = ctypes.windll.user32
        u32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u32.LoadImageW.restype = ctypes.c_void_p
        u32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
        u32.SendMessageW.restype = ctypes.c_ssize_t
        set_cls = getattr(u32, 'SetClassLongPtrW', u32.SetClassLongW)
        set_cls.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        set_cls.restype = ctypes.c_void_p

        hwnd = ctypes.c_void_p(int(window.winId()))
        IMAGE_ICON, LR_LOADFROMFILE, WM_SETICON = 1, 0x0010, 0x0080
        ICON_SMALL, ICON_BIG, GCLP_HICON, GCLP_HICONSM = 0, 1, -14, -34
        big_w, big_h = u32.GetSystemMetrics(11), u32.GetSystemMetrics(12)
        sm_w, sm_h = u32.GetSystemMetrics(49), u32.GetSystemMetrics(50)
        h_big = u32.LoadImageW(None, str(ico_path), IMAGE_ICON, big_w, big_h, LR_LOADFROMFILE)
        h_sm = u32.LoadImageW(None, str(ico_path), IMAGE_ICON, sm_w, sm_h, LR_LOADFROMFILE)
        if h_big:
            u32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, ctypes.c_void_p(h_big))
            set_cls(hwnd, GCLP_HICON, ctypes.c_void_p(h_big))
        if h_sm:
            u32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, ctypes.c_void_p(h_sm))
            set_cls(hwnd, GCLP_HICONSM, ctypes.c_void_p(h_sm))
        window._win32_hicons = (h_big, h_sm)
    except Exception:
        pass


def main(argv):
    _set_windows_app_id()
    app = QApplication(argv)
    app.setApplicationName('NXUnbound')
    apply_theme(app)
    app_icon, ico_path = _load_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    w = Window()
    if not app_icon.isNull():
        w.setWindowIcon(app_icon)
    w.show()
    _apply_windows_taskbar_icon(w, ico_path)
    return app.exec()
