from feedlab_core import numinput


class _DG:
    def __init__(self):
        self.md = []
        self.marks = []

    def markdown(self, t, unsafe_allow_html=False):
        (self.marks if unsafe_allow_html else self.md).append(t)

    def number_input(self, label, min_value=None, max_value=None, value="min", step=None, format=None, key=None,
                     **kw):
        assert min_value is None and max_value is None          # limits are checked by numinput, not Streamlit
        return self.typed if value is not None else None


def test_out_of_range_is_taken_at_the_limit_and_explained():
    dg = _DG()
    dg.typed = 5000.0
    v = numinput.call(dg.number_input, ("Diametro (cm)", 10.0, 1500.0), {"format": "%.1f", "key": "d"}, "it")
    assert v == 1500.0
    assert "minimo 10" in dg.md[0] and "massimo 1500" in dg.md[0] and "Uso 1500" in dg.md[0]
    dg.md.clear()
    dg.typed = 1.0
    assert numinput.call(dg.number_input, ("D", 10.0, 1500.0, 300.0), {}, "en") == 10.0
    assert "minimum 10" in dg.md[0]


def test_in_range_and_empty_values_unchanged():
    dg = _DG()
    dg.typed = 450.0
    assert numinput.call(dg.number_input, ("D",), {"min_value": 10.0, "max_value": 1500.0}, "it") == 450.0
    assert numinput.call(dg.number_input, ("D", 0.0, 10.0, None), {}, "it") is None
    assert dg.md == []


def test_minimum_marker_for_the_page_script():
    """The page script must know the minimum, so that «2» on the way to 2400 (min 100) is not applied."""
    dg = _DG()
    dg.typed = 1200.0
    assert numinput.call(dg.number_input, ("Diametro (mm)", 100.0, 20000.0, 1200.0), {}, "en") == 1200.0
    assert dg.marks == ['<span class="fl-numlim" data-lo="100.0" hidden></span>'] and dg.md == []
    dg.marks.clear()
    numinput.call(dg.number_input, ("x",), {"max_value": 5.0, "value": 1.0}, "en")
    assert dg.marks == []                                   # no minimum, nothing to wait for


def test_page_script_waits_while_typing():
    js = numinput._JS
    assert "stillTyping" in js and "fl-numlim" in js and ":has(.fl-numlim)" in js
    assert numinput.DELAY_MS >= 1200
