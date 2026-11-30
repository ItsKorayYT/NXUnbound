# SPDX-License-Identifier: GPL-3.0-only
# Render NXUnbound raster branding assets from SVG masters:
#   - gui/icon.png (256 px window icon)
#   - packaging/nxunbound.ico & packaging/nx2android.ico (16-256 px Windows icon)
#   - docs/brand/mark-512.png, android-icon-512.png, android-icon-fg.png, android-icon-bg.png
#   - docs/brand/banner-hero.png (1280x360), docs/brand/social-preview.png (1280x640)
# Needs PySide6 (QtGui + qsvg plugin) and Pillow.
import io, os, re, sys
from pathlib import Path
from PIL import Image

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
if os.name == 'nt' and Path(r'C:\Windows\Fonts').is_dir():
    os.environ.setdefault('QT_QPA_FONTDIR', r'C:\Windows\Fonts')

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QImage, QImageReader, QPainter, Qt

try:
    from PySide6.QtSvg import QSvgRenderer
except ImportError:
    QSvgRenderer = None

ROOT = Path(__file__).resolve().parent.parent
app = QGuiApplication(sys.argv)
if os.name == 'nt':
    for fn in ('segoeui.ttf', 'segoeuib.ttf', 'seguisb.ttf', 'arial.ttf', 'arialbd.ttf'):
        fp = Path(r'C:\Windows\Fonts') / fn
        if fp.is_file():
            QFontDatabase.addApplicationFont(str(fp))
    app.setFont(QFont('Segoe UI', 10))


def _svg_bytes_for_qt(svg_path):
    raw = Path(svg_path).read_text(encoding='utf-8')
    if os.name == 'nt':
        # QtSvg resolves a single family name rather than a CSS fallback list
        raw = re.sub(r'font-family="[^"]*"', 'font-family="Segoe UI"', raw)
    return QByteArray(raw.encode('utf-8'))


def render(svg_path, w, h=None):
    h = h or w
    data = _svg_bytes_for_qt(svg_path)
    if QSvgRenderer is not None:
        svg = QSvgRenderer(data)
        if not svg.isValid():
            raise RuntimeError(f'Invalid SVG: {svg_path}')
        img = QImage(w, h, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        svg.render(p)
        p.end()
    else:
        src = QBuffer()
        src.setData(data)
        src.open(QIODevice.ReadOnly)
        reader = QImageReader(src, b'svg')
        reader.setScaledSize(QSize(w, h))
        img = reader.read()
        if img.isNull():
            raise RuntimeError(f'Could not render SVG via QImageReader: {svg_path} ({reader.errorString()})')
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, 'PNG')
    return Image.open(io.BytesIO(bytes(buf.data()))).convert('RGBA')


def main():
    brand = ROOT / 'docs/brand'
    mark_svg = brand / 'mark.svg'
    icon_256 = render(mark_svg, 256)
    icon_512 = render(mark_svg, 512)
    icon_256.save(ROOT / 'gui/icon.png')
    ico_sizes = [(s, s) for s in (16, 24, 32, 48, 64, 128, 256)]
    icon_256.save(ROOT / 'packaging/nxunbound.ico', sizes=ico_sizes)
    icon_256.save(ROOT / 'packaging/nx2android.ico', sizes=ico_sizes)
    icon_512.save(brand / 'mark-512.png')
    icon_512.save(brand / 'android-icon-512.png')

    if (brand / 'android-icon-fg.svg').is_file():
        render(brand / 'android-icon-fg.svg', 432).save(brand / 'android-icon-fg.png')
    if (brand / 'android-icon-bg.svg').is_file():
        render(brand / 'android-icon-bg.svg', 432).save(brand / 'android-icon-bg.png')
    if (brand / 'banner-hero.svg').is_file():
        render(brand / 'banner-hero.svg', 1280, 360).save(brand / 'banner-hero.png')
    if (brand / 'social-preview.svg').is_file():
        render(brand / 'social-preview.svg', 1280, 640).save(brand / 'social-preview.png')

    print('Rendered NXUnbound icons and banners cleanly.')


if __name__ == '__main__':
    main()
