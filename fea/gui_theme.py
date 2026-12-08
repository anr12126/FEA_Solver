"""Visual theme for the FEA desktop workspace."""

from __future__ import annotations

from PySide6 import QtGui, QtWidgets


_WORKSPACE_STYLESHEET = """
QMainWindow, QWidget#workspace {
    background: #e9edf4;
    color: #29364d;
    font-family: "Segoe UI", "Helvetica Neue", sans-serif;
    font-size: 10pt;
}
QWidget#sidebar {
    background: transparent;
}
QLabel {
    color: #53627a;
}
QLabel#sectionEyebrow {
    color: #718099;
    font-size: 8pt;
    font-weight: 700;
}
QLabel#appTitle {
    color: #1d2b42;
    font-size: 19pt;
    font-weight: 700;
}
QLabel#appSubtitle, QLabel#viewerSubtitle {
    color: #687891;
    font-size: 9pt;
}
QLabel#brandMark {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 #4c78ed, stop:1 #2349bd);
    border: 1px solid #6f91ee;
    border-radius: 12px;
    color: #ffffff;
    font-size: 12pt;
    font-weight: 800;
}
QFrame#appHeader, QFrame#statusPanel {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 #f5f7fb, stop:1 #e9eef6);
    border: 1px solid #ffffff;
    border-radius: 16px;
}
QFrame#viewerPanel {
    background: #f0f3f8;
    border: 1px solid #ffffff;
    border-radius: 18px;
}
QFrame#viewerToolbar {
    background: transparent;
    border: none;
}
QPushButton#themeToggle {
    background: #e5ebf5;
    border: 1px solid #d5deeb;
    color: #3d506e;
    min-width: 82px;
}
QPushButton#themeToggle:checked {
    background: #dce5f6;
    border-color: #bdcbe2;
}
QLabel#viewerTitle {
    color: #25334a;
    font-size: 12pt;
    font-weight: 700;
}
QLabel#viewerTag {
    background: #e0e9fb;
    border: 1px solid #d2def6;
    border-radius: 9px;
    color: #3457a4;
    font-size: 8pt;
    font-weight: 700;
    padding: 5px 9px;
}
QLabel#previewStatus {
    background: #e7eef9;
    border: 1px solid #d4dfef;
    border-radius: 8px;
    color: #4b617f;
    padding: 6px 8px;
}
QGroupBox {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 #f4f7fb, stop:1 #e8edf5);
    border: 1px solid #ffffff;
    border-radius: 15px;
    margin-top: 15px;
    padding: 19px 13px 12px 13px;
}
QGroupBox::title {
    color: #465873;
    font-size: 9pt;
    font-weight: 700;
    left: 12px;
    padding: 0 5px;
    subcontrol-origin: margin;
}
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #f9fbfe, stop:1 #e6ebf3);
    border: 1px solid #d8e0ec;
    border-radius: 9px;
    color: #34445e;
    font-weight: 600;
    min-height: 20px;
    padding: 7px 11px;
}
QPushButton:hover {
    background: #ffffff;
    border-color: #b7c8e8;
}
QPushButton:pressed {
    background: #dce4f1;
    border-color: #aebdd4;
}
QPushButton:disabled {
    background: #e8ecf2;
    border-color: #e1e6ee;
    color: #9aa6b8;
}
QPushButton#primaryAction {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #4775ee, stop:1 #2d55d0);
    border: 1px solid #3156c6;
    color: #ffffff;
    font-weight: 700;
    min-height: 23px;
}
QPushButton#primaryAction:hover {
    background: #3866e2;
    border-color: #294dbb;
}
QPushButton#primaryAction:disabled {
    background: #aab9e2;
    border-color: #aab9e2;
    color: #f3f5fb;
}
QPushButton#cancelAction {
    color: #a23d4b;
}
QPushButton#cancelAction:disabled {
    color: #aab3c1;
}
QLineEdit, QComboBox, QDoubleSpinBox, QListWidget {
    background: #f8faff;
    border: 1px solid #d9e1ed;
    border-radius: 8px;
    color: #29364d;
    min-height: 20px;
    padding: 5px 8px;
    selection-background-color: #426be0;
    selection-color: #ffffff;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QListWidget:focus {
    background: #ffffff;
    border: 1px solid #6b8ce8;
}
QComboBox::drop-down {
    border: none;
    padding-right: 6px;
    width: 20px;
}
QComboBox QAbstractItemView {
    background: #f8faff;
    border: 1px solid #d9e1ed;
    color: #29364d;
    outline: none;
    selection-background-color: #dce6fb;
    selection-color: #25479e;
}
QComboBox QAbstractItemView::item {
    min-height: 20px;
    padding: 5px 8px;
}
QListWidget {
    alternate-background-color: #f0f4fa;
    padding: 4px;
}
QListWidget::item {
    border-radius: 5px;
    padding: 5px;
}
QListWidget::item:selected {
    background: #dce6fb;
    color: #25479e;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    background: #e9edf4;
    margin: 2px;
    width: 8px;
}
QScrollBar::handle:vertical {
    background: #cbd4e2;
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QLabel#statusMessage {
    color: #43536b;
    font-size: 9pt;
}
QLabel#statusKey {
    color: #718099;
    font-size: 8pt;
    font-weight: 700;
}
"""


