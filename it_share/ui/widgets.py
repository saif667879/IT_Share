"""Custom PySide6 widgets: High-contrast QR Code card and Drag & Drop file zone."""

from __future__ import annotations

import io
from pathlib import Path

import qrcode
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent, QImage, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget


def generate_qr_pixmap(data: str, size: int = 210) -> QPixmap:
    """Render a crisp, high-contrast black-on-white QR code QPixmap."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#000000", back_color="#FFFFFF").convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    qimg = QImage.fromData(buf.getvalue(), "PNG")
    return QPixmap.fromImage(qimg).scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )


class QrCodeWidget(QFrame):
    """Always-white high-contrast QR code container for effortless phone scanning."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("QrCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._label = QLabel(self)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._label)

    def set_url(self, url: str) -> None:
        self._label.setPixmap(generate_qr_pixmap(url, size=210))


class DropZoneWidget(QFrame):
    """Drag-and-drop file/folder zone with a 1-click browse button."""

    files_dropped = Signal(list)
    browse_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setProperty("dragActive", False)
        self.setMinimumHeight(156)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._title = QLabel("اسحب الملفات وأفلتها هنا لإرسالها للهاتف فوراً", self)
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title.setWordWrap(True)
        self._title.setProperty("class", "SectionTitle")

        self._subtitle = QLabel("يدعم الملفات المفردة، المجموعات الكبيرة، الصور، الفيديوهات، وملفات PDF بجودة أصلية", self)
        self._subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle.setWordWrap(True)
        self._subtitle.setProperty("class", "Muted")

        self._btn = QPushButton("إضافة ملفات للإرسال", self)
        self._btn.setProperty("class", "Primary")
        self._btn.setMinimumHeight(38)
        self._btn.setMinimumWidth(180)
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.clicked.connect(self.browse_clicked.emit)

        layout.addWidget(self._title)
        layout.addWidget(self._subtitle)
        layout.addSpacing(6)
        layout.addWidget(self._btn, alignment=Qt.AlignmentFlag.AlignCenter)

    def _set_drag_active(self, active: bool) -> None:
        self.setProperty("dragActive", active)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._set_drag_active(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._set_drag_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._set_drag_active(False)
        paths: list[str] = []
        for url in event.mimeData().urls():
            if not url.isLocalFile():
                continue
            p = Path(url.toLocalFile())
            if p.is_file():
                paths.append(str(p))
            elif p.is_dir():
                for child in sorted(p.rglob("*")):
                    if child.is_file():
                        paths.append(str(child))
        if paths:
            self.files_dropped.emit(paths)
        event.acceptProposedAction()
