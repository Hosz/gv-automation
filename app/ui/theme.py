"""Design system tokens and tactile QSS builder matching Stitch 'GV Ops Dark' + Light variant."""

from __future__ import annotations

from app.config import ASSETS_DIR

DARK_TOKENS = {
    "canvas": "#0F1115",
    "panel": "#161920",
    "panel_elevated": "#1A1E27",
    "control": "#1E222B",
    "control_hover": "#262B37",
    "control_pressed": "#151820",
    "input_focus_bg": "#1B212A",
    "row_hover": "#1E232D",
    "row_pressed": "#171C24",
    "border": "#272C37",
    "border_strong": "#3B4354",
    "border_bevel_top": "#313746",
    "border_bevel_bottom": "#12151C",
    "ink": "#EDEFF4",
    "muted": "#939BAE",
    "hint": "#646C7E",
    "accent": "#10B981",
    "accent_hover": "#14C78C",
    "accent_pressed": "#0B8A5F",
    "accent_bevel_top": "#34D399",
    "accent_bevel_bottom": "#087F58",
    "accent_ink": "#071A12",
    "accent_tint": "rgba(16, 185, 129, 0.14)",
    "accent_tint_hover": "rgba(16, 185, 129, 0.21)",
    "accent_tint_pressed": "rgba(16, 185, 129, 0.27)",
    "accent_border": "rgba(16, 185, 129, 0.48)",
    "amber": "#E5A93C",
    "amber_bg": "rgba(229, 169, 60, 0.13)",
    "amber_hover_bg": "rgba(229, 169, 60, 0.21)",
    "amber_pressed_bg": "rgba(229, 169, 60, 0.28)",
    "amber_border": "rgba(229, 169, 60, 0.42)",
    "crimson": "#E05A5A",
    "crimson_bg": "rgba(224, 90, 90, 0.13)",
    "crimson_hover_bg": "rgba(224, 90, 90, 0.21)",
    "crimson_pressed_bg": "rgba(224, 90, 90, 0.28)",
    "crimson_border": "rgba(224, 90, 90, 0.44)",
    "sky": "#3B82F6",
    "sky_bg": "rgba(59, 130, 246, 0.14)",
    "sky_border": "rgba(59, 130, 246, 0.42)",
    "info_bg": "#151B26",
    "toast_ok_bg": "#0F261E",
    "toast_ok_fg": "#D1FAE5",
    "toast_warn_bg": "#292013",
    "toast_warn_fg": "#FEF3C7",
    "toast_err_bg": "#2A1519",
    "toast_err_fg": "#FDE8E8",
}

LIGHT_TOKENS = {
    "canvas": "#F4F6F9",
    "panel": "#FFFFFF",
    "panel_elevated": "#F9FAFC",
    "control": "#EFF2F6",
    "control_hover": "#E4E9F1",
    "control_pressed": "#D8DFEB",
    "input_focus_bg": "#FFFFFF",
    "row_hover": "#EEF2F7",
    "row_pressed": "#E3E9F2",
    "border": "#D8DEE9",
    "border_strong": "#AEBACB",
    "border_bevel_top": "#E5EAF2",
    "border_bevel_bottom": "#C3CDDC",
    "ink": "#141820",
    "muted": "#556072",
    "hint": "#818C9E",
    "accent": "#059669",
    "accent_hover": "#04845C",
    "accent_pressed": "#065F46",
    "accent_bevel_top": "#10B981",
    "accent_bevel_bottom": "#04694A",
    "accent_ink": "#FFFFFF",
    "accent_tint": "rgba(5, 150, 105, 0.11)",
    "accent_tint_hover": "rgba(5, 150, 105, 0.18)",
    "accent_tint_pressed": "rgba(5, 150, 105, 0.24)",
    "accent_border": "rgba(5, 150, 105, 0.46)",
    "amber": "#B45309",
    "amber_bg": "rgba(245, 158, 11, 0.13)",
    "amber_hover_bg": "rgba(245, 158, 11, 0.22)",
    "amber_pressed_bg": "rgba(245, 158, 11, 0.30)",
    "amber_border": "rgba(217, 119, 6, 0.42)",
    "crimson": "#C83232",
    "crimson_bg": "rgba(220, 38, 38, 0.10)",
    "crimson_hover_bg": "rgba(220, 38, 38, 0.18)",
    "crimson_pressed_bg": "rgba(220, 38, 38, 0.26)",
    "crimson_border": "rgba(220, 38, 38, 0.38)",
    "sky": "#2563EB",
    "sky_bg": "rgba(37, 99, 235, 0.10)",
    "sky_border": "rgba(37, 99, 235, 0.38)",
    "info_bg": "#EEF4FB",
    "toast_ok_bg": "#ECFDF5",
    "toast_ok_fg": "#065F46",
    "toast_warn_bg": "#FFFBEB",
    "toast_warn_fg": "#92400E",
    "toast_err_bg": "#FEF2F2",
    "toast_err_fg": "#991B1B",
}

