"""Centralized Swiss Brutalism × Editorial Minimalism Styling System.

Provides:
- Canonical Light (#F3F1EB) and Dark (#101010) palettes & CSS variables on :root
- Modular CSS sections (layout/sidebar, typography, buttons, form controls,
  expanders/tabs/alerts, responsive breakpoints, editorial tables)
- Theme-aware HTML table renderer (`render_table`) replacing canvas tables
- Theme-aware Plotly layout helper (`apply_brutalist_plotly_layout`)
"""

from __future__ import annotations

import html as html_lib
from typing import Dict

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

THEMES: Dict[str, Dict[str, str]] = {
    "light": {
        "bg": "#F3F1EB",
        "surface": "#EAE8E0",
        "surface_alt": "#DFDDD4",
        "text": "#111111",
        "muted": "#707070",
        "border": "#292929",
        "rule_light": "#C8C4BA",
        "accent": "#B5121B",
        "input_bg": "#EAE8E0",
        "table_bg": "#F3F1EB",
        "btn_primary_bg": "#111111",
        "btn_primary_fg": "#F3F1EB",
        "success": "#356B4B",
        "warning": "#A87516",
        "critical": "#B5121B",
    },
    "dark": {
        "bg": "#101010",
        "surface": "#181818",
        "surface_alt": "#222222",
        "text": "#F3F1EB",
        "muted": "#A5A5A5",
        "border": "#444444",
        "rule_light": "#2E2E2E",
        "accent": "#D52A35",
        "input_bg": "#222222",
        "table_bg": "#181818",
        "btn_primary_bg": "#D52A35",
        "btn_primary_fg": "#F3F1EB",
        "success": "#4EA874",
        "warning": "#E0A632",
        "critical": "#F04752",
    },
}


def get_palette(theme: str = "light") -> Dict[str, str]:
    """Return the active theme color dictionary."""
    return THEMES["dark"] if str(theme).lower() == "dark" else THEMES["light"]


def _css_variables(p: Dict[str, str], theme: str) -> str:
    scheme = "dark" if theme == "dark" else "light"
    return f"""
    :root {{
        color-scheme: {scheme};
        --rp-bg: {p['bg']};
        --rp-surface: {p['surface']};
        --rp-surface-alt: {p['surface_alt']};
        --rp-text: {p['text']};
        --rp-muted: {p['muted']};
        --rp-border: {p['border']};
        --rp-rule-light: {p['rule_light']};
        --rp-accent: {p['accent']};
        --rp-input-bg: {p['input_bg']};
        --rp-table-bg: {p['table_bg']};
        --rp-btn-pri-bg: {p['btn_primary_bg']};
        --rp-btn-pri-fg: {p['btn_primary_fg']};
        --rp-success: {p['success']};
        --rp-warning: {p['warning']};
        --rp-critical: {p['critical']};
    }}
    """


def _css_layout_and_sidebar() -> str:
    return """
    html, body, .stApp,
    [data-testid="stAppViewContainer"],
    [data-testid="stMain"],
    [data-testid="stMainBlockContainer"],
    [data-testid="stHeader"] {
        background-color: var(--rp-bg) !important;
        color: var(--rp-text) !important;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
    }

    [data-testid="stHeader"] {
        border-bottom: 1px solid var(--rp-rule-light) !important;
    }
    [data-testid="stHeader"] button,
    [data-testid="stHeader"] [data-testid="stIconMaterial"],
    [data-testid="stToolbar"] button,
    [data-testid="stToolbar"] svg,
    [data-testid="collapsedControl"] button,
    [data-testid="collapsedControl"] span,
    [data-testid="collapsedControl"] svg,
    [data-testid="stExpandSidebarButton"],
    [data-testid="stExpandSidebarButton"] button,
    [data-testid="stExpandSidebarButton"] span,
    [data-testid="stExpandSidebarButton"] svg,
    [data-testid="stSidebarCollapseButton"] button,
    [data-testid="stSidebarCollapseButton"] span,
    [data-testid="stSidebarCollapseButton"] svg {
        color: var(--rp-text) !important;
        fill: var(--rp-text) !important;
        stroke: var(--rp-text) !important;
    }

    [data-testid="stMainBlockContainer"] {
        padding-top: 3.4rem !important;
        padding-bottom: 2.5rem !important;
    }

    /* Sidebar */
    section[data-testid="stSidebar"],
    section[data-testid="stSidebar"] > div {
        background-color: var(--rp-surface) !important;
        color: var(--rp-text) !important;
        border-right: 1px solid var(--rp-border) !important;
    }
    section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
    section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] span {
        color: var(--rp-text) !important;
    }
    section[data-testid="stSidebar"] [data-testid="stRadio"] > div {
        gap: 2px !important;
    }
    section[data-testid="stSidebar"] [data-testid="stRadio"] label {
        padding: 7px 10px !important;
        border-radius: 0 !important;
        border-left: 2px solid transparent !important;
        font-family: 'IBM Plex Mono', monospace !important;
        font-size: 12px !important;
        letter-spacing: 0.03em !important;
        transition: background-color 0.12s ease, border-color 0.12s ease;
    }
    section[data-testid="stSidebar"] [data-testid="stRadio"] label:hover {
        border-left-color: var(--rp-accent) !important;
        background-color: var(--rp-bg) !important;
    }
    """


