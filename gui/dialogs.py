# SPDX-License-Identifier: GPL-3.0-only
# NXUnbound modal dialogs: Game Details (compatibility breakdown + sanitized report export)
# and Check for Updates (release check, verified download, and compatibility metadata status).
import html
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from porter import __version__, compat, config
from gui.runner import call_json
from gui.theme import COLORS, STATUS_COLOUR


def _badge_html(label, bg, fg='#0A0A0F'):
    return f'<span style="background:{bg}; color:{fg}; font-weight:700; font-size:11px; padding:2px 8px; border-radius:4px;">&nbsp;{html.escape(label)}&nbsp;</span>'


class GameDetailDialog(QDialog):
    """Detailed compatibility sheet distinguishing Upstream/Adreno data from NXUnbound/Mali verification."""

    def __init__(self, title_id, parent=None, initial_data=None):
        super().__init__(parent)
        self.title_id = title_id
        self.data = initial_data
        self.setWindowTitle(f'NXUnbound — Game Compatibility Details ({title_id})')
        self.resize(780, 660)
        self.setStyleSheet(f'QDialog {{ background-color: {COLORS["canvas"]}; }}')

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        self.header_lbl = QLabel(f'<span style="font-size:18px; font-weight:700;">Loading {html.escape(title_id)}…</span>')
        self.header_lbl.setTextFormat(Qt.RichText)
        self.header_lbl.setWordWrap(True)
        root.addWidget(self.header_lbl)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 0, 4, 0)
        self.body_lay.setSpacing(12)
        scroll.setWidget(self.body)
        root.addWidget(scroll, 1)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        self.export_md_btn = QPushButton('Export Sanitized Report (.md)…')
        self.export_md_btn.setProperty('variant', 'primary')
        self.export_md_btn.clicked.connect(lambda: self._export('markdown'))
        self.export_json_btn = QPushButton('Export JSON…')
        self.export_json_btn.clicked.connect(lambda: self._export('json'))
        close_btn = QPushButton('Close')
        close_btn.clicked.connect(self.accept)
        footer.addWidget(self.export_md_btn)
        footer.addWidget(self.export_json_btn)
        footer.addStretch(1)
        footer.addWidget(close_btn)
        root.addLayout(footer)

        if initial_data:
            self._populate(initial_data)
        call_json(self, ['compat', 'detail', title_id, '--json'], self._on_detail)

    def _on_detail(self, obj, code):
        if isinstance(obj, dict) and not obj.get('error'):
            self.data = obj
            self._populate(obj)
        elif not self.data:
            self.header_lbl.setText('Compatibility details are unavailable.')

    def _clear_body(self):
        while self.body_lay.count():
            item = self.body_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _make_section_card(self, title, rows):
        card = QFrame()
        card.setProperty('card', True)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        t = QLabel(title.upper())
        t.setObjectName('SectionTitle')
        lay.addWidget(t)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        for i, (k, v) in enumerate(rows):
            kl = QLabel(f'<span style="color:{COLORS["text_secondary"]}">{html.escape(k)}</span>')
            kl.setTextFormat(Qt.RichText)
            vl = QLabel(v or '—')
            vl.setTextFormat(Qt.PlainText)
            vl.setWordWrap(True)
            grid.addWidget(kl, i, 0, Qt.AlignTop)
            grid.addWidget(vl, i, 1, Qt.AlignTop)
        lay.addLayout(grid)
        return card

    def _populate(self, d):
        self._clear_body()
        up_st = d.get('upstream_status', 'unknown')
        up_col = STATUS_COLOUR.get(up_st, COLORS['text_muted'])
        self.header_lbl.setText(
            f'<span style="font-size:19px; font-weight:700; color:{COLORS["text"]}">{html.escape(d.get("name", self.title_id))}</span><br>'
            f'<span style="font-family:Consolas,Menlo,monospace; font-size:12px; color:{COLORS["text_secondary"]}">{html.escape(d.get("id", self.title_id))}</span>'
            f' &nbsp; {_badge_html("UPSTREAM: " + up_st.upper(), up_col)}'
        )

        nx_rows = [(name, d.get(key, 'untested').replace('_', ' ').capitalize())
                   for name, key in (('Status', 'nxunbound_status'), ('Mali', 'mali_status'), ('Adreno', 'adreno_status'))]
        if d.get('has_nxunbound_verification'):
            nx_rows += [
                ('Tested Device', d.get('tested_device', '')),
                ('Tested GPU', d.get('tested_gpu', '')),
                ('Vulkan Driver', d.get('driver_version', '')),
                ('Game Version', d.get('game_version', '')),
                ('Runtime Version', d.get('runtime_version', '')),
                ('Resolution & FPS', d.get('tested_resolution_fps', '')),
                ('Notes', d.get('verification_notes', '')),
                ('Known issues', '\n'.join(d.get('known_issues', []))),
            ]
        self.body_lay.addWidget(self._make_section_card('NXUnbound verification', nx_rows))

        readme = d.get('upstream_readme') or {}
        runs = readme.get('tests', [])
        hardware = '\n\n'.join(' · '.join(v for v in (run['device'], run['gpu'], run['driver'], run['result']) if v)
                               for run in runs)
        def section(key):
            return '\n'.join(line.removeprefix('- ').replace('`', '') for line in readme.get(key, '').splitlines())
        up_rows = [
            ('Status', up_st.capitalize()),
            ('Adreno testing', d.get('upstream_adreno_status', 'unrecorded').capitalize()),
            ('Tested hardware and drivers', hardware or d.get('upstream_tested') or 'Unrecorded'),
            ('Game version', section('game_version') or ', '.join(r['game_version'] for r in runs)),
            ('Runtime version', d.get('upstream_tag', '')),
            ('Frame rate', section('frame_rate')),
            ('Profile driver preference', d.get('upstream_driver_preference', '')),
            ('Options', section('options')),
            ('Known issues', section('quirks')),
        ]
        self.body_lay.addWidget(self._make_section_card('Upstream · shirai91/nx2android', up_rows))

        rc = d.get('recommended_config') or {}
        if rc:
            rc_rows = [(key.replace('_', ' ').capitalize(), ('On' if v else 'Off') if isinstance(v, bool) else str(v))
                       for key, v in rc.items()]
            self.body_lay.addWidget(self._make_section_card('NXUnbound verified configuration', rc_rows))

        self.body_lay.addStretch(1)

    def _export(self, fmt):
        ext = 'md' if fmt == 'markdown' else 'json'
        default_name = f'nxunbound-compat-{self.title_id}.{ext}'
        out_path = QFileDialog.getSaveFileName(
            self,
            'Export Sanitized Compatibility Report',
            str(Path.home() / default_name),
            'Markdown (*.md)' if fmt == 'markdown' else 'JSON (*.json)',
        )[0]
        if not out_path:
            return
        def done(res, code):
            if code or not isinstance(res, dict) or res.get('error'):
                QMessageBox.warning(self, 'Export Failed', (res or {}).get('error', 'Could not export compatibility report.'))
            else:
                QMessageBox.information(
                    self,
                    'Report Exported',
                    f'Saved the compatibility report to:\n{out_path}',
                )
        call_json(self, ['compat', 'export', self.title_id, '--format', fmt, '--out', out_path, '--json'], done)


