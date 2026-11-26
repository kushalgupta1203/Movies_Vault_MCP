"""Headless render check of every Streamlit page via streamlit.testing.AppTest.

Requires the MCP server to be reachable (it will auto-start if MCP_AUTOSTART_SERVER=true).
    python scripts/ui_check.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

PAGE_SCRIPT = """
import sys
sys.path.insert(0, {root!r})
import streamlit as st
from frontend.styles import inject_css
from frontend import {module}
inject_css()
st.query_params.update({params})
{module}.render()
"""

CASES = [
    ("home", {}),
    ("discovery", {}),
    ("movie_details", {"id": "157336", "type": "movie"}),
    ("movie_details", {"id": "1396", "type": "tv"}),
    ("people", {"id": "525"}),
    ("comparison", {}),
    ("settings", {}),
    ("chat", {}),
]


def main() -> int:
    failures = 0
    for module, params in CASES:
        script = PAGE_SCRIPT.format(root=str(ROOT), module=module, params=params)
        at = AppTest.from_string(script, default_timeout=180).run()
        errs = [e.value for e in at.exception]
        warns = [w.value for w in at.warning]
        md = sum(1 for _ in at.markdown)
        status = "FAIL" if errs else "OK"
        failures += bool(errs)
        print(f"[{status}] {module} {params} markdown_blocks={md} warnings={warns[:2]}")
        for e in errs:
            print("   ", str(e)[:800])
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
