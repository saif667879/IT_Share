"""Signature Turquoise Light & Dark QSS themes with automatic Windows system detection."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from it_share.config import (
    COLOR_DARK_BG,
    COLOR_DARK_CARD,
    COLOR_LIGHT_BG,
    COLOR_LIGHT_CARD,
    COLOR_PRIMARY,
    COLOR_PRIMARY_HOVER,
)


def detect_system_dark_mode() -> bool:
    """Detect whether the OS is currently in Dark Mode (Qt 6.5+ & Windows registry fallback)."""
    app = QGuiApplication.instance()
    if app is not None:
        try:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return True
            if scheme == Qt.ColorScheme.Light:
                return False
        except Exception:
            pass

    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return int(value) == 0
        except Exception:
            pass

    return False


def build_stylesheet(dark: bool) -> str:
    if dark:
        bg = COLOR_DARK_BG
        card = COLOR_DARK_CARD
        surface = "#1F2630"
        border = "#2B3340"
        text = "#F0F6FC"
        muted = "#8B949E"
        danger_bg = "rgba(239, 68, 68, 0.16)"
        danger_fg = "#F87171"
        teal_soft = "rgba(0, 191, 165, 0.16)"
    else:
        bg = COLOR_LIGHT_BG
        card = COLOR_LIGHT_CARD
        surface = "#F0F3F7"
        border = "#E2E8F0"
        text = "#0F172A"
        muted = "#64748B"
        danger_bg = "rgba(239, 68, 68, 0.10)"
        danger_fg = "#DC2626"
        teal_soft = "rgba(0, 191, 165, 0.12)"

    return f"""
    QMainWindow, QWidget#CentralRoot {{
        background-color: {bg};
        color: {text};
        font-family: "Segoe UI", "Tahoma", "Noto Sans Arabic", sans-serif;
        font-size: 13px;
    }}

    QFrame.Card {{
        background-color: {card};
        border: 1px solid {border};
        border-radius: 14px;
    }}

    QFrame#QrCard {{
        background-color: #FFFFFF;
        border: 1px solid {border};
        border-radius: 14px;
    }}

    QFrame#DropZone {{
        background-color: {surface};
        border: 2px dashed {COLOR_PRIMARY};
        border-radius: 12px;
    }}

    QFrame#DropZone[dragActive="true"] {{
        background-color: {teal_soft};
        border: 2px solid {COLOR_PRIMARY_HOVER};
    }}

    QFrame#ErrorBanner {{
        background-color: {danger_bg};
        border: 1.5px solid {danger_fg};
        border-radius: 12px;
    }}

    QLabel.ErrorBannerText {{
        color: {danger_fg};
        font-size: 13px;
        font-weight: 700;
    }}

    QLabel.Title {{
        font-size: 19px;
        font-weight: 700;
        color: {text};
    }}

    QLabel.SectionTitle {{
        font-size: 14px;
        font-weight: 700;
        color: {text};
    }}

    QLabel.Muted {{
        color: {muted};
        font-size: 12px;
    }}

    QLabel.UrlLabel {{
        color: {COLOR_PRIMARY};
        font-size: 14px;
        font-weight: 700;
        padding: 4px 8px;
        background-color: {teal_soft};
        border-radius: 8px;
    }}

    QLabel.PinCode {{
        color: {COLOR_PRIMARY};
        font-size: 22px;
        font-weight: 800;
        letter-spacing: 6px;
        padding: 4px 12px;
        background-color: {teal_soft};
        border-radius: 8px;
    }}

    QLabel.Badge {{
        background-color: {teal_soft};
        color: {COLOR_PRIMARY};
        border-radius: 10px;
        padding: 4px 10px;
        font-weight: 700;
        font-size: 12px;
    }}

    QPushButton {{
        background-color: {surface};
        color: {text};
        border: 1px solid {border};
        border-radius: 10px;
        padding: 7px 14px;
        font-weight: 600;
    }}

    QPushButton:hover {{
        border-color: {COLOR_PRIMARY};
    }}

    QPushButton.Primary {{
        background-color: {COLOR_PRIMARY};
        color: #FFFFFF;
        border: none;
    }}

    QPushButton.Primary:hover {{
        background-color: {COLOR_PRIMARY_HOVER};
    }}

    QPushButton.Danger {{
        background-color: {danger_bg};
        color: {danger_fg};
        border: none;
    }}

    QListWidget {{
        background-color: {surface};
        border: 1px solid {border};
        border-radius: 10px;
        padding: 4px;
        outline: none;
        color: {text};
    }}

    QListWidget::item {{
        padding: 8px 10px;
        border-radius: 8px;
        margin: 2px 0;
    }}

    QListWidget::item:selected {{
        background-color: {teal_soft};
        color: {text};
    }}

    QPlainTextEdit {{
        background-color: {surface};
        color: {text};
        border: 1px solid {border};
        border-radius: 10px;
        padding: 8px 10px;
        font-size: 13px;
    }}

    QPlainTextEdit:focus {{
        border-color: {COLOR_PRIMARY};
    }}

    QCheckBox {{
        color: {text};
        font-weight: 600;
        spacing: 8px;
    }}

    QTabWidget::pane {{
        border: 1px solid {border};
        border-radius: 12px;
        background-color: {card};
        top: -1px;
    }}

    QTabBar::tab {{
        background-color: {surface};
        color: {muted};
        border: 1px solid {border};
        border-bottom: none;
        border-top-left-radius: 10px;
        border-top-right-radius: 10px;
        padding: 8px 16px;
        margin-left: 4px;
        font-weight: 600;
    }}

    QTabBar::tab:selected {{
        background-color: {card};
        color: {COLOR_PRIMARY};
        border-bottom: 2px solid {COLOR_PRIMARY};
    }}
    """
