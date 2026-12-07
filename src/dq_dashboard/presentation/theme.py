"""Design tokens and the small amount of CSS the dashboard adds on top of Streamlit's theme.

The base colours (page, text, accent, font) are set in ``.streamlit/config.toml``; the
values here repeat them so custom HTML (tiles, pills, banners) matches. Status colours
(red, amber, green) are reserved for meaning and always appear with a text label.
"""

from __future__ import annotations

TOKENS = {
    "light": {
        "paper": "#fafaf8", "paper2": "#f2f2ee", "white": "#ffffff", "rule": "#e8e8e2",
        "ink": "#1a1a2e", "ink2": "#3d3d5c", "ink3": "#6b6b8a", "ink4": "#8a8aa3",
        "accent": "#2c4a8a", "accent_l": "#e8edf8",
        "red": "#8b1a1a", "red_l": "#fdeaea", "amber": "#8a5000", "amber_l": "#fef3e2",
        "green": "#1e6b4a", "green_l": "#e6f4ed",
    },
    "dark": {
        "paper": "#14161c", "paper2": "#1c1f27", "white": "#1a1d24", "rule": "#2c303a",
        "ink": "#ecedf2", "ink2": "#c5c7d4", "ink3": "#9a9db0", "ink4": "#7d8094",
        "accent": "#8fb0ec", "accent_l": "#1f2a44",
        "red": "#f19a9a", "red_l": "#3a1c1f", "amber": "#ecb95c", "amber_l": "#36290f",
        "green": "#74cfa5", "green_l": "#14302a",
    },
}

#: tile tone -> token used for the big number
TONES = {"ink": "ink2", "red": "red", "amber": "amber", "green": "green", "blue": "accent"}


def css(mode: str) -> str:
    t = TOKENS[mode]
    return f"""
<style>
/* ---------- page rhythm ---------- */
.block-container {{ padding-top: 2.2rem; max-width: 1400px; }}
h1, h2, h3 {{ letter-spacing: -0.01em; }}
.dq-page-head h1 {{ font-size: 1.55rem; font-weight: 700; margin: 0; padding: 0; color: {t['ink']}; }}
.dq-page-head p {{ color: {t['ink3']}; font-size: 0.86rem; margin: 0.2rem 0 0.4rem; }}
.dq-section {{ font-size: 0.95rem; font-weight: 700; color: {t['ink']}; margin: 0.4rem 0 0; }}
.dq-section-sub {{ font-size: 0.78rem; color: {t['ink3']}; margin: 0.1rem 0 0.5rem; }}

/* ---------- KPI tiles: keyed containers named tile_* ---------- */
[class*="st-key-tile_"] {{
    background: {t['white']}; border: 1px solid {t['rule']}; border-radius: 6px;
    padding: 0.95rem 1.1rem 0.55rem; min-height: 150px; height: 100%; gap: 0.15rem;
    justify-content: space-between;
}}
.dq-num {{ font-size: 2rem; font-weight: 800; line-height: 1; letter-spacing: -0.02em;
           font-variant-numeric: tabular-nums; }}
.dq-lbl {{ font-size: 0.78rem; font-weight: 600; color: {t['ink2']}; margin-top: 0.3rem; }}
.dq-hint {{ font-size: 0.7rem; color: {t['ink4']}; margin-top: 2px; line-height: 1.35; }}
[class*="st-key-tile_"] button {{ padding: 0; min-height: 0; font-size: 0.75rem; }}
[class*="st-key-tile_"] button p {{ font-size: 0.75rem; font-weight: 600; }}

/* ---------- pills ---------- */
.dq-pill {{ display: inline-block; font-size: 0.66rem; font-weight: 700; letter-spacing: 0.03em;
            text-transform: uppercase; padding: 1px 7px; border-radius: 3px; vertical-align: 1px; }}
.dq-pill-critical {{ background: {t['red_l']}; color: {t['red']}; }}
.dq-pill-major {{ background: {t['amber_l']}; color: {t['amber']}; }}
.dq-pill-minor {{ background: {t['paper2']}; color: {t['ink3']}; border: 1px solid {t['rule']}; }}
.dq-pill-idle {{ background: {t['red_l']}; color: {t['red']}; }}
.dq-pill-ok {{ background: {t['green_l']}; color: {t['green']}; }}

/* ---------- banners ---------- */
.dq-banner {{ border-left: 3px solid; border-radius: 4px; padding: 0.65rem 0.9rem;
              font-size: 0.84rem; line-height: 1.5; margin-bottom: 0.2rem; }}
.dq-banner b {{ font-weight: 700; }}
.dq-banner-warn {{ background: {t['amber_l']}; border-color: {t['amber']}; color: {t['ink']}; }}
.dq-banner-bad {{ background: {t['red_l']}; border-color: {t['red']}; color: {t['ink']}; }}
.dq-banner-ok {{ background: {t['green_l']}; border-color: {t['green']}; color: {t['ink']}; }}

/* ---------- ranked check list ---------- */
.dq-rank {{ font-size: 0.72rem; color: {t['ink4']}; font-variant-numeric: tabular-nums; }}
.dq-check {{ font-size: 0.84rem; font-weight: 600; color: {t['ink']}; }}
.dq-desc {{ font-size: 0.72rem; color: {t['ink3']}; line-height: 1.3; }}
.dq-count {{ font-size: 0.84rem; font-weight: 700; font-variant-numeric: tabular-nums;
             color: {t['ink2']}; text-align: right; }}
.dq-count small {{ display: block; font-weight: 500; font-size: 0.68rem; color: {t['ink4']}; }}
[class*="st-key-checkrow_"] {{ border-bottom: 1px solid {t['rule']}; padding: 0.35rem 0; }}
[class*="st-key-checkrow_"] button {{ padding: 0 0.3rem; min-height: 0; }}

/* ---------- sidebar ---------- */
section[data-testid="stSidebar"] .dq-brand {{ font-weight: 800; font-size: 1rem; color: {t['accent']};
    line-height: 1.15; }}
section[data-testid="stSidebar"] .dq-brand small {{ display: block; font-weight: 500; font-size: 0.7rem;
    color: {t['ink3']}; margin-top: 2px; }}
</style>
"""
