"""Draw the sidebar icons: gui/qt/qml/images/nav/<page>.png.

The shapes below are SVG (24 x 24 lines). They are stored as PNG because the
installed program leaves out Qt's SVG support. Run after changing a shape:
    python tools/make_nav_icons.py
"""

import os
import sys

FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui", "qt", "qml", "images", "nav")
SIZE = 96
ICONS = {
    # gauge
    "dashboard": '<path d="M4.2 18.5a9 9 0 1 1 15.6 0"/><path d="M12 14.5l4-5"/><circle cx="12" cy="14.8" r="1.6"/><path d="M6.8 13.5h.9M12 7.3v.9"/>',
    # chat bubble with sound waves
    "chat": '<path d="M5.5 4h13A2.5 2.5 0 0 1 21 6.5v7a2.5 2.5 0 0 1-2.5 2.5H12l-4.5 4v-4h-2A2.5 2.5 0 0 1 3 13.5v-7A2.5 2.5 0 0 1 5.5 4z"/><path d="M8 9v2M12 7.5v5M16 9v2"/>',
    # processor
    "optimizer": '<rect x="6" y="6" width="12" height="12" rx="2.2"/><rect x="9.8" y="9.8" width="4.4" height="4.4" rx=".8"/><path d="M9.5 3v3M14.5 3v3M9.5 18v3M14.5 18v3M3 9.5h3M3 14.5h3M18 9.5h3M18 14.5h3"/>',
    # wrench
    "windowstools": '<path d="M14.8 6.2a4.6 4.6 0 0 1 5.6-1.1l-2.9 2.9.5 2 2 .5 2.4-2.4a4.6 4.6 0 0 1-6.4 5.2l-7.3 7.3a2.2 2.2 0 0 1-3.1-3.1l7.3-7.3a4.6 4.6 0 0 1 1.9-4z" transform="translate(-1 0)"/>',
    # phone with a microphone
    "mobilemic": '<path d="M12 21H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v3"/><path d="M9.2 5.8h2.6"/><rect x="15.4" y="11" width="3.6" height="6" rx="1.8"/><path d="M13 15.2a4.2 4.2 0 0 0 8.4 0M17.2 19.4V21.4"/>',
    # monitor with an arrow
    "screenshare": '<rect x="3" y="4" width="18" height="12.5" rx="2.2"/><path d="M8.5 20.5h7M12 16.5v4M12 13V7.6M9.4 10L12 7.4l2.6 2.6"/>',
    # microphone
    "voicemic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M8.5 21h7"/>',
    # sparkles
    "assistant": '<path d="M10.5 4.5l1.7 4.8 4.8 1.7-4.8 1.7-1.7 4.8-1.7-4.8L4 11l4.8-1.7z"/><path d="M18 14.5l.9 2.6 2.6.9-2.6.9L18 21.5l-.9-2.6-2.6-.9 2.6-.9zM18.5 3v3.4M16.8 4.7h3.4"/>',
    # bell
    "reminders": '<path d="M6 10a6 6 0 0 1 12 0c0 5 2 6.5 2 6.5H4S6 15 6 10z"/><path d="M10 20a2.2 2.2 0 0 0 4 0M12 4V2.6"/>',
    # calculator
    "calculator": '<rect x="5" y="3" width="14" height="18" rx="2.4"/><path d="M8.5 7h7v2.6h-7z"/><path d="M8.7 13.4h.1M12 13.4h.1M15.3 13.4h.1M8.7 17h.1M12 17h.1M15.3 17h.1"/>',
    # lightning
    "shortcuts": '<path d="M13 2.8L4.8 13.6H11l-1 7.6 8.2-10.8H12z"/>',
    # sliders
    "settings": '<path d="M4 7h7M17 7h3M4 17h3M13 17h7"/><circle cx="14" cy="7" r="2.6"/><circle cx="10" cy="17" r="2.6"/>',
    # heart
    "donate": '<path d="M12 20s-8-4.9-8-10.6A4.4 4.4 0 0 1 12 7a4.4 4.4 0 0 1 8 2.4C20 15.1 12 20 12 20z"/>',
    # panel with an arrow, for folding the sidebar
    "fold": '<rect x="3" y="4" width="18" height="16" rx="2.4"/><path d="M9 4v16M16.5 9.4L13.9 12l2.6 2.6"/>',
    "unfold": '<rect x="3" y="4" width="18" height="16" rx="2.4"/><path d="M9 4v16M13.9 9.4l2.6 2.6-2.6 2.6"/>',
}


def svg(shapes, color="#FFFFFF"):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="%s" stroke-width="1.8" '
            'stroke-linecap="round" stroke-linejoin="round">%s</svg>' % (color, shapes))


def main():
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QGuiApplication(sys.argv[:1])  # noqa: F841 - painting needs it
    os.makedirs(FOLDER, exist_ok=True)
    for name, shapes in ICONS.items():
        color = "#F0A45D" if name == "donate" else "#FFFFFF"
        image = QImage(SIZE, SIZE, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        renderer = QSvgRenderer(QByteArray(svg(shapes, color).encode()))
        if not renderer.isValid():
            raise SystemExit(f"Invalid shape: {name}")
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        renderer.render(painter, QRectF(0, 0, SIZE, SIZE))
        painter.end()
        if not image.save(os.path.join(FOLDER, name + ".png")):
            raise SystemExit(f"Could not write {name}")
    print(f"{len(ICONS)} icons in {FOLDER}")


if __name__ == "__main__":
    main()
