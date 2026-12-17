"""Visual themes for the FEA desktop workspace."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6 import QtGui, QtWidgets


@dataclass(frozen=True)
class ThemePalette:
    """Color tokens defining a cohesive workspace and 3D viewer theme."""

    theme_id: str
    label: str
    is_dark: bool
    workspace_bg: str
    text: str
    label_text: str
    eyebrow_text: str
    title_text: str
    subtitle_text: str
    viewer_bg: str
    viewer_panel_bg: str
    panel_border: str
    card_grad_top: str
    card_grad_bottom: str
    group_title_text: str
    viewer_tag_bg: str
    viewer_tag_border: str
    viewer_tag_text: str
    preview_status_bg: str
    preview_status_border: str
    preview_status_text: str
    button_grad_top: str
    button_grad_bottom: str
    button_border: str
    button_text: str
    button_hover_bg: str
    button_hover_border: str
    button_pressed_bg: str
    button_pressed_border: str
    button_disabled_bg: str
    button_disabled_border: str
    button_disabled_text: str
    primary_grad_top: str
    primary_grad_bottom: str
    primary_border: str
    primary_text: str
    primary_hover_bg: str
    primary_hover_border: str
    primary_disabled_bg: str
    primary_disabled_border: str
    primary_disabled_text: str
    cancel_text: str
    cancel_disabled_text: str
    input_bg: str
    input_border: str
    input_text: str
    input_hover_bg: str
    input_focus_bg: str
    input_focus_border: str
    input_disabled_bg: str
    input_disabled_border: str
    input_disabled_text: str
    dropdown_sep: str
    dropdown_sep_disabled: str
    dropdown_arrow: str
    dropdown_arrow_disabled: str
    popup_hover_bg: str
    popup_hover_text: str
    popup_selected_bg: str
    popup_selected_text: str
    list_alt_bg: str
    checkbox_text: str
    checkbox_disabled_text: str
    checkbox_bg: str
    checkbox_border: str
    checkbox_checked_bg: str
    checkbox_checked_border: str
    checkbox_disabled_bg: str
    checkbox_disabled_border: str
    scrollbar_bg: str
    scrollbar_handle: str
    status_text: str
    shadow_rgba: tuple[int, int, int, int]


_LIGHT_PALETTE = ThemePalette(
    theme_id="light",
    label="Light mode",
    is_dark=False,
    workspace_bg="#e9edf4",
    text="#29364d",
    label_text="#53627a",
    eyebrow_text="#718099",
    title_text="#1d2b42",
    subtitle_text="#687891",
    viewer_bg="#f5f7fb",
    viewer_panel_bg="#f0f3f8",
    panel_border="#ffffff",
    card_grad_top="#f4f7fb",
    card_grad_bottom="#e8edf5",
    group_title_text="#465873",
    viewer_tag_bg="#e0e9fb",
    viewer_tag_border="#d2def6",
    viewer_tag_text="#3457a4",
    preview_status_bg="#e7eef9",
    preview_status_border="#d4dfef",
    preview_status_text="#4b617f",
    button_grad_top="#f9fbfe",
    button_grad_bottom="#e6ebf3",
    button_border="#d8e0ec",
    button_text="#34445e",
    button_hover_bg="#ffffff",
    button_hover_border="#b7c8e8",
    button_pressed_bg="#dce4f1",
    button_pressed_border="#aebdd4",
    button_disabled_bg="#e8ecf2",
    button_disabled_border="#e1e6ee",
    button_disabled_text="#9aa6b8",
    primary_grad_top="#4775ee",
    primary_grad_bottom="#2d55d0",
    primary_border="#3156c6",
    primary_text="#ffffff",
    primary_hover_bg="#3866e2",
    primary_hover_border="#294dbb",
    primary_disabled_bg="#aab9e2",
    primary_disabled_border="#aab9e2",
    primary_disabled_text="#f3f5fb",
    cancel_text="#a23d4b",
    cancel_disabled_text="#aab3c1",
    input_bg="#f8faff",
    input_border="#d9e1ed",
    input_text="#29364d",
    input_hover_bg="#ffffff",
    input_focus_bg="#ffffff",
    input_focus_border="#6b8ce8",
    input_disabled_bg="#e8ecf2",
    input_disabled_border="#dde3ec",
    input_disabled_text="#8f9bae",
    dropdown_sep="#e2e8f2",
    dropdown_sep_disabled="#dde3ec",
    dropdown_arrow="#4b5d78",
    dropdown_arrow_disabled="#9aa6b8",
    popup_hover_bg="#eaf0fc",
    popup_hover_text="#253652",
    popup_selected_bg="#dce6fb",
    popup_selected_text="#25479e",
    list_alt_bg="#f0f4fa",
    checkbox_text="#34445e",
    checkbox_disabled_text="#9aa6b8",
    checkbox_bg="#f8faff",
    checkbox_border="#c6d2e4",
    checkbox_checked_bg="#3a68e4",
    checkbox_checked_border="#2d55d0",
    checkbox_disabled_bg="#e8ecf2",
    checkbox_disabled_border="#dde3ec",
    scrollbar_bg="#e9edf4",
    scrollbar_handle="#cbd4e2",
    status_text="#43536b",
    shadow_rgba=(88, 104, 132, 38),
)

_DARK_PALETTE = ThemePalette(
    theme_id="dark",
    label="Dark mode",
    is_dark=True,
    workspace_bg="#151b26",
    text="#e2e8f1",
    label_text="#c1ccda",
    eyebrow_text="#93a2b7",
    title_text="#f0f4fa",
    subtitle_text="#b0bdcf",
    viewer_bg="#151b26",
    viewer_panel_bg="#1a2330",
    panel_border="#344154",
    card_grad_top="#222c3a",
    card_grad_bottom="#1b2431",
    group_title_text="#cbd5e3",
    viewer_tag_bg="#27364d",
    viewer_tag_border="#3a4d6b",
    viewer_tag_text="#c3d4f8",
    preview_status_bg="#26364b",
    preview_status_border="#3a4d66",
    preview_status_text="#c4d4ec",
    button_grad_top="#303c4d",
    button_grad_bottom="#263140",
    button_border="#455369",
    button_text="#e0e7f1",
    button_hover_bg="#39475b",
    button_hover_border="#61728b",
    button_pressed_bg="#202a38",
    button_pressed_border="#58677e",
    button_disabled_bg="#222b38",
    button_disabled_border="#303b4b",
    button_disabled_text="#78869a",
    primary_grad_top="#4775ee",
    primary_grad_bottom="#2d55d0",
    primary_border="#557cf0",
    primary_text="#ffffff",
    primary_hover_bg="#527df2",
    primary_hover_border="#7898f5",
    primary_disabled_bg="#34466f",
    primary_disabled_border="#40547e",
    primary_disabled_text="#a7b5d3",
    cancel_text="#ff9a9a",
    cancel_disabled_text="#78869a",
    input_bg="#1b2533",
    input_border="#455369",
    input_text="#e2e8f1",
    input_hover_bg="#202c3b",
    input_focus_bg="#202c3b",
    input_focus_border="#7d9df2",
    input_disabled_bg="#1a222e",
    input_disabled_border="#2e394a",
    input_disabled_text="#6e7c91",
    dropdown_sep="#334156",
    dropdown_sep_disabled="#283344",
    dropdown_arrow="#b8c7dc",
    dropdown_arrow_disabled="#5f6d82",
    popup_hover_bg="#26354d",
    popup_hover_text="#edf2fa",
    popup_selected_bg="#2d4164",
    popup_selected_text="#d6e2ff",
    list_alt_bg="#202b3a",
    checkbox_text="#e0e7f1",
    checkbox_disabled_text="#78869a",
    checkbox_bg="#1b2533",
    checkbox_border="#455369",
    checkbox_checked_bg="#4775ee",
    checkbox_checked_border="#6b91f5",
    checkbox_disabled_bg="#1a222e",
    checkbox_disabled_border="#2e394a",
    scrollbar_bg="#151b26",
    scrollbar_handle="#46556b",
    status_text="#b0bdcf",
    shadow_rgba=(0, 0, 0, 96),
)


def _variant_palette(
    *,
    theme_id: str,
    label: str,
    is_dark: bool,
    workspace_bg: str,
    viewer_bg: str,
    viewer_panel_bg: str,
    card_top: str,
    card_bottom: str,
    panel_border: str,
    text: str,
    muted_text: str,
    hover_bg: str,
    accent: str,
    accent_dark: str,
    accent_soft_bg: str,
    accent_soft_border: str,
    accent_selected_bg: str,
    accent_selected_text: str,
    accent_disabled_bg: str,
    input_bg: str,
    input_border: str,
    disabled_bg: str,
    disabled_border: str,
    disabled_text: str,
) -> ThemePalette:
    return ThemePalette(
        theme_id=theme_id,
        label=label,
        is_dark=is_dark,
        workspace_bg=workspace_bg,
        text=text,
        label_text=muted_text,
        eyebrow_text=muted_text,
        title_text=text,
        subtitle_text=muted_text,
        viewer_bg=viewer_bg,
        viewer_panel_bg=viewer_panel_bg,
        panel_border=panel_border,
        card_grad_top=card_top,
        card_grad_bottom=card_bottom,
        group_title_text=muted_text,
        viewer_tag_bg=accent_soft_bg,
        viewer_tag_border=accent_soft_border,
        viewer_tag_text=accent_selected_text if is_dark else accent_dark,
        preview_status_bg=accent_soft_bg,
        preview_status_border=accent_soft_border,
        preview_status_text=accent_selected_text if is_dark else muted_text,
        button_grad_top=card_top if is_dark else input_bg,
        button_grad_bottom=card_bottom,
        button_border=input_border,
        button_text=text,
        button_hover_bg=hover_bg,
        button_hover_border=accent,
        button_pressed_bg=accent_soft_bg,
        button_pressed_border=accent_soft_border,
        button_disabled_bg=disabled_bg,
        button_disabled_border=disabled_border,
        button_disabled_text=disabled_text,
        primary_grad_top=accent,
        primary_grad_bottom=accent_dark,
        primary_border=accent if is_dark else accent_dark,
        primary_text="#ffffff",
        primary_hover_bg=accent_dark,
        primary_hover_border=accent,
        primary_disabled_bg=accent_disabled_bg,
        primary_disabled_border=accent_disabled_bg,
        primary_disabled_text="#c7c2d4" if is_dark else "#f8f9fc",
        cancel_text="#ff9a9a" if is_dark else "#a23d4b",
        cancel_disabled_text=disabled_text,
        input_bg=input_bg,
        input_border=input_border,
        input_text=text,
        input_hover_bg=hover_bg,
        input_focus_bg=hover_bg,
        input_focus_border=accent,
        input_disabled_bg=disabled_bg,
        input_disabled_border=disabled_border,
        input_disabled_text=disabled_text,
        dropdown_sep=input_border,
        dropdown_sep_disabled=disabled_border,
        dropdown_arrow=muted_text,
        dropdown_arrow_disabled=disabled_text,
        popup_hover_bg=accent_soft_bg,
        popup_hover_text=text,
        popup_selected_bg=accent_selected_bg,
        popup_selected_text=accent_selected_text,
        list_alt_bg=card_top,
        checkbox_text=text,
        checkbox_disabled_text=disabled_text,
        checkbox_bg=input_bg,
        checkbox_border=input_border,
        checkbox_checked_bg=accent,
        checkbox_checked_border=accent_dark,
        checkbox_disabled_bg=disabled_bg,
        checkbox_disabled_border=disabled_border,
        scrollbar_bg=workspace_bg,
        scrollbar_handle=accent_soft_border,
        status_text=muted_text,
        shadow_rgba=(0, 0, 0, 96) if is_dark else (90, 88, 102, 34),
    )


THEME_PALETTES: tuple[ThemePalette, ...] = (
    _DARK_PALETTE,
    _LIGHT_PALETTE,
    _variant_palette(
        theme_id="sage",
        label="Sage",
        is_dark=False,
        workspace_bg="#e7f1ea",
        viewer_bg="#f4faf5",
        viewer_panel_bg="#eef6f0",
        card_top="#f7fbf8",
        card_bottom="#e6f0e9",
        panel_border="#ffffff",
        text="#1e3529",
        muted_text="#436353",
        hover_bg="#ffffff",
        accent="#3d8a64",
        accent_dark="#2a684a",
        accent_soft_bg="#dceee2",
        accent_soft_border="#b8dbc4",
        accent_selected_bg="#cde8d6",
        accent_selected_text="#2a684a",
        accent_disabled_bg="#a9cdb9",
        input_bg="#f8fcf9",
        input_border="#c8ded0",
        disabled_bg="#e4ede7",
        disabled_border="#d8e4dc",
        disabled_text="#88a193",
    ),
    _variant_palette(
        theme_id="lavender",
        label="Lavender",
        is_dark=False,
        workspace_bg="#ece9f7",
        viewer_bg="#f6f4fc",
        viewer_panel_bg="#f1eefb",
        card_top="#faf9fe",
        card_bottom="#ebe7f7",
        panel_border="#ffffff",
        text="#272144",
        muted_text="#514875",
        hover_bg="#ffffff",
        accent="#735cd3",
        accent_dark="#543fb3",
        accent_soft_bg="#e5dff9",
        accent_soft_border="#c9bdf1",
        accent_selected_bg="#dbd2f6",
        accent_selected_text="#543fb3",
        accent_disabled_bg="#b8aee2",
        input_bg="#fbfaff",
        input_border="#d6cef0",
        disabled_bg="#eae7f4",
        disabled_border="#dedae9",
        disabled_text="#9690ae",
    ),
    _variant_palette(
        theme_id="sky",
        label="Sky",
        is_dark=False,
        workspace_bg="#e6f1f9",
        viewer_bg="#f3f9fd",
        viewer_panel_bg="#ecf5fb",
        card_top="#f7fbfe",
        card_bottom="#e5f0f8",
        panel_border="#ffffff",
        text="#1c3245",
        muted_text="#446078",
        hover_bg="#ffffff",
        accent="#3982bd",
        accent_dark="#256296",
        accent_soft_bg="#dcecf8",
        accent_soft_border="#b8d6ed",
        accent_selected_bg="#cee5f6",
        accent_selected_text="#256296",
        accent_disabled_bg="#a9cae4",
        input_bg="#f8fcff",
        input_border="#c9dfee",
        disabled_bg="#e4edf4",
        disabled_border="#d7e3ec",
        disabled_text="#899fb0",
    ),
    _variant_palette(
        theme_id="midnight_plum",
        label="Midnight Plum",
        is_dark=True,
        workspace_bg="#181320",
        viewer_bg="#181320",
        viewer_panel_bg="#20192b",
        card_top="#292136",
        card_bottom="#211a2c",
        panel_border="#3f3352",
        text="#ece6f5",
        muted_text="#c7bcd8",
        hover_bg="#312742",
        accent="#9266d6",
        accent_dark="#6d43b3",
        accent_soft_bg="#34264a",
        accent_soft_border="#4f3b6e",
        accent_selected_bg="#3f2e5b",
        accent_selected_text="#e5d7fb",
        accent_disabled_bg="#4f406b",
        input_bg="#1e1828",
        input_border="#4a3c61",
        disabled_bg="#1c1724",
        disabled_border="#312840",
        disabled_text="#7e7291",
    ),
    _variant_palette(
        theme_id="forest_moss",
        label="Forest Moss",
        is_dark=True,
        workspace_bg="#121c17",
        viewer_bg="#121c17",
        viewer_panel_bg="#18251f",
        card_top="#213129",
        card_bottom="#192620",
        panel_border="#32473d",
        text="#e3f0e9",
        muted_text="#b8cfc2",
        hover_bg="#273a31",
        accent="#3d9c6e",
        accent_dark="#2a7350",
        accent_soft_bg="#203b2e",
        accent_soft_border="#335b47",
        accent_selected_bg="#294c3b",
        accent_selected_text="#d1f5e2",
        accent_disabled_bg="#365c4a",
        input_bg="#17231d",
        input_border="#3c5448",
        disabled_bg="#151f1a",
        disabled_border="#293a31",
        disabled_text="#6c8578",
    ),
    _variant_palette(
        theme_id="deep_ocean",
        label="Deep Ocean",
        is_dark=True,
        workspace_bg="#111b24",
        viewer_bg="#111b24",
        viewer_panel_bg="#16232e",
        card_top="#1e2f3d",
        card_bottom="#172531",
        panel_border="#2f4759",
        text="#e2eef7",
        muted_text="#b5cbd9",
        hover_bg="#233747",
        accent="#398ec9",
        accent_dark="#256a9c",
        accent_soft_bg="#1e384a",
        accent_soft_border="#325a75",
        accent_selected_bg="#26475e",
        accent_selected_text="#d3ecfc",
        accent_disabled_bg="#355873",
        input_bg="#16222d",
        input_border="#385266",
        disabled_bg="#141e27",
        disabled_border="#273947",
        disabled_text="#6a8194",
    ),
)

THEMES: dict[str, ThemePalette] = {palette.theme_id: palette for palette in THEME_PALETTES}
DEFAULT_THEME_ID = "dark"


def get_theme_palette(theme_id: str) -> ThemePalette:
    """Return the ThemePalette for a supported theme identifier."""

    palette = THEMES.get(theme_id)
    if palette is None:
        raise ValueError(f"Unsupported theme: {theme_id}")
    return palette


def _hex_rgba(hex_color: str, alpha: int) -> str:
    value = hex_color.lstrip("#")
    if len(value) != 6:
        return hex_color
    red, green, blue = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    return f"rgba({red}, {green}, {blue}, {alpha})"


def _build_stylesheet(p: ThemePalette) -> str:
    hover_card_bg = _hex_rgba(p.viewer_panel_bg, 236)
    return f"""