def _css_typography_and_editorial() -> str:
    return """
    [data-testid="stMarkdownContainer"],
    [data-testid="stMarkdownContainer"] p,
    [data-testid="stMarkdownContainer"] li,
    [data-testid="stMarkdownContainer"] h1,
    [data-testid="stMarkdownContainer"] h2,
    [data-testid="stMarkdownContainer"] h3,
    [data-testid="stMarkdownContainer"] h4 {
        color: var(--rp-text);
    }

    [data-testid="stCaptionContainer"],
    [data-testid="stCaptionContainer"] p {
        color: var(--rp-muted) !important;
        font-family: 'IBM Plex Mono', monospace !important;
        font-size: 11px !important;
        line-height: 1.45 !important;
    }

    code {
        background-color: var(--rp-surface-alt) !important;
        color: var(--rp-text) !important;
        border: 1px solid var(--rp-rule-light);
        padding: 1px 5px;
        border-radius: 0 !important;
        font-family: 'IBM Plex Mono', monospace !important;
    }

    .rp-wordmark {
        font-family: 'Inter', sans-serif;
        font-size: 22px;
        font-weight: 800;
        letter-spacing: 0.14em;
        line-height: 1.1;
        color: var(--rp-text);
        margin: 0;
    }
    .rp-subtitle {
        font-family: 'IBM Plex Mono', monospace;
        font-size: 10px;
        letter-spacing: 0.18em;
        color: var(--rp-muted);
        margin-top: 4px;
        padding-bottom: 14px;
        border-bottom: 2px solid var(--rp-border);
        margin-bottom: 14px;
    }
    .rp-masthead {
        border-bottom: 3px solid var(--rp-border);
        padding-bottom: 14px;
        margin-bottom: 16px;
    }
    .rp-kicker {
        font-family: 'IBM Plex Mono', monospace;
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.15em;
        text-transform: uppercase;
        color: var(--rp-accent);
    }
    .rp-h1 {
        font-family: 'Inter', sans-serif;
        font-size: clamp(24px, 2.8vw, 32px);
        font-weight: 800;
        letter-spacing: -0.025em;
        line-height: 1.12;
        color: var(--rp-text);
        margin: 4px 0 8px 0;
    }
    .rp-meta-bar {
        font-family: 'IBM Plex Mono', monospace;
        font-size: 11px;
        color: var(--rp-muted);
        display: flex;
        flex-wrap: wrap;
        gap: 10px 18px;
    }
    .rp-strip {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        align-items: stretch;
        border-top: 2px solid var(--rp-border);
        border-bottom: 2px solid var(--rp-border);
        background-color: var(--rp-bg);
        margin: 12px 0 18px 0;
    }
    .rp-strip-cell {
        padding: 14px 16px;
        border-right: 1px solid var(--rp-border);
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        min-height: 92px;
    }
    .rp-strip-cell:last-child {
        border-right: none;
    }
    .rp-kpi-label {
        font-family: 'IBM Plex Mono', monospace;
        font-size: 10px;
        font-weight: 600;
        letter-spacing: 0.11em;
        text-transform: uppercase;
        color: var(--rp-muted);
        line-height: 1.25;
    }
    .rp-kpi-val {
        font-family: 'IBM Plex Mono', monospace;
        font-size: clamp(16px, 1.65vw, 24px);
        font-weight: 700;
        letter-spacing: -0.02em;
        color: var(--rp-text);
        margin-top: 6px;
        line-height: 1.2;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .rp-kpi-sub {
        font-family: 'IBM Plex Mono', monospace;
        font-size: 10.5px;
        color: var(--rp-muted);
        margin-top: 6px;
        line-height: 1.3;
        overflow-wrap: break-word;
    }
    .rp-section-head {
        border-top: 1px solid var(--rp-border);
        padding-top: 12px;
        margin-top: 22px;
        margin-bottom: 12px;
    }
    .rp-section-num {
        font-family: 'IBM Plex Mono', monospace;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: var(--rp-accent);
    }
    .rp-editorial {
        font-family: 'Newsreader', Georgia, serif;
        font-size: 19px;
        line-height: 1.55;
        color: var(--rp-text);
        margin: 8px 0 14px 0;
    }
    .rp-notice {
        border-top: 1px solid var(--rp-border);
        border-bottom: 1px solid var(--rp-border);
        background-color: var(--rp-surface);
        color: var(--rp-text);
        padding: 10px 14px;
        font-family: 'IBM Plex Mono', monospace;
        font-size: 11.5px;
        line-height: 1.45;
        margin: 10px 0 16px 0;
    }
    .rp-mono { font-family: 'IBM Plex Mono', monospace; }
    .rp-crit { color: var(--rp-critical); font-weight: 700; }
    .rp-warn { color: var(--rp-warning); font-weight: 700; }
    .rp-ok { color: var(--rp-success); font-weight: 700; }
    """


