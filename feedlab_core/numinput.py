# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Number fields that take the value without Enter and say their limits (Ivan, 2026-12-07).

Streamlit takes a number field's value only on Enter or when the field loses focus, and a value outside
min/max is not taken at all: the field turns red and the reason is only in a tooltip. So:

* `install()` puts a tiny script in the page: a moment after the last key typed in a number field the
  value is applied (as if Enter had been pressed), without leaving the field; the «Press Enter to apply»
  hint is hidden. Call it once per run (both interfaces of the program, mm-FeedLab and cm-FeedLab).
  A value still being typed is never applied (Rainer DF5MO, 2026-12-08: typing 2400 in a field with minimum
  100 gave «2» → 100 after the first digit, and an emptied field went back to its old value): an empty field,
  a lone «-», a trailing «.» or a number below the field's minimum (more digits can still come) waits for
  Enter or for the field to lose focus. After a value is applied the field keeps showing what was typed (not
  «240.00» for «240») as long as the cursor is in it, so the next digit goes on the number. The minimum reaches the script through a hidden marker that `call()`
  writes right after each field.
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

DELAY_MS = 1500

_JS = r"""<script>
(function () {
  const P = window.parent, D = P.document;
  try { window.frameElement.parentElement.style.display = 'none'; } catch (e) {}
  if (!D.getElementById('fl-numinput-css')) {
    const s = D.createElement('style'); s.id = 'fl-numinput-css';
    s.textContent = '[data-testid="stNumberInput"] [data-testid="InputInstructions"]{display:none!important}'
      + '[data-testid="stElementContainer"]:has(.fl-numlim),.element-container:has(.fl-numlim){display:none!important}';
    D.head.appendChild(s);
  }
  if (P.__flNumInput) return;
  P.__flNumInput = true;
  let t = null;
  // minimum of the field, from the hidden marker written by numinput.call() right after it
  function minOf(el) {
    const box = el.closest('[data-testid="stElementContainer"], .element-container');
    let n = box && box.nextElementSibling;
    for (let i = 0; n && i < 2; i++, n = n.nextElementSibling) {
      const m = n.querySelector('.fl-numlim');
      if (m) { const lo = parseFloat(m.getAttribute('data-lo')); return isNaN(lo) ? null : lo; }
    }
    return null;
  }
  // after the value is applied Streamlit rewrites the field with its decimals («240» → «240.00»,
  // «0.4» → «0.40») while the cursor is still in it, and the next digit went into the decimals (the field is
  // type=number, so the caret cannot be moved): while the field keeps the focus, show again what was typed,
  // with the same value, so that typing simply goes on
  let w = null;
  function keepTyped(el, typed) {
    const t0 = Date.now(), tv = parseFloat(typed);
    P.clearInterval(w);
    const fix = function () {
      if (!el.isConnected || D.activeElement !== el || Date.now() - t0 > 4000) { P.clearInterval(w); return; }
      if (el.value !== typed && parseFloat(el.value) === tv) el.value = typed;
    };
    fix();
    w = P.setInterval(fix, 50);
  }
  function stillTyping(el) {
    const s = (el.value || '').trim();
    if (s === '' || s === '-' || s === '+' || /[.,eE]$/.test(s)) return true;
    const v = parseFloat(s.replace(',', '.'));
    if (isNaN(v)) return true;
    const lo = minOf(el);
    return lo !== null && lo > 0 && v >= 0 && v < lo;     // more digits can still bring it in range
  }
  D.addEventListener('input', function (e) {
    const el = e.target;
    if (!el || el.tagName !== 'INPUT' || !el.closest('[data-testid="stNumberInput"]')) return;
    P.clearTimeout(t); P.clearInterval(w);
    t = P.setTimeout(function () {
      if (!el.isConnected || D.activeElement !== el || stillTyping(el)) return;
      const typed = el.value;
      el.dispatchEvent(new P.KeyboardEvent('keydown',
        {key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true}));
      keepTyped(el, typed);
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
    dg = getattr(fn, "__self__", None)
    if lo is not None and dg is not None and hasattr(dg, "markdown"):
        # hidden marker read by the page script: a number below the minimum is still being typed
        dg.markdown(f'<span class="fl-numlim" data-lo="{float(lo)!r}" hidden></span>', unsafe_allow_html=True)
    if v is None:
        return v
    used = lo if lo is not None and v < lo else hi if hi is not None and v > hi else v
    if used != v:
        fmt = args[5] if len(args) > 5 else kw.get("format")
        msg = MSG.get(lang, MSG["en"]).format(
            lo=_fmt(lo, fmt) if lo is not None else "—", hi=_fmt(hi, fmt) if hi is not None else "—",
            v=_fmt(used, fmt))
        if dg is not None and hasattr(dg, "markdown"):
            dg.markdown(f":red[{msg}]")
    return used
