"""Headless check: full app.py navigation + one real chat turn through the agent."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=240).run()
print("app.py exceptions:", [e.value for e in at.exception])

chat = AppTest.from_string(
    f"import sys; sys.path.insert(0, {str(ROOT)!r})\n"
    "from frontend import chat\nchat.render()\n",
    default_timeout=300,
).run()
chat.chat_input[0].set_value("Trending TV shows this week").run()
print("chat exceptions:", [e.value for e in chat.exception])
hist = chat.session_state["chat_history"]
print("assistant reply:", hist[-1]["content"][:400])
print("tools:", [(c["name"], c["status"]) for c in hist[-1]["tool_calls"]])