def _css_buttons() -> str:
    return """
    /* Secondary & Download Buttons */
    [data-testid="stBaseButton-secondary"],
    [data-testid="stBaseButton-secondaryFormSubmit"],
    .stDownloadButton > button {
        border-radius: 0 !important;
        border: 1px solid var(--rp-border) !important;
        background-color: var(--rp-surface) !important;
        color: var(--rp-text) !important;
        font-family: 'IBM Plex Mono', monospace !important;
        font-size: 11px !important;
        font-weight: 600 !important;
        letter-spacing: 0.04em !important;
        text-transform: uppercase !important;
        min-height: 38px !important;
        padding: 7px 12px !important;
        white-space: normal !important;
        line-height: 1.25 !important;
        box-shadow: none !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        text-align: center !important;
        transition: border-color 0.14s ease, background-color 0.14s ease, color 0.14s ease;
    }
    [data-testid="stBaseButton-secondary"] p,
    [data-testid="stBaseButton-secondary"] span,
    [data-testid="stBaseButton-secondaryFormSubmit"] p,
    [data-testid="stBaseButton-secondaryFormSubmit"] span,
    [data-testid="stBaseButton-secondaryFormSubmit"] div,
    .stDownloadButton > button p,
    .stDownloadButton > button span {
        color: var(--rp-text) !important;
        margin: 0 !important;
    }
    [data-testid="stBaseButton-secondary"]:hover,
    [data-testid="stBaseButton-secondaryFormSubmit"]:hover,
    .stDownloadButton > button:hover {
        border-color: var(--rp-accent) !important;
        background-color: var(--rp-surface-alt) !important;
        color: var(--rp-accent) !important;
    }
    [data-testid="stBaseButton-secondary"]:hover p,
    [data-testid="stBaseButton-secondary"]:hover span,
    [data-testid="stBaseButton-secondaryFormSubmit"]:hover p,
    [data-testid="stBaseButton-secondaryFormSubmit"]:hover span,
    .stDownloadButton > button:hover p,
    .stDownloadButton > button:hover span {
        color: var(--rp-accent) !important;
    }

    /* Primary Action Buttons */
    [data-testid="stBaseButton-primary"],
    [data-testid="stBaseButton-primaryFormSubmit"] {
        border-radius: 0 !important;
        border: 1px solid var(--rp-btn-pri-bg) !important;
        background-color: var(--rp-btn-pri-bg) !important;
        color: var(--rp-btn-pri-fg) !important;
        font-family: 'IBM Plex Mono', monospace !important;
        font-size: 11px !important;
        font-weight: 600 !important;
        letter-spacing: 0.04em !important;
        text-transform: uppercase !important;
        min-height: 38px !important;
        padding: 7px 12px !important;
        white-space: normal !important;
        line-height: 1.25 !important;
        box-shadow: none !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        text-align: center !important;
        transition: border-color 0.14s ease, background-color 0.14s ease;
    }
    [data-testid="stBaseButton-primary"] p,
    [data-testid="stBaseButton-primary"] span,
    [data-testid="stBaseButton-primary"] div,
    [data-testid="stBaseButton-primaryFormSubmit"] p,
    [data-testid="stBaseButton-primaryFormSubmit"] span,
    [data-testid="stBaseButton-primaryFormSubmit"] div {
        color: var(--rp-btn-pri-fg) !important;
        margin: 0 !important;
    }
    [data-testid="stBaseButton-primary"]:hover,
    [data-testid="stBaseButton-primaryFormSubmit"]:hover {
        background-color: var(--rp-accent) !important;
        border-color: var(--rp-accent) !important;
        opacity: 0.92;
    }
    [data-testid="stBaseButton-secondary"]:disabled,
    [data-testid="stBaseButton-secondaryFormSubmit"]:disabled,
    [data-testid="stBaseButton-primary"]:disabled,
    [data-testid="stBaseButton-primaryFormSubmit"]:disabled {
        opacity: 0.45 !important;
        cursor: not-allowed !important;
    }
    """


