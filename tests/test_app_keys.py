"""Streamlit crashes if code writes st.session_state.X while a form or widget already uses key X."""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app.py"


def _widget_keys(tree):
    keys = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr.startswith(
                ("form", "text_", "select", "multiselect", "file_uploader", "button", "checkbox", "radio",
                 "number_input", "slider")):
            if node.func.attr == "form" and node.args and isinstance(node.args[0], ast.Constant):
                keys.add(node.args[0].value)
            for kw in node.keywords:
                if kw.arg == "key" and isinstance(kw.value, ast.Constant):
                    keys.add(kw.value.value)
    return keys


def _session_writes(tree):
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            for t in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                if (isinstance(t, ast.Attribute) and isinstance(t.value, ast.Attribute)
                        and t.value.attr == "session_state"):
                    out.add(t.attr)
    return out


def test_session_state_does_not_reuse_widget_keys():
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    clash = _widget_keys(tree) & _session_writes(tree)
    assert not clash, f"session_state keys also used by a form/widget: {clash}"
