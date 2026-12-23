"""How harmful a planted fault is, from formulas of its own so the app cannot mark its own work.

Units: mm, A, V, °C, W, ohm. Sources for the limits are in references/rules.md.
"""
import math
from numbers import Real

FR4_LIMIT = 130.0
AIR = 25.0
SMALL_RISE = 10.0
SMALL_DROP = 0.01
TJ_MARGIN = 25.0
MAX_AMPS = 35.0
MAX_WIDTH = 10.16
MIN_THICK = 0.015
MAX_THICK = 0.105
RHO = 1.724e-05
K_CU = 0.385
MM2_PER_MIL2 = 0.0254 ** 2


def _number(name, value, rule="a finite number", ok=lambda x: True):
    x = math.nan
    if isinstance(value, Real) and not isinstance(value, bool):
        try:
            x = float(value)
        except OverflowError:
            pass
    if not (math.isfinite(x) and ok(x)):
        raise ValueError(f"{name} must be {rule}, got {value!r}")
    return x


def _above0(name, value):
    return _number(name, value, "above 0", lambda x: x > 0)


def _amps(value, zero):
    return _number("amps", value, f"{'from 0' if zero else 'above 0'} and at most {MAX_AMPS:g} A",
                   lambda x: (0 <= x if zero else 0 < x) and x <= MAX_AMPS)


def _thick(value):
    return _number("thick", value, f"from {MIN_THICK} to {MAX_THICK} mm", lambda x: MIN_THICK <= x <= MAX_THICK)


def _ipc_k(outer):
    if outer is not True and outer is not False:
        raise ValueError(f"outer must be True or False, got {outer!r}")
    return 0.048 if outer else 0.024


def _result(formula):
    """Accepted inputs can still be so extreme that the answer is no number; callers only expect ValueError."""
    try:
        x = formula()
    except ArithmeticError:
        x = math.inf
    if not math.isfinite(x):
        raise ValueError("the result is too large to be a number")
    return x


def track_ohms(length, width, thick):
    length = _number("length", length, "at least 0", lambda x: x >= 0)
    width, thick = _above0("width", width), _above0("thick", thick)
    return _result(lambda: RHO * length / (width * thick))


def track_rise(amps, width, thick, outer, length=None):
    """IPC-2221 rise. It describes long tracks; with `length`, the cooler middle of a short one with cool ends."""
    amps = _amps(amps, zero=True)
    width = _number("width", width, f"above 0 and at most {MAX_WIDTH} mm", lambda x: 0 < x <= MAX_WIDTH)
    thick, k = _thick(thick), _ipc_k(outer)
    if length is not None:
        length = _above0("length", length)
    area = width * thick
    rise = _result(lambda: (amps / (k * (area / MM2_PER_MIL2) ** 0.725)) ** (1 / 0.44))
    if length is None or rise == 0:   # no current, or too little to warm anything
        return rise
    x = length / (2 * (area / amps * math.sqrt(K_CU * rise / RHO)))
    return rise if x > 50 else rise * (1 - 1 / math.cosh(x))


def width_for_rise(amps, rise, thick, outer):
    """For a long track. The result may be wider than the charts go."""
    amps, rise = _amps(amps, zero=False), _above0("rise", rise)
    thick, k = _thick(thick), _ipc_k(outer)
    return _result(lambda: (amps / (k * rise ** 0.44)) ** (1 / 0.725) * MM2_PER_MIL2 / thick)


def via_ohms(drill, depth, plating):
    """`drill` is the drilled hole; the plating grows inwards from it."""
    drill, depth = _above0("drill", drill), _above0("depth", depth)
    plating = _number("plating", plating, "above 0 and below half the drill", lambda x: 0 < x < drill / 2)
    return _result(lambda: RHO * depth / (math.pi * plating * (drill - plating)))


def junction(watts, theta_ja, ambient=AIR):
    watts = _number("watts", watts, "at least 0", lambda x: x >= 0)
    theta_ja, ambient = _above0("theta_ja", theta_ja), _number("ambient", ambient)
    return _result(lambda: ambient + watts * theta_ja)


def _measure(**values):
    """The values of one measure as floats, or None when none is given."""
    if all(v is None for v in values.values()):
        return None
    for name, v in values.items():
        if v is None:
            raise ValueError(f"{name} is missing")
    return [_number(name, v) for name, v in values.items()]


def _at_most(x, limit):
    """x <= limit, where a difference that only float rounding can make does not count."""
    return x <= limit or math.isclose(x, limit, rel_tol=1e-9)


def strength(rise=None, volts_left=None, volts_min=None, volts_nominal=None, tj=None, tj_max=None):
    """'harmful', 'borderline' or 'harmless'. The worst of the measures given decides.

    volts_min is None when nobody published a minimum voltage. The voltage can then never say
    harmful, only whether the drop is small enough to be harmless.
    """
    said = []   # (harmful, harmless) for each measure
    if _measure(rise=rise):
        r = _number("rise", rise, "at least 0", lambda x: x >= 0)
        said.append((AIR + r > FR4_LIMIT, r < SMALL_RISE))
    if any(v is not None for v in (volts_left, volts_min, volts_nominal)):
        left, nominal = _measure(volts_left=volts_left, volts_nominal=volts_nominal) or _measure(
            volts_left=volts_left, volts_min=volts_min, volts_nominal=volts_nominal)   # names what is missing
        _above0("volts_nominal", nominal)
        least = None if volts_min is None else _number(
            "volts_min", volts_min, "above 0 and at most volts_nominal", lambda x: 0 < x <= nominal)
        _number("volts_left", volts_left, "at most volts_nominal", lambda x: x <= nominal)
        said.append((least is not None and left < least, _at_most(nominal - left, SMALL_DROP * nominal)))
    if chip := _measure(tj=tj, tj_max=tj_max):
        t, most = chip
        said.append((t > most, _at_most(t, most - TJ_MARGIN)))
    if not said:
        raise ValueError("no measure given: need rise, volts_left or tj")
    if any(harmful for harmful, _ in said):
        return "harmful"
    return "harmless" if all(harmless for _, harmless in said) else "borderline"