def _css_form_controls() -> str:
    return """
    /* Widget Labels */
    [data-testid="stWidgetLabel"],
    [data-testid="stWidgetLabel"] p,
    [data-testid="stWidgetLabel"] label {
        color: var(--rp-text) !important;
        font-family: 'IBM Plex Mono', monospace !important;
        font-size: 11px !important;
        font-weight: 600 !important;
        letter-spacing: 0.05em !important;
        white-space: normal !important;
        line-height: 1.35 !important;
    }

    /* Text, Password, Number, Date, TextArea Inputs */
    [data-testid="stTextInput"] input,
    [data-testid="stNumberInput"] input,
    [data-testid="stDateInput"] input,
    [data-testid="stTextArea"] textarea {
        background-color: var(--rp-input-bg) !important;
        color: var(--rp-text) !important;
        border-radius: 0 !important;
        caret-color: var(--rp-text) !important;
    }
    [data-testid="stTextInput"] div[data-baseweb="input"],
    [data-testid="stTextInput"] div[data-baseweb="base-input"],
    [data-testid="stTextInput"] div.react-aria-TextField,
    [data-testid="stTextInput"] div.react-aria-TextField > div,
    [data-testid="stTextInput"] [data-testid="stTextInputRootElement"],
    [data-testid="stTextInput"] [data-testid="stTextInputRootElement"] > div,
    [data-testid="stNumberInput"] div[data-baseweb="input"],
    [data-testid="stNumberInput"] div[data-baseweb="base-input"],
    [data-testid="stDateInput"] div[data-baseweb="input"],
    [data-testid="stDateInput"] div[data-baseweb="base-input"],
    [data-testid="stTextArea"] div[data-baseweb="textarea"] {
        background-color: var(--rp-input-bg) !important;
        color: var(--rp-text) !important;
        border-radius: 0 !important;
        box-shadow: none !important;
    }
    [data-testid="stTextInput"] [data-testid="stTextInputRootElement"],
    [data-testid="stNumberInput"] div[data-baseweb="input"],
    [data-testid="stDateInput"] div[data-baseweb="input"],
    [data-testid="stTextArea"] div[data-baseweb="textarea"] {
        border: 1px solid var(--rp-border) !important;
        min-height: 38px !important;
    }
    [data-testid="stTextInput"] button,
    [data-testid="stTextInput"] div[data-baseweb="input"] > div:last-child,
    div.react-aria-TextField button,
    [data-testid="stNumberInput"] button,
    [data-testid="stDateInput"] button {
        background-color: var(--rp-surface) !important;
        color: var(--rp-text) !important;
        border-color: var(--rp-border) !important;
        border-radius: 0 !important;
    }
    [data-testid="stTextInput"] svg,
    div.react-aria-TextField svg,
    [data-testid="stNumberInput"] svg,
    [data-testid="stDateInput"] svg {
        fill: var(--rp-text) !important;
        color: var(--rp-text) !important;
    }

    /* Tooltip ? icon contrast */
    [data-testid="stTooltipHoverTarget"],
    [data-testid="stTooltipIcon"] {
        color: var(--rp-muted) !important;
        background: transparent !important;
    }
    [data-testid="stTooltipHoverTarget"] svg,
    [data-testid="stTooltipIcon"] svg {
        color: var(--rp-muted) !important;
        stroke: var(--rp-muted) !important;
        fill: none !important;
    }

    /* Selectboxes (BaseWeb + React Aria ComboBox) */
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div,
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div > div,
    [data-testid="stSelectbox"] div[data-baseweb="select"] input,
    [data-testid="stSelectbox"] div.react-aria-ComboBox,
    [data-testid="stSelectbox"] div.react-aria-ComboBox div,
    [data-testid="stSelectbox"] div.react-aria-ComboBox input[role="combobox"] {
        background-color: var(--rp-input-bg) !important;
        color: var(--rp-text) !important;
        border-radius: 0 !important;
        box-shadow: none !important;
    }
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div:first-child,
    [data-testid="stSelectbox"] div.react-aria-ComboBox > div[role="group"] {
        border: 1px solid var(--rp-border) !important;
        min-height: 38px !important;
    }
    [data-testid="stSelectbox"] div.react-aria-ComboBox button[aria-label="Open"],
    [data-testid="stSelectbox"] div.react-aria-ComboBox button {
        background-color: var(--rp-input-bg) !important;
        color: var(--rp-text) !important;
        border: none !important;
    }
    [data-testid="stSelectbox"] div[data-baseweb="select"] span,
    [data-testid="stSelectbox"] div[data-baseweb="select"] div,
    [data-testid="stSelectbox"] div.react-aria-ComboBox span,
    [data-testid="stSelectbox"] div.react-aria-ComboBox div {
        color: var(--rp-text) !important;
    }
    [data-testid="stSelectbox"] svg {
        fill: var(--rp-text) !important;
        color: var(--rp-text) !important;
    }

    /* Checkboxes & Radio Buttons */
    [data-testid="stCheckbox"] label,
    [data-testid="stCheckbox"] p,
    [data-testid="stCheckbox"] span,
    [data-testid="stRadio"] label,
    [data-testid="stRadio"] p,
    [data-testid="stRadio"] span {
        color: var(--rp-text) !important;
        white-space: normal !important;
        line-height: 1.35 !important;
    }

    /* BaseWeb + React Aria Portals (Dropdown Menus, Datepicker Calendar, Popovers mounted on body) */
    div[data-baseweb="popover"],
    div[data-baseweb="popover"] > div,
    div[data-baseweb="menu"],
    ul[data-baseweb="menu"],
    ul[role="listbox"],
    div.react-aria-Popover,
    div.react-aria-ListBox,
    div[role="listbox"],
    div[data-baseweb="calendar"],
    div[data-baseweb="datepicker"] {
        background-color: var(--rp-surface) !important;
        color: var(--rp-text) !important;
        border: 1px solid var(--rp-border) !important;
        border-radius: 0 !important;
    }
    div[data-baseweb="popover"] *,
    div[data-baseweb="menu"] *,
    ul[role="listbox"] li,
    div.react-aria-Popover *,
    div.react-aria-ListBox [role="option"],
    div[role="listbox"] [role="option"],
    div[data-baseweb="calendar"] * {
        color: var(--rp-text) !important;
        border-radius: 0 !important;
    }
    ul[role="listbox"] li:hover,
    ul[role="listbox"] li[aria-selected="true"],
    div[data-baseweb="menu"] [role="option"]:hover,
    div.react-aria-ListBox [role="option"]:hover,
    div.react-aria-ListBox [role="option"][aria-selected="true"],
    div[role="listbox"] [role="option"]:hover,
    div[role="listbox"] [role="option"][aria-selected="true"] {
        background-color: var(--rp-surface-alt) !important;
    }
    div[data-baseweb="calendar"] button {
        background-color: var(--rp-surface) !important;
    }
    div[data-baseweb="calendar"] button:hover {
        background-color: var(--rp-surface-alt) !important;
    }
    """


