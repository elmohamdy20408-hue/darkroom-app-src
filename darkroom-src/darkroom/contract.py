"""contract.py - the adjustment-settings contract for the render engine.

Single source of truth for every crs field the app accepts: type, slider
range, neutral default and units. Consumers (GUI sliders, auto_v2 proposals,
preset validation, future IPC) read these tables instead of restating ranges.
A contract test (qa/tests/contract_test.py) proves the tables stay in sync
with darkroom.lrrender.IMPLEMENTED_FIELDS.
"""
from __future__ import annotations

BANDS = ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")
BAND_FIELDS: dict[str, str] = {
    "Hue": "HueAdjustment{}", "Saturation": "SaturationAdjustment{}",
    "Luminance": "LuminanceAdjustment{}",
}

# field -> (type, min, max, neutral, version_introduced)
CONTRACT: dict[str, tuple[type, float, float, float, str]] = {
    "Exposure2012": (float, -300.0, 300.0, 0.0, "2012"),
    "Contrast2012": (float, -100.0, 100.0, 0.0, "2012"),
    "Highlights2012": (float, -100.0, 100.0, 0.0, "2012"),
    "Shadows2012": (float, -100.0, 100.0, 0.0, "2012"),
    "Whites2012": (float, -100.0, 100.0, 0.0, "2012"),
    "Blacks2012": (float, -100.0, 100.0, 0.0, "2012"),
    "Texture": (float, -100.0, 100.0, 0.0, "2012"),
    "Clarity2012": (float, -100.0, 100.0, 0.0, "2012"),
    "Dehaze": (float, -100.0, 100.0, 0.0, "2012"),
    "Vibrance": (float, -100.0, 100.0, 0.0, "2012"),
    "Saturation": (float, -100.0, 100.0, 0.0, "2012"),
    "ConvertToGrayscale": (bool, 0, 1, 0, "2012"),
    # Tone curve: see the stage-3 block appended below. Parametric region sliders, -100..100, neutral 0.
    "ParametricDarks": (float, -100.0, 100.0, 0.0, "2012"),
    "ParametricLights": (float, -100.0, 100.0, 0.0, "2012"),
    "ParametricShadows": (float, -100.0, 100.0, 0.0, "2012"),
    "ParametricHighlights": (float, -100.0, 100.0, 0.0, "2012"),
    # Region split points, 0..100; engine defaults 25 / 75 (lrrender._tone_curve).
    "ParametricShadowSplit": (float, 0.0, 100.0, 25.0, "2012"),
    "ParametricHighlightSplit": (float, 0.0, 100.0, 75.0, "2012"),
}
# Point-list fields live OUTSIDE CONTRACT on purpose: CONTRACT is strictly
# numeric, field -> (type, min, max, neutral, version), so consumers may
# iterate it as lo <= neutral <= hi. A point list has no numeric range or
# neutral; its format is documented here and validated by validate_settings.
#   name -> description of the accepted value:
#   list of >= 2 points [x, y], each x/y an int 0..255, x strictly ascending
#   (endpoints carry x=0 and x=255).
POINT_FIELDS: dict[str, str] = {
    "ToneCurvePV2012": "RGB composite point curve, [[x, y], ...]",
    "ToneCurvePV2012Red": "Red channel point curve, [[x, y], ...]",
    "ToneCurvePV2012Green": "Green channel point curve, [[x, y], ...]",
    "ToneCurvePV2012Blue": "Blue channel point curve, [[x, y], ...]",
}
# Named curve enum (engine _NAMED_CURVES keys); stored as (str, choices, neutral).
ENUM_FIELDS: dict[str, tuple[tuple[str, ...], str]] = {
    "ToneCurveName2012": (("Linear", "Medium Contrast", "Strong Contrast"), "Linear"),
    "ToneCurveName": (("Linear", "Medium Contrast", "Strong Contrast"), "Linear"),
}
for _band in BANDS:
    for _prop, _fmt in BAND_FIELDS.items():
        _hi = 120.0 if _prop == "Hue" else 100.0
        CONTRACT[_fmt.format(_band)] = (float, -_hi, _hi, 0.0, "2012")
    CONTRACT[f"GrayMixer{_band}"] = (float, -100.0, 100.0, 0.0, "2012")

# Error shape for programmatic consumers (GUI bindings, future IPC):
#   {"error": {"code": str, "message": str, "details": {field: str}}}
ERROR_CODES = ("OUT_OF_RANGE", "UNKNOWN_FIELD", "TYPE_MISMATCH")
# Compatibility policy: additive only; a range/type change or field removal is
# a breaking change and requires a new contract version.
CONTRACT_VERSION = "1.0.0"


def _renderer_fields() -> frozenset:
    """Fields the render engine actually honours (lazy: no import cycle)."""
    from .lrrender import IMPLEMENTED_FIELDS
    return IMPLEMENTED_FIELDS


def unknown_to_renderer() -> set:
    """Fields the contract table claims but the renderer does not honour."""
    return set(CONTRACT) - set(_renderer_fields())


def _validate_point_list(v) -> str | None:
    """Check a point list: >= 2 points [x, y], ints 0..255, x ascending."""
    if not isinstance(v, (list, tuple)):
        return "expected point list"
    if len(v) < 2:
        return "expected at least 2 points"
    prev_x = None
    for pt in v:
        if not isinstance(pt, (list, tuple)) or len(pt) != 2:
            return "expected [x, y] points"
        for c in pt:
            if isinstance(c, bool) or not isinstance(c, int) or not 0 <= c <= 255:
                return f"coordinate {c!r} not an int in 0..255"
        if prev_x is not None and pt[0] <= prev_x:
            return f"x values must be strictly ascending ({prev_x} then {pt[0]})"
        prev_x = pt[0]
    return None


def validate_settings(settings: dict) -> dict | None:
    """Validate a flat settings dict against CONTRACT.

    Returns None when valid, else {"error": {"code", "message", "details"}}.
    Unknown fields and out-of-range values are rejected (strict consumers;
    lrrender.render itself stays lenient for frozen-API reasons).
    Point-list fields (POINT_FIELDS: ToneCurvePV2012 and R/G/B) are validated
    here too, though they live outside CONTRACT.
    """
    details: dict[str, str] = {}
    for k, v in settings.items():
        if k in ENUM_FIELDS:
            if not isinstance(v, str) or v not in ENUM_FIELDS[k][0]:
                details[k] = f"expected one of {ENUM_FIELDS[k][0]}"
            continue
        if k in POINT_FIELDS:
            why = _validate_point_list(v)
            if why:
                details[k] = why
            continue
        if k not in CONTRACT:
            # The renderer honours far more fields than this table lists (white
            # balance, colour grading, split toning, vignette, detail, effects).
            # Calling those "unknown" was a lie; a field the engine implements is
            # accepted here, and only a field nobody implements is rejected.
            if k in _renderer_fields():
                if isinstance(v, bool) or not isinstance(v, (int, float, str)):
                    if not isinstance(v, str):
                        details[k] = "expected number or string"
                continue
            details[k] = "unknown field"
            continue
        typ, lo, hi, _neutral, _ver = CONTRACT[k]
        if typ is float:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                details[k] = "expected number"
            elif lo is not None and not (lo <= float(v) <= hi):
                details[k] = f"value {v} outside [{lo}, {hi}]"
        elif typ is bool and not isinstance(v, bool):
            details[k] = "expected bool"
    if not details:
        return None
    return {"error": {"code": "INVALID_SETTINGS", "message": "settings failed contract validation",
                      "details": details}}
