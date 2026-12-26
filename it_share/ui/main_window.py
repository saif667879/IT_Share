"""Main Arabic RTL PySide6 desktop window for IT Share."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices, QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from it_share.config import APP_NAME, COPYRIGHT_TEXT, get_assets_dir
from it_share.server.network import check_windows_firewall_status, open_windows_firewall_port
from it_share.server.runner import ServerRunner
from it_share.server.state import AppState
from it_share.ui.theme import build_stylesheet, detect_system_dark_mode
from it_share.ui.widgets import DropZoneWidget, QrCodeWidget


class _EventBridge(QObject):
    """Thread-safe bridge delivering AppState callbacks onto the Qt main thread."""

    server_event = Signal(str, dict)


def _open_path_in_os(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class MainWindow(QMainWindow):
    def __init__(self, state: AppState, runner: ServerRunner) -> None:
        super().__init__()
        self.state = state
        self.runner = runner
        self._dark_mode = detect_system_dark_mode()
        self._bridge = _EventBridge(self)
        self._bridge.server_event.connect(self._handle_server_event)
        self.state.add_ui_listener(lambda ev, payload: self._bridge.server_event.emit(ev, payload))

        self.setWindowTitle(f"{APP_NAME} — نقل الملفات عبر Wi-Fi")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.resize(1020, 720)
        self.setMinimumSize(860, 620)

        icon_path = get_assets_dir() / "icon.ico"
        if not icon_path.is_file():
            icon_path = get_assets_dir() / "icon.png"
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._build_ui()
        self._apply_theme()
        self._refresh_connection_display()
        self._refresh_firewall_banner()

    # ── UI Construction ─────────────────────────────────────────────────
    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("CentralRoot")
        self.setCentralWidget(root)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 14, 18, 12)
        outer.setSpacing(14)

        # Top header bar (Icon + IT Share vertically centered on one clean line)
        header = QHBoxLayout()
        header.setSpacing(10)

        brand_icon_lbl = QLabel(self)
        brand_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        png_path = get_assets_dir() / "icon.png"
        if png_path.is_file():
            brand_icon_lbl.setPixmap(QIcon(str(png_path)).pixmap(36, 36))

        title_lbl = QLabel(APP_NAME, self)
        title_lbl.setProperty("class", "Title")
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self._clients_badge = QLabel("الهواتف المتصلة: 0", self)
        self._clients_badge.setProperty("class", "Badge")

        self._theme_btn = QPushButton("الوضع الداكن", self)
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.clicked.connect(self._toggle_theme)

        header.addWidget(brand_icon_lbl, alignment=Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(title_lbl, alignment=Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        header.addWidget(self._clients_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self._theme_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(header)

        # Red Server Error Banner (shown only if local server fails to start / listen)
        self._error_banner = QFrame(self)
        self._error_banner.setObjectName("ErrorBanner")
        err_layout = QHBoxLayout(self._error_banner)
        err_layout.setContentsMargins(14, 10, 14, 10)
        err_layout.setSpacing(10)

        self._error_label = QLabel("", self)
        self._error_label.setProperty("class", "ErrorBannerText")
        self._error_label.setWordWrap(True)

        self._retry_server_btn = QPushButton("إعادة تشغيل الخادم", self)
        self._retry_server_btn.setProperty("class", "Danger")
        self._retry_server_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry_server_btn.clicked.connect(self._retry_server_start)

        err_layout.addWidget(self._error_label, stretch=1)
        err_layout.addWidget(self._retry_server_btn)
        self._error_banner.setVisible(False)
        outer.addWidget(self._error_banner)

        # Main two-column split (in RTL: first widget appears on the right)
        body = QHBoxLayout()
        body.setSpacing(16)
        outer.addLayout(body, stretch=1)

        # Right Column: QR Code, LAN URL, PIN Toggle, Destination Folder, Firewall Helper
        right_col = QVBoxLayout()
        right_col.setSpacing(12)
        body.addLayout(right_col, stretch=4)

        qr_panel = QFrame(self)
        qr_panel.setProperty("class", "Card")
        qr_layout = QVBoxLayout(qr_panel)
        qr_layout.setContentsMargins(16, 16, 16, 16)
        qr_layout.setSpacing(10)

        qr_title = QLabel("امسح رمز QR من كاميرا الهاتف", self)
        qr_title.setProperty("class", "SectionTitle")
        qr_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._qr_widget = QrCodeWidget(self)

        self._url_label = QLabel("", self)
        self._url_label.setProperty("class", "UrlLabel")
        self._url_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._url_label.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

        url_btns = QHBoxLayout()
        copy_url_btn = QPushButton("نسخ الرابط", self)
        copy_url_btn.clicked.connect(self._copy_url)
        open_browser_btn = QPushButton("فتح بالمتصفح", self)
        open_browser_btn.clicked.connect(self._open_url_in_browser)
        refresh_ip_btn = QPushButton("تحديث IP", self)
        refresh_ip_btn.clicked.connect(self._refresh_ip)
        url_btns.addWidget(copy_url_btn)
        url_btns.addWidget(open_browser_btn)
        url_btns.addWidget(refresh_ip_btn)

        qr_layout.addWidget(qr_title)
        qr_layout.addWidget(self._qr_widget, alignment=Qt.AlignmentFlag.AlignCenter)
        qr_layout.addWidget(self._url_label)
        qr_layout.addLayout(url_btns)
        right_col.addWidget(qr_panel)

        # Optional 4-Digit PIN Card
        pin_card = QFrame(self)
        pin_card.setProperty("class", "Card")
        pin_layout = QVBoxLayout(pin_card)
        pin_layout.setContentsMargins(14, 12, 14, 12)
        pin_layout.setSpacing(8)

        self._pin_checkbox = QCheckBox("حماية الاتصال برمز PIN (4 أرقام)", self)
        self._pin_checkbox.setChecked(self.state.pin_enabled)
        self._pin_checkbox.toggled.connect(self._on_pin_toggled)

        pin_row = QHBoxLayout()
        self._pin_value_lbl = QLabel(self.state.pin_code, self)
        self._pin_value_lbl.setProperty("class", "PinCode")
        self._pin_value_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._regen_pin_btn = QPushButton("رمز جديد", self)
        self._regen_pin_btn.clicked.connect(self._on_regen_pin)
        pin_row.addWidget(self._pin_value_lbl)
        pin_row.addWidget(self._regen_pin_btn)
        pin_row.addStretch(1)

        self._pin_row_widget = QWidget(self)
        self._pin_row_widget.setLayout(pin_row)
        self._pin_row_widget.setVisible(self.state.pin_enabled)

        pin_layout.addWidget(self._pin_checkbox)
        pin_layout.addWidget(self._pin_row_widget)
        right_col.addWidget(pin_card)

        # Destination Folder Card
        folder_card = QFrame(self)
        folder_card.setProperty("class", "Card")
        folder_layout = QVBoxLayout(folder_card)
        folder_layout.setContentsMargins(14, 12, 14, 12)
        folder_layout.setSpacing(8)

        folder_title = QLabel("مجلد حفظ الملفات المستلمة", self)
        folder_title.setProperty("class", "SectionTitle")

        self._folder_path_lbl = QLabel(str(self.state.download_dir), self)
        self._folder_path_lbl.setProperty("class", "Muted")
        self._folder_path_lbl.setWordWrap(True)
        self._folder_path_lbl.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

        folder_btns = QHBoxLayout()
        open_folder_btn = QPushButton("فتح المجلد", self)
        open_folder_btn.setProperty("class", "Primary")
        open_folder_btn.clicked.connect(self._open_download_dir)
        change_folder_btn = QPushButton("تغيير المجلد", self)
        change_folder_btn.clicked.connect(self._change_download_dir)
        folder_btns.addWidget(open_folder_btn)
        folder_btns.addWidget(change_folder_btn)

        folder_layout.addWidget(folder_title)
        folder_layout.addWidget(self._folder_path_lbl)
        folder_layout.addLayout(folder_btns)
        right_col.addWidget(folder_card)

        # Windows Firewall Helper Card
        self._fw_card = QFrame(self)
        self._fw_card.setProperty("class", "Card")
        fw_layout = QVBoxLayout(self._fw_card)
        fw_layout.setContentsMargins(14, 10, 14, 10)
        fw_layout.setSpacing(6)

        self._fw_label = QLabel("", self)
        self._fw_label.setProperty("class", "Muted")
        self._fw_label.setWordWrap(True)

        self._fw_btn = QPushButton("السماح عبر جدار حماية Windows", self)
        self._fw_btn.clicked.connect(self._allow_firewall_port)
        self._fw_btn.setVisible(False)

        fw_layout.addWidget(self._fw_label)
        fw_layout.addWidget(self._fw_btn)
        right_col.addWidget(self._fw_card)
        right_col.addStretch(1)

        # Left Column: Tabs (PC -> Phone, Phone -> PC) + Instant Clipboard
        left_col = QVBoxLayout()
        left_col.setSpacing(12)
        body.addLayout(left_col, stretch=6)

        self._tabs = QTabWidget(self)
        left_col.addWidget(self._tabs, stretch=3)

        # Tab 1: PC -> Phone
        send_tab = QWidget(self)
        send_layout = QVBoxLayout(send_tab)
        send_layout.setContentsMargins(14, 14, 14, 14)
        send_layout.setSpacing(10)

        self._drop_zone = DropZoneWidget(self)
        self._drop_zone.files_dropped.connect(self._add_shared_paths)
        self._drop_zone.browse_clicked.connect(self._browse_shared_files)

        shared_header = QHBoxLayout()
        self._shared_count_lbl = QLabel("الملفات الجاهزة للتحميل على الهاتف (0)", self)
        self._shared_count_lbl.setProperty("class", "SectionTitle")
        remove_sel_btn = QPushButton("حذف المحدد", self)
        remove_sel_btn.clicked.connect(self._remove_selected_shared)
        clear_shared_btn = QPushButton("مسح الكل", self)
        clear_shared_btn.setProperty("class", "Danger")
        clear_shared_btn.clicked.connect(self.state.clear_shared_files)
        shared_header.addWidget(self._shared_count_lbl)
        shared_header.addStretch(1)
        shared_header.addWidget(remove_sel_btn)
        shared_header.addWidget(clear_shared_btn)

        self._shared_list = QListWidget(self)
        self._shared_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)

        send_layout.addWidget(self._drop_zone)
        send_layout.addLayout(shared_header)
        send_layout.addWidget(self._shared_list, stretch=1)
        self._tabs.addTab(send_tab, "إرسال للهاتف (PC → Phone)")

        # Tab 2: Phone -> PC Received Files
        recv_tab = QWidget(self)
        recv_layout = QVBoxLayout(recv_tab)
        recv_layout.setContentsMargins(14, 14, 14, 14)
        recv_layout.setSpacing(10)

        recv_header = QHBoxLayout()
        self._recv_count_lbl = QLabel("الملفات المستلمة من الهاتف (0)", self)
        self._recv_count_lbl.setProperty("class", "SectionTitle")
        open_recv_btn = QPushButton("فتح الملف المحدد", self)
        open_recv_btn.clicked.connect(self._open_selected_received)
        recv_header.addWidget(self._recv_count_lbl)
        recv_header.addStretch(1)
        recv_header.addWidget(open_recv_btn)

        self._received_list = QListWidget(self)
        self._received_list.itemDoubleClicked.connect(lambda _: self._open_selected_received())

        recv_layout.addLayout(recv_header)
        recv_layout.addWidget(self._received_list, stretch=1)
        self._tabs.addTab(recv_tab, "المستلمة من الهاتف (Phone → PC)")

        # Instant Clipboard Card
        clip_card = QFrame(self)
        clip_card.setProperty("class", "Card")
        clip_layout = QVBoxLayout(clip_card)
        clip_layout.setContentsMargins(14, 12, 14, 12)
        clip_layout.setSpacing(8)

        clip_header = QHBoxLayout()
        clip_title = QLabel("مشاركة نص أو رابط (الحافظة الفورية)", self)
        clip_title.setProperty("class", "SectionTitle")
        self._clip_status = QLabel("", self)
        self._clip_status.setProperty("class", "Muted")
        clip_header.addWidget(clip_title)
        clip_header.addStretch(1)
        clip_header.addWidget(self._clip_status)

        self._clip_edit = QPlainTextEdit(self)
        self._clip_edit.setPlaceholderText("الصق هنا أي رابط أو نص لإرساله إلى الهاتف فوراً...")
        self._clip_edit.setFixedHeight(78)

        clip_btns = QHBoxLayout()
        send_clip_btn = QPushButton("إرسال للهاتف", self)
        send_clip_btn.setProperty("class", "Primary")
        send_clip_btn.clicked.connect(self._send_clipboard)
        copy_clip_btn = QPushButton("نسخ النص", self)
        copy_clip_btn.clicked.connect(self._copy_clipboard)
        clip_btns.addWidget(send_clip_btn)
        clip_btns.addWidget(copy_clip_btn)
        clip_btns.addStretch(1)

        clip_layout.addLayout(clip_header)
        clip_layout.addWidget(self._clip_edit)
        clip_layout.addLayout(clip_btns)
        left_col.addWidget(clip_card, stretch=1)

        # Copyright footer
        footer = QLabel(COPYRIGHT_TEXT, self)
        footer.setProperty("class", "Muted")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        footer.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        outer.addWidget(footer)

    # ── Theme & Visual Updates ──────────────────────────────────────────
    def _apply_theme(self) -> None:
        self.setStyleSheet(build_stylesheet(self._dark_mode))
        self._theme_btn.setText("الوضع الفاتح" if self._dark_mode else "الوضع الداكن")

    def _toggle_theme(self) -> None:
        self._dark_mode = not self._dark_mode
        self._apply_theme()

    def _refresh_connection_display(self) -> None:
        listening = self.runner.verify_listening()
        if listening:
            url = self.runner.url
            self._url_label.setText(url)
            self._qr_widget.set_url(url)
            self._qr_widget.setVisible(True)
            self._error_banner.setVisible(False)
        else:
            err_detail = self.runner.last_error or "الخادم المحلي لا يستجيب حالياً."
            self._url_label.setText("الخادم غير متصل")
            self._qr_widget.setVisible(False)
            self._error_label.setText(f"تعذر تشغيل الخادم المحلي: {err_detail}")
            self._error_banner.setVisible(True)

    def _retry_server_start(self) -> None:
        self.runner.stop()
        self.runner.start(raise_on_error=False)
        self._refresh_connection_display()
        self._refresh_firewall_banner()
        if self.runner.is_running:
            self.statusBar().showMessage(f"تم تشغيل الخادم بنجاح: {self.runner.url}", 3000)

    def _refresh_firewall_banner(self) -> None:
        status = check_windows_firewall_status(self.runner.port)
        self._fw_label.setText(status.message_ar)
        self._fw_btn.setVisible(status.is_windows and status.firewall_enabled and not status.rule_present)

    # ── Actions ─────────────────────────────────────────────────────────
    def _copy_url(self) -> None:
        QGuiApplication.clipboard().setText(self.runner.url)
        self.statusBar().showMessage("تم نسخ الرابط المحلي إلى الحافظة", 2500)

    def _open_url_in_browser(self) -> None:
        QDesktopServices.openUrl(QUrl(self.runner.url))

    def _refresh_ip(self) -> None:
        self.runner.refresh_lan_ip()
        self._refresh_connection_display()
        self.statusBar().showMessage(f"تم تحديث عنوان الشبكة: {self.runner.url}", 2500)

    def _on_pin_toggled(self, checked: bool) -> None:
        enabled, pin = self.state.set_pin_enabled(checked)
        self._pin_value_lbl.setText(pin)
        self._pin_row_widget.setVisible(enabled)

    def _on_regen_pin(self) -> None:
        pin = self.state.regenerate_pin()
        self._pin_value_lbl.setText(pin)

    def _open_download_dir(self) -> None:
        _open_path_in_os(self.state.download_dir)

    def _change_download_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "اختر مجلد حفظ الملفات المستلمة",
            str(self.state.download_dir),
        )
        if chosen:
            new_dir = self.state.set_download_dir(Path(chosen))
            self._folder_path_lbl.setText(str(new_dir))

    def _allow_firewall_port(self) -> None:
        ok = open_windows_firewall_port(self.runner.port)
        if ok:
            self._refresh_firewall_banner()
            self.statusBar().showMessage("تم طلب إضافة قاعدة جدار الحماية بنجاح", 3000)
        else:
            QMessageBox.information(
                self,
                APP_NAME,
                f"لم يتم إضافة القاعدة تلقائياً. يمكنك السماح للمنفذ {self.runner.port} يدوياً من إعدادات جدار حماية Windows.",
            )

    def _browse_shared_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "اختر الملفات لإرسالها للهاتف")
        if paths:
            self._add_shared_paths(paths)

    def _add_shared_paths(self, paths: list[str]) -> None:
        added = self.state.add_shared_files([Path(p) for p in paths])
        if added:
            self.statusBar().showMessage(f"تمت إضافة {len(added)} ملف للإرسال إلى الهاتف", 2500)

    def _remove_selected_shared(self) -> None:
        for item in self._shared_list.selectedItems():
            file_id = item.data(Qt.ItemDataRole.UserRole)
            if file_id:
                self.state.remove_shared_file(str(file_id))

    def _open_selected_received(self) -> None:
        item = self._received_list.currentItem()
        if item is None:
            return
        file_path = item.data(Qt.ItemDataRole.UserRole)
        if file_path and Path(file_path).exists():
            _open_path_in_os(Path(file_path))

    def _send_clipboard(self) -> None:
        text = self._clip_edit.toPlainText()
        self.state.set_clipboard(text, source="pc")
        self._clip_status.setText("تم الإرسال للهاتف ✓")

    def _copy_clipboard(self) -> None:
        text = self._clip_edit.toPlainText()
        if text:
            QGuiApplication.clipboard().setText(text)
            self._clip_status.setText("تم النسخ ✓")

    # ── Live Server Event Handler (Qt Main Thread) ──────────────────────
    def _handle_server_event(self, event: str, payload: dict[str, Any]) -> None:
        if event == "shared_updated":
            self._render_shared_list(payload.get("files") or [])
        elif event == "received_file":
            f = payload.get("file") or {}
            self._prepend_received_item(f)
            self.statusBar().showMessage(f"وصل ملف جديد من الهاتف: {f.get('name', '')}", 3500)
        elif event == "clipboard_updated":
            text = str(payload.get("text", ""))
            source = payload.get("source", "")
            if self._clip_edit.toPlainText() != text:
                self._clip_edit.setPlainText(text)
            if source == "phone":
                self._clip_status.setText("وصل نص جديد من الهاتف")
        elif event == "clients_changed":
            count = int(payload.get("count", 0))
            self._clients_badge.setText(f"الهواتف المتصلة: {count}")
        elif event == "download_dir_changed":
            self._folder_path_lbl.setText(str(payload.get("path", "")))

    def _render_shared_list(self, files: list[dict[str, Any]]) -> None:
        self._shared_list.clear()
        self._shared_count_lbl.setText(f"الملفات الجاهزة للتحميل على الهاتف ({len(files)})")
        for f in files:
            item = QListWidgetItem(f"{f['name']}   —   {f['size_label']}")
            item.setData(Qt.ItemDataRole.UserRole, f["id"])
            self._shared_list.addItem(item)

    def _prepend_received_item(self, f: dict[str, Any]) -> None:
        item = QListWidgetItem(f"{f.get('name', '')}   —   {f.get('size_label', '')}")
        item.setData(Qt.ItemDataRole.UserRole, f.get("path", ""))
        self._received_list.insertItem(0, item)
        self._recv_count_lbl.setText(f"الملفات المستلمة من الهاتف ({self._received_list.count()})")

    def closeEvent(self, event: QCloseEvent) -> None:
        self.runner.stop()
        super().closeEvent(event)