def _css_containers_and_alerts() -> str:
    return """
    /* Expanders */
    [data-testid="stExpander"] {
        border-radius: 0 !important;
        border: 1px solid var(--rp-border) !important;
        background-color: var(--rp-surface) !important;
    }
    [data-testid="stExpander"] summary,
    [data-testid="stExpander"] summary p,
    [data-testid="stExpander"] summary svg {
        background-color: var(--rp-surface) !important;
        color: var(--rp-text) !important;
        fill: var(--rp-text) !important;
    }
    [data-testid="stExpanderDetails"] {
        background-color: var(--rp-bg) !important;
        color: var(--rp-text) !important;
        border-top: 1px solid var(--rp-rule-light) !important;
    }

    /* Tabs */
    [data-baseweb="tab-list"] {
        border-bottom: 1px solid var(--rp-border) !important;
        gap: 4px !important;
    }
    [data-baseweb="tab"] {
        background-color: var(--rp-surface) !important;
        color: var(--rp-muted) !important;
        border: 1px solid var(--rp-border) !important;
        border-bottom: none !important;
        border-radius: 0 !important;
        font-family: 'IBM Plex Mono', monospace !important;
        font-size: 11px !important;
        padding: 8px 14px !important;
    }
    [data-baseweb="tab"][aria-selected="true"] {
        background-color: var(--rp-bg) !important;
        color: var(--rp-accent) !important;
        border-top: 2px solid var(--rp-accent) !important;
        font-weight: 700 !important;
    }

    /* File Uploader */
    [data-testid="stFileUploader"] section {
        border-radius: 0 !important;
        border: 1px dashed var(--rp-border) !important;
        background-color: var(--rp-surface) !important;
        color: var(--rp-text) !important;
    }
    [data-testid="stFileUploader"] small,
    [data-testid="stFileUploader"] span,
    [data-testid="stFileUploader"] p {
        color: var(--rp-text) !important;
    }

    /* Alerts / Status Messages */
    [data-testid="stAlert"],
    [data-testid="stAlert"] > div,
    [data-testid="stAlertContainer"],
    [data-baseweb="notification"] {
        border-radius: 0 !important;
        background-color: var(--rp-surface) !important;
        color: var(--rp-text) !important;
    }
    [data-testid="stAlert"] {
        border: 1px solid var(--rp-border) !important;
    }
    [data-testid="stAlert"] p,
    [data-testid="stAlert"] span,
    [data-testid="stAlert"] div,
    [data-testid="stAlertContainer"] p,
    [data-testid="stAlertContainer"] svg {
        color: var(--rp-text) !important;
        fill: var(--rp-text) !important;
    }
    """