QMainWindow, QWidget#workspace {{
    background: {p.workspace_bg};
    color: {p.text};
    font-family: "Segoe UI", "Helvetica Neue", sans-serif;
    font-size: 10pt;
}}
QWidget#sidebar {{
    background: transparent;
}}
QLabel {{
    color: {p.label_text};
}}
QLabel#sectionEyebrow {{
    color: {p.eyebrow_text};
    font-size: 8pt;
    font-weight: 700;
}}
QLabel#appTitle {{
    color: {p.title_text};
    font-size: 19pt;
    font-weight: 700;
}}
QLabel#appSubtitle, QLabel#viewerSubtitle {{
    color: {p.subtitle_text};
    font-size: 9pt;
}}
QLabel#brandMark {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 {p.primary_grad_top}, stop:1 {p.primary_grad_bottom});
    border: 1px solid {p.primary_border};
    border-radius: 12px;
    color: #ffffff;
    font-size: 12pt;
    font-weight: 800;
}}
QFrame#appHeader, QFrame#statusPanel {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 {p.card_grad_top}, stop:1 {p.card_grad_bottom});
    border: 1px solid {p.panel_border};
    border-radius: 16px;
}}
QFrame#viewerPanel {{
    background: {p.viewer_panel_bg};
    border: 1px solid {p.panel_border};
    border-radius: 18px;
}}
QFrame#viewerToolbar {{
    background: transparent;
    border: none;
}}
QLabel#viewerTitle {{
    color: {p.title_text};
    font-size: 12pt;
    font-weight: 700;
}}
QLabel#viewerTag {{
    background: {p.viewer_tag_bg};
    border: 1px solid {p.viewer_tag_border};
    border-radius: 9px;
    color: {p.viewer_tag_text};
    font-size: 8pt;
    font-weight: 700;
    padding: 5px 9px;
}}
QLabel#previewStatus {{
    background: {p.preview_status_bg};
    border: 1px solid {p.preview_status_border};
    border-radius: 8px;
    color: {p.preview_status_text};
    padding: 6px 8px;
}}
QGroupBox {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 {p.card_grad_top}, stop:1 {p.card_grad_bottom});
    border: 1px solid {p.panel_border};
    border-radius: 15px;
    margin-top: 15px;
    padding: 19px 13px 12px 13px;
}}
QGroupBox::title {{
    color: {p.group_title_text};
    font-size: 9pt;
    font-weight: 700;
    left: 12px;
    padding: 0 5px;
    subcontrol-origin: margin;
}}
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 {p.button_grad_top}, stop:1 {p.button_grad_bottom});
    border: 1px solid {p.button_border};
    border-radius: 9px;
    color: {p.button_text};
    font-weight: 600;
    min-height: 20px;
    padding: 7px 11px;
}}
QPushButton:hover {{
    background: {p.button_hover_bg};
    border-color: {p.button_hover_border};
}}
QPushButton:pressed {{
    background: {p.button_pressed_bg};
    border-color: {p.button_pressed_border};
}}
QPushButton:disabled {{
    background: {p.button_disabled_bg};
    border-color: {p.button_disabled_border};
    color: {p.button_disabled_text};
}}
QPushButton#primaryAction {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 {p.primary_grad_top}, stop:1 {p.primary_grad_bottom});
    border: 1px solid {p.primary_border};
    color: {p.primary_text};
    font-weight: 700;
    min-height: 23px;
}}
QPushButton#primaryAction:hover {{
    background: {p.primary_hover_bg};
    border-color: {p.primary_hover_border};
}}
QPushButton#primaryAction:disabled {{
    background: {p.primary_disabled_bg};
    border-color: {p.primary_disabled_border};
    color: {p.primary_disabled_text};
}}
QPushButton#cancelAction {{
    color: {p.cancel_text};
}}
QPushButton#cancelAction:disabled {{
    color: {p.cancel_disabled_text};
}}
QLineEdit {{
    background: {p.input_bg};
    border: 1px solid {p.input_border};
    border-radius: 8px;
    color: {p.input_text};
    min-height: 25px;
    padding: 5px 8px;
    selection-background-color: {p.primary_grad_top};
    selection-color: #ffffff;
}}
QDoubleSpinBox {{
    background: {p.input_bg};
    border: 1px solid {p.input_border};
    border-radius: 8px;
    color: {p.input_text};
    min-height: 20px;
    padding: 5px 8px;
    selection-background-color: {p.primary_grad_top};
    selection-color: #ffffff;
}}
QComboBox, QListWidget {{
    background: {p.input_bg};
    border: 1px solid {p.input_border};
    border-radius: 8px;
    color: {p.input_text};
    min-height: 25px;
    padding: 5px 8px;
}}
QComboBox {{
    combobox-popup: 0;
    padding-right: 28px;
}}
QComboBox:hover {{
    background: {p.input_hover_bg};
    border-color: {p.button_hover_border};
}}
QComboBox:disabled {{
    background: {p.input_disabled_bg};
    border-color: {p.input_disabled_border};
    color: {p.input_disabled_text};
}}
QLineEdit:focus, QComboBox:focus, QComboBox:on, QDoubleSpinBox:focus, QListWidget:focus {{
    background: {p.input_focus_bg};
    border: 1px solid {p.input_focus_border};
}}
QComboBox::drop-down {{
    background: transparent;
    border: none;
    border-left: 1px solid {p.dropdown_sep};
    border-top-right-radius: 7px;
    border-bottom-right-radius: 7px;
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 22px;
}}
QComboBox::drop-down:disabled {{
    border-left-color: {p.dropdown_sep_disabled};
}}
QComboBox::down-arrow {{
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {p.dropdown_arrow};
    height: 0px;
    width: 0px;
}}
QComboBox::down-arrow:disabled {{
    border-top-color: {p.dropdown_arrow_disabled};
}}
QComboBox QAbstractItemView {{
    background-color: {p.input_bg};
    border: 1px solid {p.input_border};
    border-radius: 8px;
    color: {p.input_text};
    outline: none;
    padding: 4px;
    selection-background-color: {p.popup_selected_bg};
    selection-color: {p.popup_selected_text};
}}
QComboBox QAbstractItemView::item {{
    background-color: transparent;
    border-radius: 5px;
    color: {p.input_text};
    min-height: 20px;
    padding: 5px 8px;
}}
QComboBox QAbstractItemView::item:hover {{
    background-color: {p.popup_hover_bg};
    color: {p.popup_hover_text};
}}
QComboBox QAbstractItemView::item:selected {{
    background-color: {p.popup_selected_bg};
    color: {p.popup_selected_text};
}}
QListWidget {{
    alternate-background-color: {p.list_alt_bg};
    padding: 4px;
}}
QListWidget::item {{
    border-radius: 5px;
    padding: 5px;
}}
QListWidget::item:selected {{
    background: {p.popup_selected_bg};
    color: {p.popup_selected_text};
}}
QCheckBox {{
    color: {p.checkbox_text};
    spacing: 6px;
}}
QCheckBox:disabled {{
    color: {p.checkbox_disabled_text};
}}
QCheckBox::indicator {{
    background: {p.checkbox_bg};
    border: 1px solid {p.checkbox_border};
    border-radius: 4px;
    height: 15px;
    width: 15px;
}}
QCheckBox::indicator:checked {{
    background: {p.checkbox_checked_bg};
    border-color: {p.checkbox_checked_border};
}}
QCheckBox::indicator:disabled {{
    background: {p.checkbox_disabled_bg};
    border-color: {p.checkbox_disabled_border};
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: {p.scrollbar_bg};
    margin: 2px;
    width: 8px;
}}
QScrollBar:horizontal {{
    background: {p.scrollbar_bg};
    margin: 2px;
    height: 8px;
}}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background: {p.scrollbar_handle};
    border-radius: 4px;
    min-height: 24px;
    min-width: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    height: 0;
    width: 0;
}}
QFrame#probeResultsPanel {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                stop:0 {p.card_grad_top}, stop:1 {p.card_grad_bottom});
    border: 1px solid {p.panel_border};
    border-radius: 14px;
}}
QSplitter::handle:vertical {{
    background: {p.panel_border};
    border-radius: 2px;
    height: 4px;
    margin: 2px 36px;
}}
QSplitter::handle:vertical:hover {{
    background: {p.primary_grad_top};
}}
QTableWidget, QTableView {{
    background-color: {p.input_bg};
    alternate-background-color: {p.list_alt_bg};
    border: 1px solid {p.input_border};
    border-radius: 8px;
    color: {p.input_text};
    gridline-color: {p.input_border};
    selection-background-color: {p.popup_selected_bg};
    selection-color: {p.popup_selected_text};
}}
QTableWidget::item, QTableView::item {{
    color: {p.input_text};
    padding: 4px 8px;
}}
QTableWidget::item:selected, QTableView::item:selected {{
    background-color: {p.popup_selected_bg};
    color: {p.popup_selected_text};
}}
QHeaderView::section {{
    background-color: {p.card_grad_bottom};
    border: none;
    border-right: 1px solid {p.input_border};
    border-bottom: 1px solid {p.input_border};
    color: {p.group_title_text};
    font-weight: 700;
    padding: 6px 10px;
}}
QTableCornerButton::section {{
    background-color: {p.card_grad_bottom};
    border: none;
    border-bottom: 1px solid {p.input_border};
}}
QFrame#probeHoverCard {{
    background-color: {hover_card_bg};
    border: 1px solid {p.input_focus_border};
    border-radius: 9px;
}}
QFrame#probeHoverCard QLabel {{
    background: transparent;
}}
QLabel#probeHoverHeader {{
    color: {p.eyebrow_text};
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 0.06em;
}}
QFrame#probeHoverDivider {{
    background-color: {p.input_border};
    border: none;
}}
QLabel#probeHoverKey {{
    color: {p.label_text};
    font-size: 8.5pt;
    font-weight: 600;
}}
QLabel#probeHoverValue {{
    color: {p.title_text};
    font-size: 9.5pt;
    font-weight: 700;
}}
QLabel#probeHoverSubKey, QLabel#probeHoverSubValue {{
    color: {p.subtitle_text};
    font-size: 8pt;
}}
QLabel#statusMessage {{
    color: {p.status_text};
    font-size: 9pt;
}}
QLabel#statusKey {{
    color: {p.eyebrow_text};
    font-size: 8pt;
    font-weight: 700;
}}
"""


def _apply_item_view_palette(
    target: QtWidgets.QWidget,
    *,
    background: QtGui.QColor,
    alternate_bg: QtGui.QColor,
    text: QtGui.QColor,
    disabled_text: QtGui.QColor,
    highlight: QtGui.QColor,
    highlighted_text: QtGui.QColor,
    window_bg: QtGui.QColor | None = None,
) -> None:
    palette = target.palette()
    effective_window = window_bg if window_bg is not None else background
    for role, color in (
        (QtGui.QPalette.ColorRole.Base, background),
        (QtGui.QPalette.ColorRole.AlternateBase, alternate_bg),
        (QtGui.QPalette.ColorRole.Window, effective_window),
        (QtGui.QPalette.ColorRole.Button, effective_window),
        (QtGui.QPalette.ColorRole.Text, text),
        (QtGui.QPalette.ColorRole.WindowText, text),
        (QtGui.QPalette.ColorRole.ButtonText, text),
        (QtGui.QPalette.ColorRole.Highlight, highlight),
        (QtGui.QPalette.ColorRole.HighlightedText, highlighted_text),
    ):
        palette.setColor(role, color)
    for role in (
        QtGui.QPalette.ColorRole.Text,
        QtGui.QPalette.ColorRole.WindowText,
        QtGui.QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(
            QtGui.QPalette.ColorGroup.Disabled,
            role,
            disabled_text,
        )
    target.setPalette(palette)


def _sync_combo_box_palettes(
    window: QtWidgets.QMainWindow,
    *,
    palette_tokens: ThemePalette,
) -> None:
    background = QtGui.QColor(palette_tokens.input_bg)
    alternate_bg = QtGui.QColor(palette_tokens.list_alt_bg)
    header_bg = QtGui.QColor(palette_tokens.card_grad_bottom)
    text = QtGui.QColor(palette_tokens.input_text)
    header_text = QtGui.QColor(palette_tokens.group_title_text)
    disabled_text = QtGui.QColor(palette_tokens.input_disabled_text)
    highlight = QtGui.QColor(palette_tokens.popup_selected_bg)
    highlighted_text = QtGui.QColor(palette_tokens.popup_selected_text)

    for combo in window.findChildren(QtWidgets.QComboBox):
        for target in (combo, combo.view(), combo.view().parentWidget()):
            if target is not None:
                _apply_item_view_palette(
                    target,
                    background=background,
                    alternate_bg=alternate_bg,
                    text=text,
                    disabled_text=disabled_text,
                    highlight=highlight,
                    highlighted_text=highlighted_text,
                )

    for table in window.findChildren(QtWidgets.QTableView):
        for target in (table, table.viewport()):
            if target is not None:
                _apply_item_view_palette(
                    target,
                    background=background,
                    alternate_bg=alternate_bg,
                    text=text,
                    disabled_text=disabled_text,
                    highlight=highlight,
                    highlighted_text=highlighted_text,
                )
        for header in (table.horizontalHeader(), table.verticalHeader()):
            if header is not None:
                _apply_item_view_palette(
                    header,
                    background=header_bg,
                    alternate_bg=alternate_bg,
                    text=header_text,
                    disabled_text=disabled_text,
                    highlight=highlight,
                    highlighted_text=highlighted_text,
                    window_bg=header_bg,
                )


def apply_professional_theme(
    window: QtWidgets.QMainWindow,
    theme_id: str | None = None,
    *,
    dark_mode: bool | None = None,
) -> ThemePalette:
    """Apply the selected workspace theme and matching card depth."""

    resolved_id = (
        theme_id
        if theme_id is not None
        else ("dark" if dark_mode else "light")
    )
    palette = get_theme_palette(resolved_id)
    window.setStyleSheet(_build_stylesheet(palette))
    _sync_combo_box_palettes(window, palette_tokens=palette)
    surfaces = [
        *window.findChildren(QtWidgets.QGroupBox),
        *window.findChildren(QtWidgets.QFrame, "appHeader"),
        *window.findChildren(QtWidgets.QFrame, "statusPanel"),
    ]
    for surface in surfaces:
        shadow = QtWidgets.QGraphicsDropShadowEffect(surface)
        shadow.setBlurRadius(18)
        shadow.setOffset(2, 4)
        shadow.setColor(QtGui.QColor(*palette.shadow_rgba))
        surface.setGraphicsEffect(shadow)
    return palette