class UpdateDialog(QDialog):
    """Check for NXUnbound releases on the configured GitHub repository and inspect compat metadata."""
    metadata_updated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.release_info = None
        self.compat_version = ''
        self.setWindowTitle('NXUnbound — Check for Updates')
        self.resize(660, 540)
        self.setStyleSheet(f'QDialog {{ background-color: {COLORS["canvas"]}; }}')

        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(12)

        title = QLabel(f'<span style="font-size:18px; font-weight:700;">NXUnbound Updates</span>'
                       f' &nbsp; <span style="color:{COLORS["accent_soft"]}; font-size:12px;">Current: v{html.escape(__version__)}</span>')
        title.setTextFormat(Qt.RichText)
        v.addWidget(title)

        top = QHBoxLayout()
        top.setSpacing(10)
        self.channel = QComboBox()
        self.channel.addItem('Stable channel', 'stable')
        self.channel.addItem('Prerelease channel (RC / Beta)', 'prerelease')
        cfg = config.load()
        idx = self.channel.findData((cfg.get('update_channel') or 'stable').lower())
        if idx >= 0:
            self.channel.setCurrentIndex(idx)
        self.check_btn = QPushButton('Check Now')
        self.check_btn.setProperty('variant', 'primary')
        self.check_btn.clicked.connect(self.check_now)
        top.addWidget(QLabel('Channel'))
        top.addWidget(self.channel)
        top.addStretch(1)
        top.addWidget(self.check_btn)
        v.addLayout(top)

        self.status_card = QFrame()
        self.status_card.setProperty('card', True)
        sl = QVBoxLayout(self.status_card)
        sl.setContentsMargins(14, 12, 14, 12)
        self.status_lbl = QLabel('Checking release status…')
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setTextFormat(Qt.RichText)
        sl.addWidget(self.status_lbl)
        v.addWidget(self.status_card)

        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setFont(QFont('Consolas' if Path('C:/Windows').exists() else 'Menlo', 9))
        self.notes.setPlaceholderText('Release notes and upgrade instructions will appear here…')
        v.addWidget(self.notes, 1)

        self.compat_lbl = QLabel(f'<span style="color:{COLORS["text_secondary"]}">Compatibility DB: loading…</span>')
        self.compat_lbl.setTextFormat(Qt.RichText)
        self.compat_lbl.setWordWrap(True)
        meta_row = QHBoxLayout()
        meta_row.addWidget(self.compat_lbl, 1)
        self.compat_btn = QPushButton('Update Compatibility Data')
        self.compat_btn.setEnabled(False)
        self.compat_btn.clicked.connect(self.update_compat)
        meta_row.addWidget(self.compat_btn)
        v.addLayout(meta_row)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.dl_btn = QPushButton('Download Verified Release…')
        self.dl_btn.setProperty('variant', 'primary')
        self.dl_btn.setEnabled(False)
        self.dl_btn.clicked.connect(self.download_release)
        self.open_page_btn = QPushButton('Open Release Page')
        self.open_page_btn.setEnabled(False)
        self.open_page_btn.clicked.connect(self.open_release_page)
        close_btn = QPushButton('Close')
        close_btn.clicked.connect(self.accept)
        btns.addWidget(self.dl_btn)
        btns.addWidget(self.open_page_btn)
        btns.addStretch(1)
        btns.addWidget(close_btn)
        v.addLayout(btns)

        self._load_compat_meta()
        self.channel.currentIndexChanged.connect(lambda _: self.check_now())
        self.check_now()

    def _load_compat_meta(self):
        def got(obj, code):
            if isinstance(obj, dict):
                self.compat_version = obj.get('database_version') or ''
                self.compat_lbl.setText(
                    f'<span style="color:{COLORS["text_secondary"]}">Compatibility data '
                    f'<b>{html.escape(self.compat_version or "unavailable")}</b> · Schema {obj.get("schema_version", 1)}</span>'
                )
                self._update_compat_button()
        call_json(self, ['compat', 'list', '--json'], got)

    def check_now(self):
        self.check_btn.setEnabled(False)
        self.channel.setEnabled(False)
        self.dl_btn.setEnabled(False)
        self.open_page_btn.setEnabled(False)
        self.compat_btn.setEnabled(False)
        self.notes.clear()
        self.status_lbl.setText(f'<span style="color:{COLORS["accent_soft"]}">Checking configured GitHub Releases endpoint…</span>')
        chan = self.channel.currentData() or 'stable'
        call_json(self, ['update', 'check', '--channel', chan, '--json'], self._on_check)

    def _on_check(self, res, code):
        self.check_btn.setEnabled(True)
        self.channel.setEnabled(True)
        self.release_info = res if isinstance(res, dict) else {}
        self._update_compat_button()
        if not self.release_info:
            self.status_lbl.setText(f'<span style="color:{COLORS["error"]}">Update check failed.</span>')
            return
        if self.release_info.get('error'):
            self.status_lbl.setText(f'<span style="color:{COLORS["error"]}">Could not reach update endpoint: {html.escape(self.release_info["error"])}</span>')
            return
        if not self.release_info.get('configured', True):
            self.status_lbl.setText(f'<span style="color:{COLORS["warn"]}">{html.escape(self.release_info.get("message", ""))}</span>')
            self.notes.setPlainText(
                'Update channel: ' + self.release_info.get('channel', 'stable') + '\n'
                'Once NXUnbound is published to GitHub, set "Update repository" in Setup & Tools (e.g. your-org/NXUnbound).\n\n'
                'Your user data (config.json, signing-key.json, toolchains, and device saves) is always stored outside the app folder and preserved across updates.'
            )
            return
        if self.release_info.get('update_available'):
            latest = self.release_info.get('latest_version', '')
            self.status_lbl.setText(
                f'<span style="color:{COLORS["ok"]}; font-weight:700;">New release available: v{html.escape(latest)}</span>'
                f' <span style="color:{COLORS["text_secondary"]}">({html.escape(self.release_info.get("repo", ""))})</span>'
            )
            self.dl_btn.setEnabled(bool(self.release_info.get('asset')))
            if not self.release_info.get('asset'):
                self.status_lbl.setText(self.status_lbl.text() + '<br>A verified archive for this platform is unavailable.')
            self.open_page_btn.setEnabled(bool(self.release_info.get('html_url')))
        else:
            msg = self.release_info.get('message') or f'You are up to date (v{__version__}).'
            self.status_lbl.setText(f'<span style="color:{COLORS["ok"]}">{html.escape(msg)}</span>')
            self.open_page_btn.setEnabled(bool(self.release_info.get('html_url')))

        body = self.release_info.get('changelog') or ''
        instr = self.release_info.get('upgrade_instructions') or ''
        self.notes.setPlainText((body + '\n\n---\n' + instr).strip() if body else instr)

    def open_release_page(self):
        url = (self.release_info or {}).get('html_url')
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def download_release(self):
        asset = (self.release_info or {}).get('asset')
        if not asset or not asset.get('url'):
            return
        dest = QFileDialog.getExistingDirectory(self, 'Choose folder to download NXUnbound release', str(Path.home()))
        if not dest:
            return
        self.dl_btn.setEnabled(False)
        self.check_btn.setEnabled(False)
        self.channel.setEnabled(False)
        self.compat_btn.setEnabled(False)
        self.status_lbl.setText(f'<span style="color:{COLORS["accent_soft"]}">Downloading {html.escape(asset["name"])}…</span>')
        def done(res, code):
            self.dl_btn.setEnabled(True)
            self.check_btn.setEnabled(True)
            self.channel.setEnabled(True)
            self._update_compat_button()
            if code or not isinstance(res, dict) or res.get('error'):
                QMessageBox.warning(self, 'Download Failed', (res or {}).get('error', 'Download failed.'))
            else:
                self.status_lbl.setText(f'<span style="color:{COLORS["ok"]}">SHA-256 verified · {html.escape(res["file"])}</span>')
                QDesktopServices.openUrl(QUrl.fromLocalFile(dest))
        call_json(self, ['update', 'download', asset['url'], dest, '--sha256', asset['sha256'], '--json'], done)

    def _update_compat_button(self):
        asset = (self.release_info or {}).get('compat_asset')
        current = compat.database_version_key(self.compat_version) if self.compat_version not in ('', 'empty') else ()
        self.compat_btn.setEnabled(bool(asset and current < compat.database_version_key(asset['database_version'])))

    def update_compat(self):
        asset = (self.release_info or {}).get('compat_asset')
        if not asset:
            return
        self.compat_btn.setEnabled(False)
        self.check_btn.setEnabled(False)
        self.channel.setEnabled(False)
        self.dl_btn.setEnabled(False)
        def done(res, code):
            self.check_btn.setEnabled(True)
            self.channel.setEnabled(True)
            self.dl_btn.setEnabled(bool(self.release_info.get('update_available') and self.release_info.get('asset')))
            if code or not isinstance(res, dict) or res.get('error'):
                QMessageBox.warning(self, 'Compatibility Update Failed', (res or {}).get('error', 'Compatibility update failed.'))
                self._update_compat_button()
                return
            self.compat_version = res['database_version']
            self._load_compat_meta()
            self.metadata_updated.emit()
        call_json(self, ['compat', 'update', '--url', asset['url'], '--sha256', asset['sha256'],
                         '--version', asset['database_version'], '--json'], done)