def _css_tables() -> str:
    return """
    /* Editorial Brutalist Data Tables (100% CSS-Variable Driven) */
    .rp-table-wrap {
        width: 100%;
        overflow-x: auto;
        border: 1px solid var(--rp-border);
        background-color: var(--rp-table-bg);
        margin: 6px 0 16px 0;
    }
    .rp-table {
        width: 100%;
        border-collapse: collapse;
        background-color: var(--rp-table-bg);
        color: var(--rp-text);
        font-family: 'Inter', sans-serif;
        font-size: 12.5px;
    }
    .rp-table th {
        text-align: left;
        font-family: 'IBM Plex Mono', monospace;
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 0.09em;
        text-transform: uppercase;
        color: var(--rp-muted);
        background-color: var(--rp-surface);
        border-bottom: 2px solid var(--rp-border);
        padding: 9px 10px;
        white-space: nowrap;
    }
    .rp-table td {
        border-bottom: 1px solid var(--rp-rule-light);
        padding: 8px 10px;
        vertical-align: top;
        color: var(--rp-text);
        line-height: 1.4;
        max-width: 360px;
        overflow-wrap: break-word;
    }
    .rp-table tbody tr:hover td {
        background-color: var(--rp-surface);
    }
    .rp-table tbody tr:last-child td {
        border-bottom: none;
    }
    .rp-cell-mono {
        font-family: 'IBM Plex Mono', monospace;
        font-size: 12px;
        white-space: nowrap;
    }
    .rp-badge-pass { color: var(--rp-success); font-weight: 700; font-family: 'IBM Plex Mono', monospace; }
    .rp-badge-warn { color: var(--rp-warning); font-weight: 700; font-family: 'IBM Plex Mono', monospace; }
    .rp-badge-fail { color: var(--rp-critical); font-weight: 700; font-family: 'IBM Plex Mono', monospace; }
    """