_DARK_MODE_STYLESHEET = """
QMainWindow, QWidget#workspace {
    background: #151b26;
    color: #e2e8f1;
}
QWidget#sidebar {
    background: transparent;
}
QLabel {
    color: #c1ccda;
}
QLabel#sectionEyebrow, QLabel#statusKey {
    color: #93a2b7;
}
QLabel#appTitle, QLabel#viewerTitle {
    color: #f0f4fa;
}
QLabel#appSubtitle, QLabel#viewerSubtitle, QLabel#statusMessage {
    color: #b0bdcf;
}
QFrame#appHeader, QFrame#statusPanel {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 #222c3a, stop:1 #1b2431);
    border-color: #344154;
}
QFrame#viewerPanel {
    background: #1a2330;
    border-color: #354257;
}
QLabel#viewerTag {
    background: #27364d;
    border-color: #3a4d6b;
    color: #c3d4f8;
}
QLabel#previewStatus {
    background: #26364b;
    border-color: #3a4d66;
    color: #c4d4ec;
}
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #303c4d, stop:1 #263140);
    border-color: #455369;
    color: #e0e7f1;
}
QPushButton:hover {
    background: #39475b;
    border-color: #61728b;
}
QPushButton:pressed {
    background: #202a38;
    border-color: #58677e;
}
QPushButton:disabled {
    background: #222b38;
    border-color: #303b4b;
    color: #78869a;
}
QPushButton#primaryAction {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #4775ee, stop:1 #2d55d0);
    border-color: #557cf0;
    color: #ffffff;
}
QPushButton#primaryAction:hover {
    background: #527df2;
    border-color: #7898f5;
}
QPushButton#primaryAction:disabled {
    background: #34466f;
    border-color: #40547e;
    color: #a7b5d3;
}
QPushButton#cancelAction {
    color: #ff9a9a;
}
QPushButton#cancelAction:disabled {
    color: #78869a;
}
QPushButton#themeToggle {
    background: #2b3748;
    border-color: #46556b;
    color: #dce6f6;
}
QPushButton#themeToggle:checked {
    background: #3a4d6b;
    border-color: #637b9f;
}
QLineEdit, QComboBox, QDoubleSpinBox, QListWidget {
    background: #1b2533;
    border-color: #455369;
    color: #e2e8f1;
    selection-background-color: #426be0;
    selection-color: #ffffff;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QListWidget:focus {
    background: #202c3b;
    border-color: #7d9df2;
}
QComboBox QAbstractItemView {
    background: #1b2533;
    border-color: #455369;
    color: #e2e8f1;
    selection-background-color: #2d4164;
    selection-color: #d6e2ff;
}
QListWidget {
    alternate-background-color: #202b3a;
}
QListWidget::item:selected {
    background: #2d4164;
    color: #d6e2ff;
}
QScrollBar:vertical {
    background: #151b26;
}
QScrollBar::handle:vertical {
    background: #46556b;
}
QGroupBox {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 #222c3a, stop:1 #1b2431);
    border-color: #344154;
}
QGroupBox::title {
    color: #cbd5e3;
}
"""


def apply_professional_theme(
    window: QtWidgets.QMainWindow,
    *,
    dark_mode: bool = False,
) -> None:
    """Apply the selected workspace theme and matching card depth."""

    window.setStyleSheet(
        _WORKSPACE_STYLESHEET
        + (_DARK_MODE_STYLESHEET if dark_mode else "")
    )
    surfaces = [
        *window.findChildren(QtWidgets.QGroupBox),
        *window.findChildren(QtWidgets.QFrame, "appHeader"),
        *window.findChildren(QtWidgets.QFrame, "statusPanel"),
    ]
    for surface in surfaces:
        shadow = QtWidgets.QGraphicsDropShadowEffect(surface)
        shadow.setBlurRadius(18)
        shadow.setOffset(2, 4)
        shadow.setColor(
            QtGui.QColor(0, 0, 0, 96)
            if dark_mode
            else QtGui.QColor(88, 104, 132, 38)
        )
        surface.setGraphicsEffect(shadow)