FONT_SANS = '"Geist", "Segoe UI", "Adwaita Sans", "Noto Sans", "DejaVu Sans", sans-serif'
FONT_MONO = '"JetBrains Mono", "Cascadia Mono", "Consolas", "MesloLGS Nerd Font Mono", "Adwaita Mono", "DejaVu Sans Mono", monospace'


def get_tokens(mode: str = "dark") -> dict[str, str]:
    return LIGHT_TOKENS if mode == "light" else DARK_TOKENS


def _asset_url(filename: str) -> str:
    return (ASSETS_DIR / filename).as_posix()


def build_stylesheet(mode: str = "dark") -> str:
    t = get_tokens(mode)
    suffix = "light" if mode == "light" else "dark"
    check_svg = _asset_url(f"check-{suffix}.svg")
    chevron_svg = _asset_url(f"chevron-{suffix}.svg")
    chevron_accent_svg = _asset_url(f"chevron-accent-{suffix}.svg")

    return f"""
    * {{
        font-family: {FONT_SANS};
        font-size: 13px;
        color: {t['ink']};
    }}

    QMainWindow, QDialog, QWidget#AppRoot, QStackedWidget, QTabWidget,
    QScrollArea, QScrollArea > QWidget, QScrollArea > QWidget > QWidget {{
        background-color: {t['canvas']};
    }}
    QWidget[transparent="true"] {{
        background-color: transparent;
    }}

    /* ── Tooltips ── */
    QToolTip {{
        background-color: {t['panel_elevated']};
        color: {t['ink']};
        border: 1px solid {t['border_strong']};
        border-radius: 5px;
        padding: 5px 8px;
        font-size: 11.5px;
    }}

    /* ── Left Sidebar ── */
    QFrame#Sidebar {{
        background-color: {t['canvas']};
        border-right: 1px solid {t['border']};
    }}
    QLabel#BrandTitle {{
        font-size: 14px;
        font-weight: 600;
        color: {t['ink']};
    }}
    QLabel#BrandSub {{
        font-size: 11px;
        color: {t['muted']};
    }}
    QPushButton[navItem="true"] {{
        text-align: left;
        padding: 9px 12px;
        border: 1px solid transparent;
        border-left: 2px solid transparent;
        border-radius: 6px;
        background-color: transparent;
        color: {t['muted']};
        font-weight: 500;
        outline: none;
    }}
    QPushButton[navItem="true"]:focus {{
        border-color: transparent;
        outline: none;
    }}
    QPushButton[navItem="true"]:hover {{
        background-color: {t['control']};
        border-color: {t['border']};
        border-left: 2px solid {t['border_strong']};
        color: {t['ink']};
    }}
    QPushButton[navItem="true"]:pressed {{
        background-color: {t['control_pressed']};
        padding: 10px 12px 8px 12px;
        color: {t['ink']};
    }}
    QPushButton[navItem="true"][active="true"] {{
        background-color: {t['accent_tint']};
        border: 1px solid {t['accent_border']};
        border-left: 3px solid {t['accent']};
        color: {t['accent']};
        font-weight: 600;
    }}
    QPushButton[navItem="true"][active="true"]:focus {{
        border-color: {t['accent_border']};
        border-left: 3px solid {t['accent']};
    }}
    QPushButton[navItem="true"][active="true"]:hover {{
        background-color: {t['accent_tint_hover']};
    }}
    QPushButton[navItem="true"][active="true"]:pressed {{
        background-color: {t['accent_tint_pressed']};
        padding: 10px 12px 8px 12px;
    }}

    QFrame#ClockCard {{
        background-color: {t['panel']};
        border: 1px solid {t['border']};
        border-top-color: {t['border_bevel_top']};
        border-radius: 6px;
    }}
    QPushButton[clockRow="true"] {{
        text-align: left;
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 4px;
        padding: 3px 5px;
        font-family: {FONT_MONO};
        font-size: 12px;
        font-weight: 600;
        color: {t['ink']};
    }}
    QPushButton[clockRow="true"][clockTone="utc"] {{
        color: {t['accent']};
    }}
    QPushButton[clockRow="true"]:hover {{
        background-color: {t['control']};
        border-color: {t['border']};
    }}
    QPushButton[clockRow="true"]:pressed {{
        background-color: {t['control_pressed']};
        padding: 4px 5px 2px 5px;
    }}
    QLabel[mono="true"] {{
        font-family: {FONT_MONO};
    }}

    /* ── Panels & Cards ── */
    QFrame[panel="true"] {{
        background-color: {t['panel']};
        border: 1px solid {t['border']};
        border-top-color: {t['border_bevel_top']};
        border-radius: 8px;
    }}
    QFrame#ScenarioPane {{
        background-color: {t['canvas']};
        border-right: 1px solid {t['border']};
    }}
    QFrame#StickyFooter {{
        background-color: {t['panel']};
        border-top: 1px solid {t['border_strong']};
    }}
    QFrame#ReminderStrip {{
        background-color: {t['info_bg']};
        border: 1px solid {t['border']};
        border-left: 3px solid {t['sky']};
        border-radius: 6px;
    }}
    QFrame#FollowUpPanel {{
        background-color: {t['panel']};
        border: 1px solid {t['amber_border']};
        border-left: 3px solid {t['amber']};
        border-radius: 8px;
    }}

    /* ── Typography Roles ── */
    QLabel[role="pageTitle"] {{
        font-size: 17px;
        font-weight: 600;
        color: {t['ink']};
    }}
    QLabel[role="pageSubtitle"] {{
        font-size: 12px;
        color: {t['muted']};
    }}
    QLabel[role="sectionLabel"] {{
        font-size: 11px;
        font-weight: 600;
        color: {t['muted']};
        letter-spacing: 0.6px;
    }}
    QLabel[role="fieldLabel"] {{
        font-size: 11px;
        font-weight: 600;
        color: {t['muted']};
    }}
    QLabel[role="hint"] {{
        font-size: 11px;
        color: {t['hint']};
    }}

    /* ── Inputs, Combos, TextEdits (Tactile Hover + Crisp Focus Lift) ── */
    QLineEdit, QComboBox, QTextEdit, QPlainTextEdit {{
        background-color: {t['control']};
        border: 1px solid {t['border']};
        border-top-color: {t['border_bevel_bottom']};
        border-radius: 6px;
        padding: 6px 9px;
        color: {t['ink']};
        selection-background-color: {t['accent']};
        selection-color: {t['accent_ink']};
    }}
    QLineEdit:hover, QComboBox:hover, QTextEdit:hover, QPlainTextEdit:hover {{
        border-color: {t['border_strong']};
        background-color: {t['panel_elevated']};
    }}
    QLineEdit:focus, QComboBox:focus, QTextEdit:focus, QPlainTextEdit:focus,
    QComboBox:on {{
        background-color: {t['input_focus_bg']};
        border: 2px solid {t['accent']};
        padding: 5px 8px;
    }}
    QLineEdit[varState="missing"] {{
        border-left: 3px solid {t['amber']};
    }}
    QLineEdit[varState="missing"]:focus {{
        border: 2px solid {t['accent']};
        border-left: 3px solid {t['accent']};
    }}
    QLineEdit[varState="filled"] {{
        border-color: {t['accent_border']};
        border-left: 3px solid {t['accent']};
    }}
    QLineEdit[varState="filled"]:focus {{
        border: 2px solid {t['accent']};
        border-left: 3px solid {t['accent']};
    }}
    QLineEdit[mono="true"], QPlainTextEdit[mono="true"] {{
        font-family: {FONT_MONO};
        font-size: 12px;
    }}
    QComboBox {{
        padding-right: 24px;
    }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 24px;
        border: none;
        background: transparent;
    }}
    QComboBox::down-arrow {{
        image: url({chevron_svg});
        width: 12px;
        height: 12px;
    }}
    QComboBox::down-arrow:hover, QComboBox::down-arrow:on {{
        image: url({chevron_accent_svg});
    }}
    QComboBox QAbstractItemView {{
        background-color: {t['panel']};
        border: 1px solid {t['border_strong']};
        border-radius: 6px;
        padding: 3px;
        selection-background-color: {t['accent_tint']};
        selection-color: {t['ink']};
        outline: none;
    }}
    QComboBox QAbstractItemView::item {{
        padding: 5px 8px;
        border-radius: 4px;
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: {t['row_hover']};
    }}

    /* ── Tactile Keycap Buttons ── */
    QPushButton {{
        background-color: {t['control']};
        border: 1px solid {t['border']};
        border-top-color: {t['border_bevel_top']};
        border-bottom-color: {t['border_bevel_bottom']};
        border-radius: 6px;
        padding: 6px 12px;
        color: {t['ink']};
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {t['control_hover']};
        border-color: {t['border_strong']};
        border-top-color: {t['border_strong']};
    }}
    QPushButton:pressed {{
        background-color: {t['control_pressed']};
        border-color: {t['border']};
        border-top-color: {t['border_bevel_bottom']};
        border-bottom-color: {t['border_bevel_top']};
        padding: 7px 12px 5px 12px;
    }}
    QPushButton:focus {{
        border-color: {t['accent_border']};
    }}
    QPushButton:disabled {{
        color: {t['hint']};
        background-color: {t['panel']};
        border-color: {t['border']};
    }}

    QPushButton[variant="primary"] {{
        background-color: {t['accent']};
        border: 1px solid {t['accent']};
        border-top-color: {t['accent_bevel_top']};
        border-bottom-color: {t['accent_bevel_bottom']};
        color: {t['accent_ink']};
        font-weight: 600;
    }}
    QPushButton[variant="primary"]:hover {{
        background-color: {t['accent_hover']};
        border-color: {t['accent_hover']};
        border-top-color: {t['accent_bevel_top']};
    }}
    QPushButton[variant="primary"]:pressed {{
        background-color: {t['accent_pressed']};
        border-color: {t['accent_pressed']};
        border-top-color: {t['accent_bevel_bottom']};
        padding: 7px 12px 5px 12px;
    }}

    QPushButton[variant="amber"] {{
        background-color: {t['amber_bg']};
        border: 1px solid {t['amber_border']};
        color: {t['amber']};
        font-weight: 600;
    }}
    QPushButton[variant="amber"]:hover {{
        background-color: {t['amber_hover_bg']};
        border-color: {t['amber']};
    }}
    QPushButton[variant="amber"]:pressed {{
        background-color: {t['amber_pressed_bg']};
        border-color: {t['amber']};
        padding: 7px 12px 5px 12px;
    }}

    QPushButton[variant="danger"] {{
        background-color: {t['crimson_bg']};
        border: 1px solid {t['crimson_border']};
        color: {t['crimson']};
        font-weight: 500;
    }}
    QPushButton[variant="danger"]:hover {{
        background-color: {t['crimson_hover_bg']};
        border-color: {t['crimson']};
    }}
    QPushButton[variant="danger"]:pressed {{
        background-color: {t['crimson_pressed_bg']};
        border-color: {t['crimson']};
        padding: 7px 12px 5px 12px;
    }}

    QPushButton[variant="ghost"] {{
        background-color: transparent;
        border: 1px solid transparent;
        color: {t['muted']};
    }}
    QPushButton[variant="ghost"]:hover {{
        background-color: {t['control']};
        border-color: {t['border']};
        color: {t['ink']};
    }}
    QPushButton[variant="ghost"]:pressed {{
        background-color: {t['control_pressed']};
        border-color: {t['border']};
        color: {t['ink']};
        padding: 7px 12px 5px 12px;
    }}

    /* ── Chips & Segmented Pills ── */
    QPushButton[chip="true"] {{
        padding: 4px 10px;
        font-size: 12px;
        border-radius: 5px;
        background-color: {t['control']};
        border: 1px solid {t['border']};
        border-top-color: {t['border_bevel_top']};
        border-bottom-color: {t['border_bevel_bottom']};
        color: {t['muted']};
    }}
    QPushButton[chip="true"]:hover {{
        background-color: {t['control_hover']};
        color: {t['ink']};
        border-color: {t['border_strong']};
    }}
    QPushButton[chip="true"]:pressed {{
        background-color: {t['control_pressed']};
        padding: 5px 10px 3px 10px;
    }}
    QPushButton[chip="true"]:checked {{
        background-color: {t['accent_tint']};
        border: 1px solid {t['accent']};
        color: {t['accent']};
        font-weight: 600;
    }}
    QPushButton[chip="true"]:checked:hover {{
        background-color: {t['accent_tint_hover']};
    }}
    QPushButton[chip="true"]:checked:pressed {{
        background-color: {t['accent_tint_pressed']};
        padding: 5px 10px 3px 10px;
    }}

    /* ── Inline Action Confirmation States (set transiently by motion.flash_button_confirm) ── */
    QPushButton[feedback="ok"] {{
        background-color: {t['accent_tint_hover']};
        border: 1px solid {t['accent']};
        color: {t['accent']};
        font-weight: 600;
    }}
    QPushButton[variant="primary"][feedback="ok"] {{
        background-color: {t['accent_hover']};
        border: 1px solid {t['accent_bevel_top']};
        color: {t['accent_ink']};
        font-weight: 600;
    }}
    QPushButton[feedback="warn"] {{
        background-color: {t['amber_hover_bg']};
        border: 1px solid {t['amber']};
        color: {t['amber']};
        font-weight: 600;
    }}

    /* ── Tabs ── */
    QTabWidget::pane {{
        border: none;
        background-color: transparent;
    }}
    QTabBar::tab {{
        background-color: transparent;
        color: {t['muted']};
        padding: 8px 14px;
        margin-right: 4px;
        border: none;
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
        border-bottom: 2px solid transparent;
        font-weight: 500;
    }}
    QTabBar::tab:hover {{
        background-color: {t['row_hover']};
        color: {t['ink']};
    }}
    QTabBar::tab:pressed {{
        background-color: {t['row_pressed']};
    }}
    QTabBar::tab:selected {{
        color: {t['accent']};
        background-color: {t['accent_tint']};
        border-bottom: 2px solid {t['accent']};
        font-weight: 600;
    }}

    /* ── Lists (Tactile selection & hover for Triage/Settings lists; ScenarioList uses custom row widgets) ── */
    QListWidget {{
        background-color: transparent;
        border: none;
        outline: none;
    }}
    QListWidget::item {{
        padding: 8px 10px;
        margin: 1px 0px;
        border-radius: 5px;
        border-left: 2px solid transparent;
        border-bottom: 1px solid {t['border']};
        color: {t['ink']};
    }}
    QListWidget::item:hover {{
        background-color: {t['row_hover']};
        border-left: 2px solid {t['border_strong']};
    }}
    QListWidget::item:selected {{
        background-color: {t['accent_tint']};
        border-left: 3px solid {t['accent']};
        color: {t['ink']};
        font-weight: 600;
    }}
    QListWidget::item:selected:hover {{
        background-color: {t['accent_tint_hover']};
    }}

    QListWidget#ScenarioList::item {{
        padding: 2px 0px;
        margin: 0px;
        border: none;
        border-bottom: 1px solid {t['border']};
        background-color: transparent;
    }}
    QListWidget#ScenarioList::item:hover,
    QListWidget#ScenarioList::item:selected {{
        background-color: transparent;
        border-left: none;
    }}

    /* ── Tables ── */
    QTableWidget {{
        background-color: {t['panel']};
        border: 1px solid {t['border']};
        border-radius: 8px;
        gridline-color: {t['border']};
        outline: none;
    }}
    QHeaderView::section {{
        background-color: {t['canvas']};
        color: {t['muted']};
        font-size: 11px;
        font-weight: 600;
        padding: 7px 8px;
        border: none;
        border-bottom: 1px solid {t['border']};
    }}
    QHeaderView::section:hover {{
        color: {t['ink']};
        background-color: {t['row_hover']};
    }}
    QTableWidget::item {{
        padding: 6px 8px;
        border-bottom: 1px solid {t['border']};
    }}
    QTableWidget::item:hover {{
        background-color: {t['row_hover']};
    }}
    QTableWidget::item:selected {{
        background-color: {t['accent_tint']};
        color: {t['ink']};
    }}
    QTableWidget::item:selected:hover {{
        background-color: {t['accent_tint_hover']};
    }}

    /* ── Checkboxes (Crisp SVG checkmark + tactile hover/press) ── */
    QCheckBox {{
        spacing: 7px;
        color: {t['ink']};
    }}
    QCheckBox:hover {{
        color: {t['ink']};
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1px solid {t['border_strong']};
        background-color: {t['control']};
    }}
    QCheckBox::indicator:hover {{
        border-color: {t['accent']};
        background-color: {t['control_hover']};
    }}
    QCheckBox::indicator:pressed {{
        background-color: {t['control_pressed']};
    }}
    QCheckBox::indicator:checked {{
        background-color: {t['accent']};
        border-color: {t['accent']};
        image: url({check_svg});
    }}
    QCheckBox::indicator:checked:hover {{
        background-color: {t['accent_hover']};
        border-color: {t['accent_hover']};
    }}
    QCheckBox::indicator:checked:pressed {{
        background-color: {t['accent_pressed']};
    }}

    /* ── Scrollbars ── */
    QScrollArea {{
        border: none;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 9px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {t['border_strong']};
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {t['muted']};
    }}
    QScrollBar::handle:vertical:pressed {{
        background: {t['accent']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 9px;
    }}
    QScrollBar::handle:horizontal {{
        background: {t['border_strong']};
        border-radius: 4px;
        min-width: 28px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {t['muted']};
    }}
    QScrollBar::handle:horizontal:pressed {{
        background: {t['accent']};
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}

    /* ── Progress Bar ── */
    QProgressBar {{
        background-color: {t['control']};
        border: 1px solid {t['border']};
        border-radius: 5px;
        text-align: center;
        color: {t['ink']};
        font-family: "JetBrains Mono", "Cascadia Code", "Consolas", monospace;
        font-size: 11px;
        min-height: 18px;
    }}
    QProgressBar::chunk {{
        background-color: {t['accent']};
        border-radius: 4px;
    }}

    /* ── Splitter (tactile hover grip) ── */
    QSplitter::handle {{
        background-color: {t['border']};
        width: 2px;
        height: 2px;
    }}
    QSplitter::handle:hover {{
        background-color: {t['accent']};
    }}
    """