def _css_responsive() -> str:
    return """
    @media (max-width: 1024px) {
        .rp-strip {
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }
        .rp-strip-cell:nth-child(2n) {
            border-right: none;
        }
        .rp-strip-cell:nth-child(-n+2) {
            border-bottom: 1px solid var(--rp-border);
        }
    }

    @media (max-width: 768px) {
        [data-testid="stMainBlockContainer"] {
            padding-left: 1rem !important;
            padding-right: 1rem !important;
        }
        [data-testid="stHorizontalBlock"] {
            flex-wrap: wrap !important;
            gap: 10px !important;
        }
        [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
            min-width: 100% !important;
            flex: 1 1 100% !important;
        }
    }

    @media (max-width: 560px) {
        .rp-strip {
            grid-template-columns: 1fr;
        }
        .rp-strip-cell {
            border-right: none !important;
            border-bottom: 1px solid var(--rp-border);
            min-height: auto;
        }
        .rp-strip-cell:last-child {
            border-bottom: none;
        }
    }
    """


def inject_brutalist_css(theme: str = "light") -> None:
    """Inject centralized Swiss Brutalist CSS variables and rules into Streamlit."""
    active_theme = "dark" if str(theme).lower() == "dark" else "light"
    p = get_palette(active_theme)
    css_bundle = "\n".join(
        [
            "@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600;700&family=Inter:wght@400;500;600;700;800&family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,600;1,6..72,400&display=swap');",
            _css_variables(p, active_theme),
            _css_layout_and_sidebar(),
            _css_typography_and_editorial(),
            _css_buttons(),
            _css_form_controls(),
            _css_containers_and_alerts(),
            _css_tables(),
            _css_responsive(),
        ]
    )
    st.markdown(f"<style>\n{css_bundle}\n</style>", unsafe_allow_html=True)


def render_masthead(
    kicker: str,
    title: str,
    meta_items: list[str],
) -> None:
    """Render an editorial newspaper masthead."""
    meta_html = "".join(f"<span>{html_lib.escape(str(m))}</span>" for m in meta_items)
    html = (
        f'<div class="rp-masthead">'
        f'<div class="rp-kicker">{html_lib.escape(kicker)}</div>'
        f'<div class="rp-h1">{html_lib.escape(title)}</div>'
        f'<div class="rp-meta-bar">{meta_html}</div>'
        f"</div>"
    )
    st.markdown(html, unsafe_allow_html=True)


def render_section_header(label: str) -> None:
    """Render a numbered editorial section divider."""
    html = (
        f'<div class="rp-section-head">'
        f'<div class="rp-section-num">{html_lib.escape(label)}</div>'
        f"</div>"
    )
    st.markdown(html, unsafe_allow_html=True)


def render_kpi_strip(items: list[tuple[str, str, str]]) -> None:
    """Render 4 KPIs in an equal-width horizontal typographic strip."""
    cells = [
        f'<div class="rp-strip-cell">'
        f'<div class="rp-kpi-label">{html_lib.escape(str(label))}</div>'
        f'<div class="rp-kpi-val" title="{html_lib.escape(str(value))}">{html_lib.escape(str(value))}</div>'
        f'<div class="rp-kpi-sub">{html_lib.escape(str(sub))}</div>'
        f"</div>"
        for label, value, sub in items
    ]
    st.markdown(f'<div class="rp-strip">{"".join(cells)}</div>', unsafe_allow_html=True)


