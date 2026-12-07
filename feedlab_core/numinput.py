# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Number fields that take the value without Enter and say their limits (Ivan, 2026-12-07).

Streamlit takes a number field's value only on Enter or when the field loses focus, and a value outside
min/max is not taken at all: the field turns red and the reason is only in a tooltip. So:

* `install()` puts a tiny script in the page: about a second after the last key typed in a number field the
  value is applied (as if Enter had been pressed), without leaving the field; the «Press Enter to apply»
  hint is hidden. Call it once per run (both interfaces of the program, mm-FeedLab and cm-FeedLab).
* `call()` is used by the translating streamlit proxy (`i18n.wrap`) for every `number_input`: the limits are
  not given to Streamlit but checked here, so a value outside them is always taken, brought back to the
  nearest limit, and a red line under the field says min and max and the value used.
"""
from __future__ import annotations

# minimum, maximum, value used: one per interface language (the proxies' catalogues differ between programs)
MSG = {
    "it": "⚠️ Fuori dai limiti: minimo {lo}, massimo {hi}. Uso {v}.",
    "en": "⚠️ Out of range: minimum {lo}, maximum {hi}. Using {v}.",
}

_ORDER = ("label", "min_value", "max_value", "value", "step", "format", "key", "help")

DELAY_MS = 900

_JS = r"""<script>
(function () {
  const P = window.parent, D = P.document;
  try { window.frameElement.parentElement.style.display = 'none'; } catch (e) {}
  if (!D.getElementById('fl-numinput-css')) {
    const s = D.createElement('style'); s.id = 'fl-numinput-css';
    s.textContent = '[data-testid="stNumberInput"] [data-testid="InputInstructions"]{display:none!important}';
    D.head.appendChild(s);
  }
  if (P.__flNumInput) return;
  P.__flNumInput = true;
  let t = null;
  D.addEventListener('input', function (e) {
    const el = e.target;
    if (!el || el.tagName !== 'INPUT' || !el.closest('[data-testid="stNumberInput"]')) return;
    P.clearTimeout(t);
    t = P.setTimeout(function () {
      if (!el.isConnected) return;
      el.dispatchEvent(new P.KeyboardEvent('keydown',
        {key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true}));
    }, %d);
  }, true);
})();
</script>""" % DELAY_MS


def install() -> None:
    """Number fields apply what is typed after a short pause, no Enter needed."""
    import streamlit.components.v1 as components
    components.html(_JS, height=0)


def _fmt(x, fmt) -> str:
    if fmt:
        try:
            s = fmt % x
            return s.rstrip("0").rstrip(".") if "." in s and "e" not in s.lower() else s
        except (TypeError, ValueError):
            pass
    return f"{x:g}" if isinstance(x, float) else str(x)


def call(fn, args, kw, lang: str = "it"):
    """`st.number_input(*args, **kw)` with min/max checked here instead of by Streamlit (see the module text)."""
    args = list(args)
    lim = {}
    for i, name in ((1, "min_value"), (2, "max_value")):
        if len(args) > i:
            lim[name], args[i] = args[i], None
        elif name in kw:
            lim[name] = kw.pop(name)
    lo, hi = lim.get("min_value"), lim.get("max_value")
    if lo is None and hi is None:
        return fn(*args, **kw)
    # Streamlit's default value is the minimum: keep it so when the minimum is no longer passed
    has_value = len(args) > 3 or "value" in kw
    if not has_value and lo is not None:
        kw["value"] = lo
    v = fn(*args, **kw)
    if v is None:
        return v
    used = lo if lo is not None and v < lo else hi if hi is not None and v > hi else v
    if used != v:
        fmt = args[5] if len(args) > 5 else kw.get("format")
        msg = MSG.get(lang, MSG["en"]).format(
            lo=_fmt(lo, fmt) if lo is not None else "—", hi=_fmt(hi, fmt) if hi is not None else "—",
            v=_fmt(used, fmt))
        dg = getattr(fn, "__self__", None)
        if dg is not None and hasattr(dg, "markdown"):
            dg.markdown(f":red[{msg}]")
    return used
