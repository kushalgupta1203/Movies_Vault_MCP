"""Dark cinematic theme (charcoal + gold accent)."""

from __future__ import annotations

import streamlit as st

GOLD = "#E5B13A"
RED = "#C8102E"

CSS = f"""
<style>
:root {{ --gold: {GOLD}; --red: {RED}; --bg: #0b0b0d; --panel: #16161a; --muted: #9a9aa3; }}
.stApp {{ background: radial-gradient(1200px 600px at 10% -10%, #1d1a12 0%, var(--bg) 55%) fixed; color: #ececf1; }}
[data-testid="stSidebar"] {{ background: #0f0f12; border-right: 1px solid #222; }}
h1, h2, h3 {{ font-family: 'Georgia', serif; letter-spacing: .3px; }}
h1 span.accent, h2 span.accent {{ color: var(--gold); }}
.mv-hero {{ padding: 28px 28px 22px; border-radius: 16px; margin-bottom: 18px;
  background: linear-gradient(120deg, rgba(229,177,58,.16), rgba(200,16,46,.10) 60%, rgba(0,0,0,0));
  border: 1px solid rgba(229,177,58,.25); }}
.mv-hero h1 {{ margin: 0 0 6px; font-size: 2.3rem; }}
.mv-hero p {{ color: var(--muted); margin: 0; }}
.mv-section {{ margin: 22px 0 8px; font-size: 1.25rem; font-weight: 700; border-left: 4px solid var(--gold); padding-left: 10px; }}
.mv-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 16px; }}
.mv-card {{ background: var(--panel); border-radius: 12px; overflow: hidden; border: 1px solid #23232a;
  transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease; text-decoration: none !important; color: inherit !important; display: block; }}
.mv-card:hover {{ transform: translateY(-4px); border-color: var(--gold); box-shadow: 0 10px 24px rgba(0,0,0,.5); }}
.mv-card img, .mv-card .mv-ph {{ width: 100%; aspect-ratio: 2/3; object-fit: cover; display: block; background: #222; }}
.mv-ph {{ display: flex !important; align-items: center; justify-content: center; color: #555; font-size: 2.4rem;
  background: repeating-linear-gradient(45deg, #1b1b20, #1b1b20 10px, #202027 10px, #202027 20px) !important; }}
.mv-meta {{ padding: 8px 10px 10px; }}
.mv-title {{ font-weight: 600; font-size: .92rem; line-height: 1.2; overflow: hidden; text-overflow: ellipsis;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; min-height: 2.2em; }}
.mv-sub {{ color: var(--muted); font-size: .8rem; margin-top: 4px; display: flex; justify-content: space-between; }}
.mv-rating {{ color: var(--gold); font-weight: 700; }}
.mv-pill {{ display: inline-block; padding: 3px 10px; margin: 2px 4px 2px 0; border-radius: 999px;
  border: 1px solid rgba(229,177,58,.45); color: var(--gold); font-size: .78rem; }}
.mv-stat {{ background: var(--panel); border: 1px solid #23232a; border-radius: 12px; padding: 12px 14px; }}
.mv-stat .k {{ color: var(--muted); font-size: .75rem; text-transform: uppercase; letter-spacing: .8px; }}
.mv-stat .v {{ font-size: 1.3rem; font-weight: 700; }}
.mv-backdrop {{ width: 100%; border-radius: 16px; height: 300px; object-fit: cover; mask-image: linear-gradient(to bottom, #000 55%, transparent); }}
.mv-tool {{ font-family: ui-monospace, monospace; font-size: .8rem; color: #cfcfd6; }}
.mv-footer {{ color: #666; font-size: .75rem; margin-top: 40px; text-align: center; }}
.stButton>button {{ border-radius: 10px; border: 1px solid rgba(229,177,58,.5); }}
.stButton>button:hover {{ border-color: var(--gold); color: var(--gold); }}
@media (max-width: 640px) {{ .mv-grid {{ grid-template-columns: repeat(auto-fill, minmax(110px, 1fr)); gap: 10px; }}
  .mv-hero h1 {{ font-size: 1.6rem; }} }}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