def render_table(df: pd.DataFrame, max_rows: int = 200) -> None:
    """Render a theme-aware, responsive, horizontally scrollable Swiss Brutalist table."""
    if df is None or df.empty:
        st.info("No records to display.")
        return

    view_df = df.head(max_rows)
    headers = "".join(f"<th>{html_lib.escape(str(col))}</th>" for col in view_df.columns)

    body_rows = []
    pass_tokens = {"PASS", "COMPLETE", "APPROVED", "DELIVERED", "SUCCESS", "VALIDATED", "CONNECTED"}
    warn_tokens = {"PARTIAL", "WARNING", "STALE", "PENDING_APPROVAL", "INCOMPLETE", "HIGH", "MEDIUM"}
    fail_tokens = {"FAIL", "CRITICAL", "MISSING", "INVALID", "REJECTED", "FAILED", "ERROR", "CRITICAL (OOS)", "PROCESSING FAILED"}

    for _, row in view_df.iterrows():
        cells = []
        for col in view_df.columns:
            raw_val = row[col]
            text = "—" if raw_val is None or (isinstance(raw_val, float) and pd.isna(raw_val)) else str(raw_val)
            upper = text.strip().upper()
            cls = ""
            if upper in pass_tokens:
                cls = "rp-badge-pass"
            elif upper in fail_tokens:
                cls = "rp-badge-fail"
            elif upper in warn_tokens:
                cls = "rp-badge-warn"
            elif text.startswith(("₹", "$", "€", "£", "TC", "SKU-", "TX-", "FB-", "EMP-", "RPT-", "RUN-")) or col.lower() in {"status", "test id", "source", "severity"}:
                cls = "rp-cell-mono"
            cls_attr = f' class="{cls}"' if cls else ""
            cells.append(f"<td{cls_attr}>{html_lib.escape(text)}</td>")
        body_rows.append(f"<tr>{''.join(cells)}</tr>")

    table_html = (
        f'<div class="rp-table-wrap">'
        f'<table class="rp-table">'
        f"<thead><tr>{headers}</tr></thead>"
        f'<tbody>{"".join(body_rows)}</tbody>'
        f"</table>"
        f"</div>"
    )
    st.markdown(table_html, unsafe_allow_html=True)
    if len(df) > max_rows:
        st.caption(f"Showing first {max_rows} of {len(df)} rows.")


def apply_brutalist_plotly_layout(
    fig: go.Figure,
    theme: str = "light",
    height: int = 300,
    title: str = "",
) -> go.Figure:
    """Apply theme-aware restrained financial-terminal styling to a Plotly figure."""
    p = get_palette(theme)
    fig.update_layout(
        title=dict(text=title, font=dict(family="IBM Plex Mono, monospace", size=12, color=p["text"])),
        paper_bgcolor=p["bg"],
        plot_bgcolor=p["bg"],
        font=dict(family="IBM Plex Mono, monospace", size=11, color=p["text"]),
        height=height,
        margin=dict(l=48, r=16, t=38 if title else 18, b=42),
        hoverlabel=dict(
            bgcolor=p["surface"],
            bordercolor=p["border"],
            font=dict(family="IBM Plex Mono, monospace", size=11, color=p["text"]),
        ),
        xaxis=dict(
            showgrid=False,
            linecolor=p["border"],
            linewidth=1,
            tickfont=dict(color=p["muted"], size=10),
            title_font=dict(color=p["muted"], size=10),
        ),
        yaxis=dict(
            showgrid=True,
            gridcolor=p["rule_light"],
            gridwidth=1,
            linecolor=p["border"],
            linewidth=1,
            tickfont=dict(color=p["muted"], size=10),
            title_font=dict(color=p["muted"], size=10),
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            font=dict(size=10, color=p["muted"]),
        ),
    )
    return fig
