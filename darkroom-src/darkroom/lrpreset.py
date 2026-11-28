"""Lightroom preset import (.xmp / .lrtemplate) -> normalized adjustment set + import report.

Scope (round R244): parse the two native Lightroom preset formats and classify
every setting separately as parsed / planned_render / planned_render_approx /
skipped(reason). Parsing a setting is NOT rendering it: nothing in this round
renders pixels, and parity with Lightroom output is neither claimed nor
disproven - render fidelity is simply not established yet and gets its own
measured comparison round.

Grounding:
- crs namespace documented by Adobe: https://developer.adobe.com/xmp/docs/xmp-namespaces/crs/
- .xmp is the current format (LR Classic 7.3+, 2018); .lrtemplate is legacy
  (LR4-2017), process versions 1-3, no profiles/AI masks.
- Per-setting honesty pattern follows open importers (e.g. luxforge): carry
  what we can, report the rest with a reason, keep the raw source text.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, asdict
from typing import Any

CRS_NS = "http://ns.adobe.com/camera-raw-settings/1.0/"
RDF_NS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
XMP_NS = "adobe:ns:meta/"

# statuses: planned_render (we intend an equivalent implementation),
# planned_render_approx (documented approximation), skipped (not applied yet;
# reason in REASONS). Rendering is a later round: RENDER_IMPLEMENTED lists the
# fields with actual pixel output today, RENDER_COMPARED the fields measured
# against Lightroom output of the same image+preset. Both are empty this round.
RENDER_IMPLEMENTED: frozenset[str] = frozenset()
RENDER_COMPARED: frozenset[str] = frozenset()
REASONS = {
    "metadata": "preset bookkeeping, not an image setting",
    "needs_external_profile": "references a camera/creative profile (.dcp/.xmp profile) that lives outside the preset file; needs the profile file",
    "proprietary_ai": "computed by Lightroom's proprietary models (adaptive/AI masks); cannot be reproduced from the file",
    "local_adjustment_pending": "local adjustment (brush/gradient); parser keeps the data, render support comes in a later round",
    "lens_database": "needs a lens correction database (lensfun-class); not wired yet",
    "transform_pending": "guided/upright geometry; parser keeps the data, render support comes in a later round",
    "legacy_pv": "legacy process-version (1-3) field; rendered differently even inside modern Lightroom",
    "unrecognized": "not in the known Lightroom field corpus",
}

# field -> (status, reason_or_None, panel, note)
def _m(panel, note=None):
    return ("mapped", None, panel, note)

def _ma(panel, note):
    return ("mapped_approx", None, panel, note)

def _s(reason, panel=None, note=None):
    return ("skipped", reason, panel, note)

FIELD_SPEC: dict[str, tuple[str, str | None, str | None, str | None]] = {
    # --- metadata ---
    "Version": _s("metadata"), "ProcessVersion": _s("metadata"),
    "PresetType": _s("metadata"), "UUID": _s("metadata"), "Name": _s("metadata"),
    "Stubbed": _s("metadata"), "SupportsAmount": _s("metadata"),
    "SupportsMonochrome": _s("metadata"), "SupportsOutputReferred": _s("metadata"),
    "Amount": _s("metadata"), "HasSettings": _s("metadata"), "HasCrop": _s("metadata"),
    "AlreadyApplied": _s("metadata"), "Cluster": _s("metadata"),
    "SupportsAmount2": _s("metadata"), "SupportsColor": _s("metadata"),
    "SupportsHighDynamicRange": _s("metadata"), "SupportsNormalDynamicRange": _s("metadata"),
    "SupportsSceneReferred": _s("metadata"), "CameraModelRestriction": _s("metadata"),
    "Defaults": _s("metadata"), "QuickDevelop": _s("metadata"),
    "Group": _s("metadata"), "ShortName": _s("metadata"), "SortName": _s("metadata"),
    # lrtemplate container keys
    "s": _s("metadata"), "value": _s("metadata"), "settings": _s("metadata"),
    "id": _s("metadata"), "uuid": _s("metadata"), "version": _s("metadata"),
    "type": _s("metadata"), "title": _s("metadata"), "internalName": _s("metadata"),
    # panel-enable flags (legacy lrtemplate gates we can honor)
    "EnableCalibration": _m("basic", "panel gate flag"),
    "EnableColorAdjustments": _m("basic", "panel gate flag"),
    "EnableDetail": _m("basic", "panel gate flag"),
    "EnableEffects": _m("basic", "panel gate flag"),
    "EnableGradientBasedCorrections": _m("basic", "panel gate flag"),
    "EnableCircularGradientBasedCorrections": _m("basic", "panel gate flag"),
    "EnablePaintBasedCorrections": _m("basic", "panel gate flag"),
    "EnableLensCorrections": _m("basic", "panel gate flag"),
    "EnableRetouch": _m("basic", "panel gate flag"),
    "EnableSplitToning": _m("basic", "panel gate flag"),
    "HighlightRecovery": _ma("basic", "PV2010 highlight recovery, approximated"),
    "ShadowTint": _ma("calibration", "legacy name of ShadowsTint"),
    # --- Basic / WB / tone ---
    "WhiteBalance": _m("basic"), "Temperature": _m("basic"), "Tint": _m("basic"),
    "IncrementalTemperature": _m("basic"), "IncrementalTint": _m("basic"),
    "Exposure2012": _m("basic"), "Contrast2012": _m("basic"),
    "Highlights2012": _m("basic"), "Shadows2012": _m("basic"),
    "Whites2012": _m("basic"), "Blacks2012": _m("basic"),
    "Exposure": _ma("basic", "legacy PV2010 exposure, same scale intent"),
    "Contrast": _ma("basic", "legacy PV2010 contrast"),
    "Highlights": _ma("basic", "legacy highlight recovery intent"),
    "Shadows": _ma("basic", "legacy fill-light intent"),
    "Whites": _ma("basic", "legacy white point intent"),
    "Blacks": _ma("basic", "legacy black point intent"),
    "Brightness": _ma("basic", "PV2003/2010-only field, approximated into exposure curve"),
    "Recovery": _ma("basic", "PV2003/2010 highlight recovery, approximated"),
    "FillLight": _ma("basic", "PV2003/2010 fill light, approximated"),
    "AutoTone": _m("basic", "flag: compute auto tone at apply time"),
    "Texture": _m("basic"), "Clarity2012": _m("basic"),
    "Clarity": _ma("basic", "legacy clarity (PV2010), approximated by Clarity2012 logic"),
    "Dehaze": _m("basic"), "Vibrance": _m("basic"), "Saturation": _m("basic"),
    # --- monochrome ---
    "ConvertToGrayscale": _m("basic"),
    # --- HSL / color mixer (8 ranges x 3) ---
    **{f"{kind}Adjustment{color}": _m("hsl")
       for kind in ("Hue", "Saturation", "Luminance")
       for color in ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")},
    # legacy gray mixer targets the same 8 ranges
    **{f"GrayMixer{color}": _m("hsl", "PV2003/2010 grayscale mixer")
       for color in ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")},
    # --- split toning (legacy) / color grading (current) ---
    "SplitToningShadowHue": _m("color_grading"), "SplitToningShadowSaturation": _m("color_grading"),
    "SplitToningHighlightHue": _m("color_grading"), "SplitToningHighlightSaturation": _m("color_grading"),
    "SplitToningBalance": _m("color_grading"),
    "ColorGradeMidtoneHue": _m("color_grading"), "ColorGradeMidtoneSat": _m("color_grading"),
    "ColorGradeMidtoneLum": _m("color_grading"),
    "ColorGradeShadowHue": _m("color_grading"), "ColorGradeShadowSat": _m("color_grading"),
    "ColorGradeShadowLum": _m("color_grading"),
    "ColorGradeHighlightHue": _m("color_grading"), "ColorGradeHighlightSat": _m("color_grading"),
    "ColorGradeHighlightLum": _m("color_grading"),
    "ColorGradeGlobalHue": _m("color_grading"), "ColorGradeGlobalSat": _m("color_grading"),
    "ColorGradeGlobalLum": _m("color_grading"),
    "ColorGradeBlending": _m("color_grading"), "ColorGradeBalanceLum": _m("color_grading"),
    # --- tone curve ---
    "ToneCurveName2012": _m("tone_curve"),
    "ToneCurvePV2012": _m("tone_curve"), "ToneCurvePV2012Red": _m("tone_curve"),
    "ToneCurvePV2012Green": _m("tone_curve"), "ToneCurvePV2012Blue": _m("tone_curve"),
    "ToneCurve": _ma("tone_curve", "legacy point curve, same application"),
    "ToneCurveName": _ma("tone_curve", "legacy named curve"),
    "ParametricDarks": _m("tone_curve"), "ParametricLights": _m("tone_curve"),
    "ParametricShadows": _m("tone_curve"), "ParametricHighlights": _m("tone_curve"),
    "ParametricShadowSplit": _m("tone_curve"), "ParametricHighlightSplit": _m("tone_curve"),
    "ParametricMidtoneSplit": _m("tone_curve"),
    # --- detail ---
    "Sharpness": _m("detail"), "SharpenRadius": _m("detail"),
    "SharpenDetail": _m("detail"), "SharpenEdgeMasking": _m("detail"),
    "LuminanceSmoothing": _m("detail"), "LuminanceNoiseReductionDetail": _m("detail"),
    "LuminanceNoiseReductionContrast": _m("detail"),
    "ColorNoiseReduction": _m("detail"), "ColorNoiseReductionDetail": _m("detail"),
    "ColorNoiseReductionSmoothness": _m("detail"),
    # --- effects ---
    "GrainAmount": _m("effects"), "GrainSize": _m("effects"), "GrainFrequency": _m("effects"),
    "PostCropVignetteAmount": _m("effects"), "PostCropVignetteMidpoint": _m("effects"),
    "PostCropVignetteFeather": _m("effects"), "PostCropVignetteRoundness": _m("effects"),
    "PostCropVignetteStyle": _m("effects"), "PostCropVignetteHighlightContrast": _m("effects"),
    "VignetteAmount": _ma("effects", "pre-crop legacy vignette"), "VignetteMidpoint": _ma("effects", "pre-crop legacy vignette midpoint"),
    "OverrideLookVignette": _m("effects", "flag"),
    "DehazeShadowHue": _s("unrecognized"),  # placeholder guard, removed below if unused
    # --- calibration ---
    "RedHue": _m("calibration"), "RedSaturation": _m("calibration"),
    "GreenHue": _m("calibration"), "GreenSaturation": _m("calibration"),
    "BlueHue": _m("calibration"), "BlueSaturation": _m("calibration"),
    "ShadowsTint": _m("calibration"),
    # --- defringe ---
    "DefringePurpleAmount": _m("detail"), "DefringePurpleHueLo": _m("detail"),
    "DefringePurpleHueHi": _m("detail"), "DefringeGreenAmount": _m("detail"),
    "DefringeGreenHueLo": _m("detail"), "DefringeGreenHueHi": _m("detail"),
    # --- crop / geometry ---
    "CropTop": _m("crop"), "CropBottom": _m("crop"), "CropLeft": _m("crop"),
    "CropRight": _m("crop"), "CropAngle": _m("crop"), "CropConstrainToWarp": _m("crop", "flag"),
    # --- flags we can honor cheaply ---
    "AutoLateralCA": _m("detail", "flag: apply automatic chromatic aberration removal"),
    "AutoShadows": _m("basic", "flag"),
    # --- skipped: external profiles ---
    "Look": _s("needs_external_profile"), "CameraProfile": _s("needs_external_profile"),
    "ProfileName": _s("needs_external_profile"), "CameraProfileDigest": _s("needs_external_profile"),
    "LookTable": _s("needs_external_profile"), "LookParameters": _s("needs_external_profile"),
    # --- skipped: proprietary AI / local adjustments ---
    "MaskGroupBasedCorrections": _s("proprietary_ai"), "Masks": _s("proprietary_ai"),
    "RangeMask": _s("proprietary_ai"),
    "RetouchAreas": _s("local_adjustment_pending"),
    "PaintBasedCorrections": _s("local_adjustment_pending"),
    "GradientBasedCorrections": _s("local_adjustment_pending"),
    "CircularGradientBasedCorrections": _s("local_adjustment_pending"),
    "RedEyeInfo": _s("local_adjustment_pending"),
    # --- skipped: lens / transform ---
    "LensProfileEnable": _s("lens_database"), "LensProfileSetup": _s("lens_database"),
    "LensProfileName": _s("lens_database"), "LensProfileFilename": _s("lens_database"),
    "LensProfileDigest": _s("lens_database"), "LensProfileIsEmbedded": _s("lens_database"),
    "LensManualDistortionAmount": _s("lens_database"),
    "PerspectiveUpright": _s("transform_pending"), "PerspectiveVertical": _s("transform_pending"),
    "PerspectiveHorizontal": _s("transform_pending"), "PerspectiveRotate": _s("transform_pending"),
    "PerspectiveAspect": _s("transform_pending"), "PerspectiveScale": _s("transform_pending"),
    "PerspectiveX": _s("transform_pending"), "PerspectiveY": _s("transform_pending"),
    "UprightVersion": _s("transform_pending"), "UprightCenterMode": _s("transform_pending"),
    "UprightCenterNormX": _s("transform_pending"), "UprightCenterNormY": _s("transform_pending"),
    "UprightFocalMode": _s("transform_pending"), "UprightFocalLength35mm": _s("transform_pending"),
    "UprightPreview": _s("transform_pending"), "UprightTransformCount": _s("transform_pending"),
    "UprightFourSegmentsCount": _s("transform_pending"),
    # --- R245 gap-list additions, grounded in the 1,305-file real-pack corpus ---
    # legacy PV1-3 auto flags: they told LR to compute the value; presets also
    # carry the computed values, so the flags themselves are bookkeeping
    "AutoBrightness": _s("legacy_pv", "basic", "PV1-3 auto flag; computed values are stored alongside"),
    "AutoContrast": _s("legacy_pv", "basic", "PV1-3 auto flag; computed values are stored alongside"),
    "AutoExposure": _s("legacy_pv", "basic", "PV1-3 auto flag; computed values are stored alongside"),
    "AutoGrayscaleMix": _s("legacy_pv", "hsl", "PV1-3 auto flag for the grayscale mixer"),
    # grayscale-mix gate: lrtemplate spelling of ConvertToGrayscale
    "EnableGrayscaleMix": _m("basic", "lrtemplate gate flag for the grayscale mixer, same role as ConvertToGrayscale"),
    # legacy chromatic aberration / defringe
    "ChromaticAberrationB": _ma("detail", "PV2003/2010 blue-yellow CA slider; modern pipeline uses Defringe*"),
    "ChromaticAberrationR": _ma("detail", "PV2003/2010 red-cyan CA slider; modern pipeline uses Defringe*"),
    "Defringe": _ma("detail", "legacy enum (0/1/2); approximates DefringePurple/GreenAmount"),
    # lrtemplate sharpening aliases of the modern Sharpen* names
    "SharpeningRadius": _m("detail", "lrtemplate alias of SharpenRadius"),
    "SharpeningDetail": _m("detail", "lrtemplate alias of SharpenDetail"),
    "SharpeningMasking": _m("detail", "lrtemplate alias of SharpenEdgeMasking"),
    # legacy pre-crop vignette
    "EnableVignettes": _ma("effects", "legacy pre-crop vignette gate flag"),
    "VignetteFeather": _ma("effects", "legacy pre-crop vignette feather"),
    # legacy PV1-3 short HSL names (no 'Adjustment' infix); same 8 ranges
    **{f"{kind}{color}": _m("hsl", f"PV1-3 short name, same target as {kind}Adjustment{color}")
       for kind in ("Hue", "Saturation", "Luminance")
       for color in ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")},
    "LuminanceAdjustmentPink": _ma("hsl", "rare legacy extra color range"),
    "SaturationAdjustmentPink": _ma("hsl", "rare legacy extra color range"),
    "SaturationAdjustmentAll": _ma("hsl", "rare legacy all-ranges saturation"),
    # split-toning / color-grading short aliases seen in the wild
    "HighlightHue": _ma("color_grading", "short alias of ColorGradeHighlightHue / SplitToningHighlightHue"),
    "HighlightSat": _ma("color_grading", "short alias of ColorGradeHighlightSat / SplitToningHighlightSaturation"),
    "MidtoneHue": _ma("color_grading", "short alias of ColorGradeMidtoneHue"),
    "MidtoneSat": _ma("color_grading", "short alias of ColorGradeMidtoneSat"),
    "ShadowHue": _ma("color_grading", "short alias of ColorGradeShadowHue / SplitToningShadowHue"),
    "ShadowSat": _ma("color_grading", "short alias of ColorGradeShadowSat / SplitToningShadowSaturation"),
    "ColorGradeBalance": _m("color_grading"),
    # white balance legacy spelling
    "Temp": _ma("basic", "legacy white-balance temperature spelling"),
    "Treatment": _m("basic", "Color vs Black & White treatment marker"),
    "PointColors": _m("tone_curve", "per-point color refine values for the point curve"),
    "AgTableArchiving_unarchiveMethod": _s("metadata"),
    **{f: _s("legacy_pv", None, "Lightroom beta-era experimental field, never shipped semantics")
       for f in ("ExperimentalLocalContrast", "ExperimentalSharpenAmount", "ExperimentalSharpenDetail",
                 "ExperimentalSharpenEdgeDensity", "ExperimentalSharpenEdgeWidth", "ExperimentalSharpenRadius",
                 "ExperimentalSoftenAmount", "ExperimentalSoftenRadius")},
    # modern fields observed in corpus
    "HDREditMode": _m("basic", "PV15 HDR editing mode flag"),
    "CurveRefineSaturation": _m("tone_curve", "point-curve refine saturation"),
    "ExtendedToneCurveName2012": _m("tone_curve", "extended-range variant"),
    "ExtendedToneCurvePV2012": _m("tone_curve", "extended-range variant"),
    "ExtendedToneCurvePV2012Red": _m("tone_curve", "extended-range variant"),
    "ExtendedToneCurvePV2012Green": _m("tone_curve", "extended-range variant"),
    "ExtendedToneCurvePV2012Blue": _m("tone_curve", "extended-range variant"),
    # local adjustments: lrtemplate correction blocks. Parser keeps the data;
    # brush/gradient render support is a later round, same policy as the xmp
    # *BasedCorrections fields above.
    **{f"Local{f}": _s("local_adjustment_pending", "local")
       for f in ("Brightness", "Clarity", "Contrast", "Exposure", "Saturation", "Sharpness",
                 "ToningHue", "ToningSaturation", "Clarity2012", "Contrast2012", "Defringe",
                 "Exposure2012", "Highlights2012", "LuminanceNoise", "Moire", "Shadows2012",
                 "Temperature", "Tint", "Blacks2012", "Dehaze", "Whites2012")},
    **{f: _s("local_adjustment_pending", "local", "correction-mask bookkeeping/geometry, kept for the render round")
       for f in ("CorrectionActive", "CorrectionAmount", "CorrectionMasks", "CorrectionID",
                 "CorrectionReferenceX", "CorrectionReferenceY", "CorrectionRangeMask",
                 "MaskValue", "MaskID", "What", "FullX", "FullY", "ZeroX", "ZeroY",
                 "Angle", "Bottom", "Feather", "Flipped", "Left", "Midpoint", "Right",
                 "Roundness", "Top", "Type", "ColorAmount", "LumFeather", "LumMax", "LumMin",
                 "DepthFeather", "DepthMax", "DepthMin", "RetouchInfo")},
    # IPTC / EXIF / template bookkeeping, not image settings
    **{f: _s("metadata") for f in (
        "ContactInfo", "Copyright", "Description", "Product", "Header2012", "orientation",
        "AsShotTemperature", "AsShotTint", "RequiresRGBTables", "AgWPGTemplateVersion",
        "snapshot", "styleData", "properties", "templateId", "blob", "contentType",
        "enabled", "func", "image", "namespace", "textRTF",
        "autofillLetterboxing", "autorotate", "borderWidth", "cellSizeLocked",
        "desiredCellSpacingH", "desiredCellSpacingV", "draftModePrinting", "identityPlate",
        "identityPlateActive", "identityPlateColorOverride", "identityPlateColorOverrideColor",
        "identityPlateColorOverrideColorEnabled", "identityPlateColorOverrideEnabled",
        "identityPlateOnEveryImage", "identityPlateOnTop", "identityPlateOpacity",
        "identityPlatePosH", "identityPlatePosV", "identityPlateRotation", "identityPlateScale",
        "identityPlateSelected", "imageBorderColor", "imageSharpening", "imageSharpeningOn",
        "margin_e_bottom", "margin_e_bottom_auto", "margin_e_left", "margin_e_left_auto",
        "margin_e_right", "margin_e_right_auto", "margin_e_top", "margin_e_top_auto",
        "metadataFontSize", "oneImagePerPage", "printCropMarks", "printExtras",
        "printImageBorder", "printMetadataToken", "printOtherInfo", "printPageInfo",
        "printPageNumbers", "printTokenCustomString", "printingProfile", "printingResolution",
        "renderingIntent", "template_cells_h", "template_cells_v", "template_positioning_h",
        "template_positioning_v", "template_size_h", "template_size_v", "template_spacing_h",
        "template_spacing_v", "template_spacing_w", "units", "usePrintingResolution")},
}
FIELD_SPEC.pop("DehazeShadowHue", None)

_HSL_RE = re.compile(r"(Hue|Saturation|Luminance)Adjustment(Red|Orange|Yellow|Green|Aqua|Blue|Purple|Magenta)$")
_GRAY_RE = re.compile(r"GrayMixer(Red|Orange|Yellow|Green|Aqua|Blue|Purple|Magenta)$")


@dataclass
class ImportIssue:
    field: str
    reason: str
    note: str | None = None
    value: Any = None


@dataclass
class ImportReport:
    source_format: str
    name: str | None
    process_version: str | None
    total_fields: int
    mapped: dict[str, list[str]] = field(default_factory=dict)       # panel -> fields
    mapped_approx: dict[str, list[str]] = field(default_factory=dict)
    skipped: list[ImportIssue] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        mapped = {f for fs in self.mapped.values() for f in fs}
        approx = {f for fs in self.mapped_approx.values() for f in fs}
        planned = mapped | approx
        return {
            "source_format": self.source_format,
            "name": self.name,
            "process_version": self.process_version,
            "total_fields": self.total_fields,
            "planned_render_count": len(mapped),
            "planned_render_approx_count": len(approx),
            "skipped_count": len(self.skipped),
            "render_implemented_count": len(planned & RENDER_IMPLEMENTED),
            "render_compared_count": len(planned & RENDER_COMPARED),
        }


def _coerce(text: str) -> Any:
    t = text.strip()
    if t.lower() == "true":
        return True
    if t.lower() == "false":
        return False
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        pass
    return t.strip('"')


def _xmp_li_struct(li) -> Any:
    """One rdf:li: either plain text (point-curve lists) or a structured
    correction/mask record (attrs and/or a nested rdf:Description)."""
    out: dict[str, Any] = {}
    for attr, val in li.attrib.items():
        if attr.startswith(f"{{{CRS_NS}}}"):
            out[attr.split("}", 1)[1]] = _coerce(val)
    desc = li.find(f"{{{RDF_NS}}}Description")
    if desc is not None:
        for attr, val in desc.attrib.items():
            if attr.startswith(f"{{{CRS_NS}}}"):
                out[attr.split("}", 1)[1]] = _coerce(val)
        for child in desc:
            if not child.tag.startswith(f"{{{CRS_NS}}}"):
                continue
            out[child.tag.split("}", 1)[1]] = _xmp_value(child)
    if not out:
        return _coerce(li.text or "")
    return out


def _xmp_value(child) -> Any:
    seq = child.find(f"{{{RDF_NS}}}Seq")
    alt = child.find(f"{{{RDF_NS}}}Alt")
    if seq is not None:
        return [_xmp_li_struct(li) for li in seq.findall(f"{{{RDF_NS}}}li")]
    if alt is not None:
        lis = alt.findall(f"{{{RDF_NS}}}li")
        if lis:
            return _coerce(lis[0].text or "")
        return ""
    # nested struct (e.g. crs:Look with xmpMM-style attrs): keep first-level scalars
    sub = {c.tag.split("}", 1)[1]: _coerce(c.text or "") for c in child if c.text}
    if sub:
        return sub
    if child.text and child.text.strip():
        return _coerce(child.text)
    return ""


def parse_xmp(path: str) -> tuple[dict[str, Any], str]:
    """Parse a Lightroom .xmp preset. Returns (settings, raw_text).

    Only the TOP-LEVEL rdf:Description is flattened into settings. Nested
    Descriptions (local corrections, masks, retouch areas) stay structured
    under their parent field (R246), so e.g. GradientBasedCorrections is a
    list of dicts instead of being silently scattered as flat Local* keys.
    """
    raw = open(path, encoding="utf-8").read()
    root = ET.fromstring(raw)
    settings: dict[str, Any] = {}
    rdf = root.find(f"{{{RDF_NS}}}RDF")
    containers = list(rdf) if rdf is not None else list(root)
    for desc in containers:
        if desc.tag != f"{{{RDF_NS}}}Description":
            continue
        for attr, val in desc.attrib.items():
            if attr.startswith(f"{{{CRS_NS}}}"):
                settings[attr.split("}", 1)[1]] = _coerce(val)
        for child in desc:
            if not child.tag.startswith(f"{{{CRS_NS}}}"):
                continue
            settings[child.tag.split("}", 1)[1]] = _xmp_value(child)
    return settings, raw


_LRT_PAIR = re.compile(r'^\s*"?([A-Za-z0-9_]+)"?\s*=\s*(.+?)\s*,?\s*$', re.M)


# --- structured lrtemplate value parser (R246) ---
# lrtemplate is a Lua-like table: s = { id = ..., value = { Exposure = 0, ...,
# GradientBasedCorrections = { {CorrectionActive = true, ...}, ... } } }.
# A real recursive parser keeps the correction blocks as dicts/lists instead
# of flattening them into unusable strings.
_LRT_KEY = re.compile(r'"?([A-Za-z0-9_]+)"?\s*=')


def _lrt_skip_ws(s: str, i: int) -> int:
    while i < len(s) and s[i] in " \t\r\n":
        i += 1
    return i


def _lrt_parse_value(s: str, i: int) -> tuple[Any, int]:
    i = _lrt_skip_ws(s, i)
    if i < len(s) and s[i] == "{":
        return _lrt_parse_table(s, i)
    if i < len(s) and s[i] == '"':
        out: list[str] = []
        j = i + 1
        while j < len(s) and s[j] != '"':
            if s[j] == "\\" and j + 1 < len(s):
                out.append(s[j + 1])
                j += 2
            else:
                out.append(s[j])
                j += 1
        return "".join(out), j + 1
    m = re.match(r"[^,}\r\n]*", s[i:])
    return _coerce(m.group(0).strip()), i + len(m.group(0))


def _lrt_parse_table(s: str, i: int) -> tuple[Any, int]:
    # s[i] == '{'
    i += 1
    keyed: dict[str, Any] = {}
    arr: list[Any] = []
    while True:
        i = _lrt_skip_ws(s, i)
        if i >= len(s):
            break
        if s[i] == "}":
            i += 1
            break
        m = _LRT_KEY.match(s, i)
        if m:
            val, i = _lrt_parse_value(s, m.end())
            keyed[m.group(1)] = val
        else:
            val, i = _lrt_parse_value(s, i)
            arr.append(val)
        i = _lrt_skip_ws(s, i)
        if i < len(s) and s[i] == ",":
            i += 1
    if keyed and not arr:
        return keyed, i
    if arr and not keyed:
        return arr, i
    if arr and keyed:
        keyed["_items"] = arr
        return keyed, i
    return [], i


def parse_lrtemplate(path: str) -> tuple[dict[str, Any], str]:
    """Parse a legacy .lrtemplate preset. Returns (settings, raw_text).

    Settings come from the inner `value = {...}` table; wrapper keys
    (internalName, title, uuid, ...) are kept at top level. Correction
    blocks stay structured (R246).
    """
    raw = open(path, encoding="utf-8").read()
    top: dict[str, Any] = {}
    i = 0
    while True:
        i = _lrt_skip_ws(raw, i)
        if i >= len(raw):
            break
        m = _LRT_KEY.match(raw, i)
        if not m:
            break
        val, i = _lrt_parse_value(raw, m.end())
        top[m.group(1)] = val
        i = _lrt_skip_ws(raw, i)
        if i < len(raw) and raw[i] == ",":
            i += 1
    root = top.get("s", top)
    settings: dict[str, Any] = {}
    if isinstance(root, dict):
        for k, v in root.items():
            if k == "value" and isinstance(v, dict):
                # most files nest once more as value = { settings = {...} };
                # some put the settings directly in value
                inner = v.get("settings")
                settings.update(inner if isinstance(inner, dict) else v)
            elif k in ("internalName", "title", "type", "uuid", "id", "version"):
                settings.setdefault(k, v)
    return settings, raw


def parse_preset(path: str) -> tuple[dict[str, Any], str, str]:
    """Detect format by content/extension. Returns (settings, raw, fmt)."""
    with open(path, encoding="utf-8") as fh:
        head = fh.read(4096)
    if "<x:xmpmeta" in head or "camera-raw-settings" in head:
        s, raw = parse_xmp(path)
        return s, raw, "xmp"
    s, raw = parse_lrtemplate(path)
    return s, raw, "lrtemplate"


def classify(name: str) -> tuple[str, str | None, str | None, str | None]:
    spec = FIELD_SPEC.get(name)
    if spec:
        return spec
    if _HSL_RE.match(name) or _GRAY_RE.match(name):
        return _m("hsl")
    if name.startswith("_"):
        # Lightroom print/web module template keys (a leading underscore),
        # never develop settings
        return _s("metadata")
    return _s("unrecognized")


def build_import_report(path: str) -> ImportReport:
    settings, _raw, fmt = parse_preset(path)
    rep = ImportReport(
        source_format=fmt,
        name=settings.get("Name") or settings.get("internalName") or settings.get("title"),
        process_version=str(settings.get("ProcessVersion")) if settings.get("ProcessVersion") else None,
        total_fields=len(settings),
    )
    for fname, value in sorted(settings.items()):
        status, reason, panel, note = classify(fname)
        if status == "mapped":
            rep.mapped.setdefault(panel or "misc", []).append(fname)
        elif status == "mapped_approx":
            rep.mapped_approx.setdefault(panel or "misc", []).append(fname)
        else:
            rep.skipped.append(ImportIssue(field=fname, reason=reason or "unrecognized",
                                           note=note, value=value if _is_scalar(value) else None))
    return rep


def _is_scalar(v: Any) -> bool:
    return isinstance(v, (str, int, float, bool)) or v is None


def report_to_json(rep: ImportReport) -> str:
    d = asdict(rep)
    d["summary"] = rep.summary()
    return json.dumps(d, indent=2, ensure_ascii=False)


def normalized_adjustments(path: str) -> dict[str, Any]:
    """Flat {field: value} for every mapped/mapped_approx setting, panel-grouped."""
    settings, _raw, _fmt = parse_preset(path)
    out: dict[str, dict[str, Any]] = {}
    for fname, value in settings.items():
        status, _reason, panel, _note = classify(fname)
        if status in ("mapped", "mapped_approx"):
            out.setdefault(panel or "misc", {})[fname] = value
    return out


# --- bulk import (B4): files, folders and .zip packs -------------------------
import hashlib as _hashlib
import io as _io
import os as _os
import tempfile as _tempfile
import zipfile as _zipfile

PRESET_EXTS = (".xmp", ".lrtemplate")
_BULK_MAX_ENTRY = 4 * 1024 * 1024        # one preset file
_BULK_MAX_TOTAL = 512 * 1024 * 1024      # uncompressed bytes read per call
_BULK_MAX_FILES = 20000
_BULK_MAX_ZIP_DEPTH = 3


@dataclass
class BulkResult:
    items: list = field(default_factory=list)      # (name, settings, fmt)
    failures: list = field(default_factory=list)   # (label, reason)
    duplicates: int = 0
    ignored: int = 0                                # non-preset files (dng, jpg, pdf...)
    cancelled: bool = False

    def summary(self) -> dict[str, int]:
        return {"imported": len(self.items), "failed": len(self.failures),
                "duplicates": self.duplicates, "ignored": self.ignored}


class ImportCancelled(Exception):
    pass


def _tick(state: dict, label: str) -> None:
    cb = state.get("progress")
    if cb is not None:
        state["seen_files"] = state.get("seen_files", 0) + 1
        if state["seen_files"] % 25 == 0:
            cb(state["seen_files"], label)
    cancel = state.get("cancel")
    if cancel is not None and cancel():
        raise ImportCancelled()


def _bulk_parse_bytes(label: str, data: bytes, res: BulkResult, seen: set) -> None:
    h = _hashlib.sha256(data).hexdigest()
    if h in seen:
        res.duplicates += 1
        return
    seen.add(h)
    with _tempfile.TemporaryDirectory() as td:
        ext = ".xmp" if label.lower().endswith(".xmp") else ".lrtemplate"
        p = _os.path.join(td, "p" + ext)
        with open(p, "wb") as fh:
            fh.write(data)
        try:
            settings, _raw, fmt = parse_preset(p)
        except Exception as e:  # malformed source file: report, keep going
            res.failures.append((label, f"{type(e).__name__}: {str(e)[:100]}"))
            return
    if not settings:
        res.failures.append((label, "no develop settings found"))
        return
    stem = _os.path.splitext(_os.path.basename(label.rsplit("!", 1)[-1].replace("\\", "/")))[0]
    res.items.append((stem, dict(settings), fmt))


def _bulk_zip(label: str, data: bytes, res: BulkResult, seen: set, state: dict, depth: int) -> None:
    try:
        zf = _zipfile.ZipFile(_io.BytesIO(data))
    except Exception as e:
        res.failures.append((label, f"bad zip: {type(e).__name__}"))
        return
    with zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            parts = [x for x in name.split("/") if x]
            if name.startswith("/") or ".." in parts or (parts and parts[0].endswith(":")):
                res.failures.append((f"{label}!{name}", "unsafe path skipped"))
                continue
            low = name.lower()
            is_p, is_z = low.endswith(PRESET_EXTS), low.endswith(".zip")
            if not (is_p or is_z):
                res.ignored += 1
                continue
            if state["files"] >= _BULK_MAX_FILES:
                res.failures.append((label, "file limit reached"))
                return
            if info.file_size > (_BULK_MAX_ENTRY if is_p else 64 * 1024 * 1024):
                res.failures.append((f"{label}!{name}", "entry too large"))
                continue
            if state["bytes"] + info.file_size > _BULK_MAX_TOTAL:
                res.failures.append((label, "size limit reached"))
                return
            state["files"] += 1
            state["bytes"] += info.file_size
            _tick(state, name)
            blob = zf.read(info)
            if is_p:
                _bulk_parse_bytes(f"{label}!{name}", blob, res, seen)
            elif depth < _BULK_MAX_ZIP_DEPTH:
                _bulk_zip(f"{label}!{name}", blob, res, seen, state, depth + 1)
            else:
                res.failures.append((f"{label}!{name}", "zip nested too deep"))


def collect_presets(sources, seen: set | None = None, progress=None, cancel=None) -> BulkResult:
    """Read presets from files, folders and .zip packs (nested zips ok).

    Malformed files are reported in `failures` and never stop the batch.
    Identical files (same sha256) are imported once; pass the same `seen`
    set again to skip files already imported into the same library.
    progress(n_files, label) is called every 25 files; cancel() -> bool stops
    the batch early (result keeps what was read so far, res.cancelled=True).
    Nothing is written to disk outside a temporary folder that is removed."""
    res = BulkResult()
    if seen is None:
        seen = set()
    state = {"files": 0, "bytes": 0, "progress": progress, "cancel": cancel}
    try:
        for src in sources:
            src = str(src)
            if _os.path.isdir(src):
                for dp, _dn, fns in _os.walk(src):
                    for fn in sorted(fns):
                        _bulk_one(_os.path.join(dp, fn), res, seen, state)
            else:
                _bulk_one(src, res, seen, state)
    except ImportCancelled:
        res.cancelled = True
    return res


def _bulk_one(path: str, res: BulkResult, seen: set, state: dict) -> None:
    low = path.lower()
    if not low.endswith(PRESET_EXTS + (".zip",)):
        res.ignored += 1
        return
    try:
        if low.endswith(PRESET_EXTS):
            if _os.path.getsize(path) > _BULK_MAX_ENTRY:
                res.failures.append((path, "entry too large"))
                return
            state["files"] += 1
            _tick(state, path)
            with open(path, "rb") as fh:
                _bulk_parse_bytes(path, fh.read(), res, seen)
        elif low.endswith(".zip"):
            with open(path, "rb") as fh:
                _bulk_zip(path, fh.read(), res, seen, state, 1)
        else:
            res.ignored += 1
    except OSError as e:
        res.failures.append((path, f"{type(e).__name__}"))
