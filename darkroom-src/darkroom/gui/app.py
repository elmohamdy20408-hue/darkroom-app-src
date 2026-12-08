"""Elmohamdy Darkroom - desktop GUI (R253 reference rebuild).

Rebuilt against the three Lightroom Classic workspace references provided by the author
(13:34): brand bar with own identity on top (no Adobe assets), Navigator +
Presets left, Histogram + grouped precise controls right, real filmstrip
bottom, and a draggable before/after divider INSIDE the photo viewport.
Brand identity from memory/knowledge/preferences/content-style.md: white and
red with gold emphasis on a dark photo-first canvas; wordmark is styled text
(his ME logo file is not on this build machine - noted in reports).

Everything visible is wired and functional: no decorative inactive panels.
State model (non-destructive): base_settings holds the preset/auto
foundation; the sliders hold basic-panel values; effective = base + sliders,
so round-trip sync is exact. The source photo is never modified. Final UI is
bilingual Arabic + English (grounded requirement from memory); labels are
English pending the Arabic layer.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from PIL import Image
from .. import formats, desktop, projects, library
from PySide6.QtCore import Qt, QSize, QThread, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QMainWindow, QListWidget, QListWidgetItem,
                               QDockWidget, QSlider, QGridLayout, QVBoxLayout,
                               QHBoxLayout, QWidget, QLabel, QPushButton, QGroupBox,
                               QFileDialog, QMessageBox, QToolBar, QStackedWidget,
                               QScrollArea, QFrame, QButtonGroup, QSizePolicy, QLineEdit, QComboBox,
                               QProgressDialog)

from .. import hotfolder, lrrender, lrpreset, auto, persist, exporter, rawio, spotheal, localmask, maskops
lrrender.HIGHLIGHT_PROTECT_DEFAULT = True   # r270: the app renders with the hue-preserving highlight shoulder (white dresses and skies keep detail instead of hard clipping); the library default stays native for fidelity measurement
from ..contract import CONTRACT as CONTRACT_DEFAULTS
from ..ui.hsl_panel import HslPanel
from ..ui.tonecurve_panel import ToneCurvePanel
from .theme import QSS, RED, GOLD
from .widgets import CanvasWidget, HistogramWidget, ToneCurveWidget, to_qpixmap

_PERF = os.environ.get("DARKROOM_PERF_LOG")
def _perf(kind: str, ms: float, **kw):
    """Timing lines for the Windows runner (only when DARKROOM_PERF_LOG is set)."""
    if not _PERF:
        return
    try:
        import time as _t
        with open(_PERF, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(dict(kind=kind, ms=round(ms, 1), t=round(_t.time(), 3), **kw)) + "\n")
    except Exception:
        pass


PROJECT = Path(__file__).resolve().parents[2]
PRESETS_DIR = PROJECT / "presets_lib"

SLIDERS = [
    ("Exposure", "Exposure2012", -300, 300, 0.01),
    ("Contrast", "Contrast2012", -100, 100, 1.0),
    ("Highlights", "Highlights2012", -100, 100, 1.0),
    ("Shadows", "Shadows2012", -100, 100, 1.0),
    ("Whites", "Whites2012", -100, 100, 1.0),
    ("Blacks", "Blacks2012", -100, 100, 1.0),
    ("Texture", "Texture", -100, 100, 1.0),
    ("Clarity", "Clarity2012", -100, 100, 1.0),
    ("Dehaze", "Dehaze", -100, 100, 1.0),
    ("Vibrance", "Vibrance", -100, 100, 1.0),
    ("Saturation", "Saturation", -100, 100, 1.0),
    # Batch 1: GUI controls for engine fields (own implementation, no parity claim)
    ("Temp (K shift)", "TempShift", -3000, 3000, 10.0),
    ("Tint", "Tint", -150, 150, 1.0),
    ("Sharpening", "Sharpness", 0, 150, 1.0),
    ("Luminance NR", "LuminanceSmoothing", 0, 100, 1.0),
    ("Color NR", "ColorNoiseReduction", 0, 100, 1.0),
    ("Grain", "GrainAmount", 0, 100, 1.0),
    ("Vignette", "PostCropVignetteAmount", -100, 100, 1.0),
    # Batch 2: levels, brightness and color balance (hue/saturation per range)
    ("Levels black", "LevelsBlack", 0, 100, 1.0),
    ("Levels white", "LevelsWhite", 0, 100, 1.0),
    ("Levels gamma", "LevelsGamma", -100, 100, 1.0),
    ("Brightness", "Brightness", -100, 100, 1.0),
    ("Shadows hue", "ColorGradeShadowHue", 0, 360, 1.0),
    ("Shadows sat", "ColorGradeShadowSat", 0, 100, 1.0),
    ("Midtones hue", "ColorGradeMidtoneHue", 0, 360, 1.0),
    ("Midtones sat", "ColorGradeMidtoneSat", 0, 100, 1.0),
    ("Highlights hue", "ColorGradeHighlightHue", 0, 360, 1.0),
    ("Highlights sat", "ColorGradeHighlightSat", 0, 100, 1.0),
    # r279 colour plan: full 3-way grading + global wheel, blending/balance, calibration
    ("Shadows lum", "ColorGradeShadowLum", -100, 100, 1.0),
    ("Midtones lum", "ColorGradeMidtoneLum", -100, 100, 1.0),
    ("Highlights lum", "ColorGradeHighlightLum", -100, 100, 1.0),
    ("Global hue", "ColorGradeGlobalHue", 0, 360, 1.0),
    ("Global sat", "ColorGradeGlobalSat", 0, 100, 1.0),
    ("Global lum", "ColorGradeGlobalLum", -100, 100, 1.0),
    ("Grade blending (50 = default)", "GradeBlendShift", -50, 50, 1.0),
    ("Grade balance", "SplitToningBalance", -100, 100, 1.0),
    ("Calib shadows tint", "ShadowsTint", -100, 100, 1.0),
    ("Calib red hue", "RedHue", -100, 100, 1.0),
    ("Calib red sat", "RedSaturation", -100, 100, 1.0),
    ("Calib green hue", "GreenHue", -100, 100, 1.0),
    ("Calib green sat", "GreenSaturation", -100, 100, 1.0),
    ("Calib blue hue", "BlueHue", -100, 100, 1.0),
    ("Calib blue sat", "BlueSaturation", -100, 100, 1.0),
]

PREVIEW_MAX = 1600
PREVIEW_FAST = 480   # long edge while a slider moves or a preset is clicked (measured: preset apply median 215 ms at 720, 93 ms at 480); the full proxy re-renders when idle
THUMB_W, THUMB_H = 92, 62
PRESET_THUMB_W, PRESET_THUMB_H = 64, 43

# Stage-4 fix round: central bilingual catalog for the MainWindow chrome.
# {key: (en, ar)} - every user-visible static string of the main window,
# translated at runtime by _apply_lang(). Numeric readouts keep Western
# digits and neutral units (standard for Arabic photo software); ratio
# tokens ("1:1") are locale-neutral.
UI_STRINGS = {
    "open": ("Open photo", "افتح صورة"),
    "split": ("Before/After split", "مقارنة قبل/بعد"),
    "crop_btn": ("Crop", "اقتصاص"),
    "orig_hold": ("Original (hold)", "الأصل (بالاستمرار)"),
    "export": ("Export", "تصدير"),
    "dock_library": ("Library", "المكتبة"),
    "dock_develop": ("Develop", "التطوير"),
    "dock_filmstrip": ("Filmstrip", "شريط الصور"),
    "navigator": ("N A V I G A T O R", "المستكشف"),
    "presets": ("P R E S E T S", "الإعدادات المسبقة"),
    "history": ("H I S T O R Y", "السجل"),
    "histogram": ("H I S T O G R A M", "المدرج التكراري"),
    "basic": ("B A S I C", "أساسي"),
    "no_photo": ("No photo", "لا توجد صورة"),
    "import_preset": ("Import .xmp / .lrtemplate preset",
                      "استيراد إعداد مسبق \u2066.xmp / .lrtemplate\u2069"),
    "curve_hint": ("Drag points. Double-click adds, right-click removes.",
                   "اسحب النقاط. النقر المزدوج يضيف، النقر بالزر الأيمن يحذف."),
    "aspect": ("Aspect", "نسبة الأبعاد"),
    "aspect_free": ("Free", "حر"),
    "aspect_original": ("Original", "الأصل"),
    "angle": ("Angle", "الزاوية"),
    "apply_crop": ("Apply crop", "تطبيق الاقتصاص"),
    "cancel": ("Cancel", "إلغاء"),
    "analyze": ("Analyze photo", "تحليل الصورة"),
    "apply_proposals": ("Apply proposals", "تطبيق الاقتراحات"),
    "auto_note": ("Auto analyzes and proposes; nothing changes until you apply. Original stays untouched.",
                  "التحليل التلقائي يقترح فقط؛ لا يتغير شيء حتى تطبّق. الأصل يبقى دون تعديل."),
    "auto_applied": ("Applied proposals. Undo last change to revert.\n{}",
                     "تم تطبيق الاقتراحات. التراجع عن آخر تغيير للرجوع.\n{}"),
    "undo_last": ("Undo last change", "تراجع عن آخر تغيير"),
    "copy_adj": ("Copy adjustments", "نسخ التعديلات"),
    "paste_adj": ("Apply copied adjustments", "تطبيق التعديلات المنسوخة"),
    "hist_paste_adj": ("Apply copied adjustments", "تطبيق التعديلات المنسوخة"),
    "status_copied": ("Copied {} adjustment values (global develop settings; crop and local edits are not copied).", "تم نسخ {} قيمة تعديل (الإعدادات العامة فقط؛ لا يُنسخ القص ولا التعديلات الموضعية)."),
    "status_pasted": ("Applied {} copied adjustment values. Undo reverts.", "تم تطبيق {} قيمة منسوخة. التراجع يعيد الحالة."),
    "status_start": ("Open a photo to begin - presets render live thumbnails on your photo.",
                     "افتح صورة للبدء - تعرض الإعدادات المسبقة صوراً مصغّرة حية على صورتك."),
    "status_lang_ar": ("الواجهة العربية (من اليمين إلى اليسار)",
                       "الواجهة العربية (من اليمين إلى اليسار)"),
    "status_lang_en": ("English interface (left to right)",
                       "English interface (left to right)"),
    "hist_import": ("Import", "استيراد"),
    "hist_tone": ("Tone curve", "منحنى الدرجات"),
    "hist_tc_panel": ("Tone curve (parametric/point)", "منحنى الدرجات (بارامتري/نقطي)"),
    "hist_hsl": ("HSL / Color Mixer", "مزج الألوان"),
    "hist_crop": ("Crop", "اقتصاص"),
    "hist_auto": ("Auto apply", "تطبيق تلقائي"),
    "hist_preset": ("Preset: {}", "إعداد مسبق: {}"),
    "status_hist_back": ("History: back to '{}'", "السجل: عودة إلى '{}'"),
    "status_preset": ("Applied preset: {}", "تم تطبيق الإعداد المسبق: {}"),
    "gen_btn": ("Generate new looks...", "توليد إعدادات جديدة..."),
    "gen_title": ("Generate new looks", "توليد إعدادات جديدة"),
    "gen_count": ("How many new looks?", "كم إعدادًا جديدًا؟"),
    "gen_busy": ("Preparing the library (first time only)...", "جاري تجهيز المكتبة (أول مرة فقط)..."),
    "gen_making": ("Generating looks...", "جاري توليد الإعدادات..."),
    "gen_done": ("Added {} new looks to \"{}\" ({} candidates tried).", "تمت إضافة {} إعدادًا جديدًا إلى \"{}\" (تمت تجربة {} مرشحًا)."),
    "gen_none": ("No new look passed the quality and distance checks. Try again (new seed).", "لم ينجح أي إعداد جديد في فحوصات الجودة والتباعد. حاول مرة أخرى."),
    "autolook_btn": ("Auto look for this photo", "اختيار تلقائي لهذه الصورة"),
    "autolook_tip": ("Measures this photo and ranks the presets of the current library view on it; nothing is applied until you click Apply.", "يقيس هذه الصورة ويرتب إعدادات عرض المكتبة الحالي عليها؛ لا يطبق شيئا حتى تضغط تطبيق."),
    "autolook_invent_btn": ("Invent a look for this photo", "ابتكار إعداد لهذه الصورة"),
    "autolook_invent_tip": ("Invents new looks measured on this photo (offline, on this computer) and shows the best three.", "يبتكر إعدادات جديدة مقاسة على هذه الصورة (على هذا الجهاز) ويعرض أفضل ثلاثة."),
    "abatch_btn": ("Auto look for these photos", "اختيار تلقائي لكل هذه الصور"),
    "abatch_tip": ("Picks one coherent look for the selected photos (or all photos in the filmstrip): the set look wins unless a photo would be damaged by it. Nothing is applied until you click Apply to all.", "يختار إعدادا متناسقا للصور المحددة (أو كل صور الشريط): يفوز إعداد المجموعة إلا إذا كان يضر بصورة معينة. لا يطبق شيئا حتى تضغط تطبيق على الكل."),
    "abatch_title": ("Auto look for these photos", "اختيار تلقائي لكل هذه الصور"),
    "abatch_busy": ("Scoring presets on {} photos...", "جاري تقييم الإعدادات على {} صورة..."),
    "abatch_few": ("Open at least two photos first (filmstrip).", "افتح صورتين على الأقل أولا (شريط الصور)."),
    "abatch_head": ("Set look: {}  -  {} of {} photos keep it, {} distinct looks", "إعداد المجموعة: {}  -  {} من {} صور تحتفظ به، {} إعدادات مختلفة"),
    "abatch_apply": ("Apply to all", "تطبيق على الكل"),
    "abatch_done": ("Applied to {} photos; {} already edited were left alone.", "تم التطبيق على {} صورة؛ تُركت {} صورة معدّلة مسبقا."),
    "match_btn": ("Match look from a photo...", "مطابقة الإعداد من صورة مرجعية..."),
    "match_tip": ("Pick a reference photo you like. Darkroom measures its tones and colours and finds develop settings that move this photo toward them (it copies the grade, not the content). You review the result before anything is applied.", "اختر صورة مرجعية تعجبك. يقيس دارك روم ألوانها وإضاءتها ويبحث عن إعدادات تقرّب هذه الصورة منها (ينسخ التدريج لا المحتوى). تراجع النتيجة قبل أي تطبيق."),
    "match_busy": ("Measuring the reference and matching...", "جاري قياس الصورة المرجعية والمطابقة..."),
    "match_pick": ("Choose a reference photo", "اختر صورة مرجعية"),
    "taste_forget": ("Forget my taste", "امسح ذوقي المتعلَّم"),
    "taste_tip": ("Darkroom learns, on this computer only, which looks you accept and how you adjust them, and nudges Auto look rankings toward them. This deletes what it learned.", "يتعلم دارك روم على هذا الجهاز فقط أي الإعدادات تقبلها وكيف تعدلها، ويقرّب ترتيب الاختيار التلقائي منها. هذا الزر يمسح ما تعلمه."),
    "taste_line": ("Taste: {}", "الذوق: {}"),
    "taste_cleared": ("Learned taste deleted.", "تم مسح الذوق المتعلَّم."),
    "autolook_busy": ("Scoring presets on this photo...", "جاري تقييم الإعدادات على الصورة..."),
    "autolook_invent_busy": ("Inventing looks on this photo...", "جاري ابتكار إعدادات على الصورة..."),
    "autolook_title": ("Best presets for this photo", "أفضل الإعدادات لهذه الصورة"),
    "autolook_title_invent": ("Invented for this photo", "مبتكر لهذه الصورة"),
    "autolook_apply": ("Apply", "تطبيق"),
    "autolook_none": ("No presets in the current library view to rank.", "لا توجد إعدادات في عرض المكتبة الحالي لترتيبها."),
    "autolook_capped": ("Ranked the first {} of {} presets in this view.", "تم تقييم أول {} من {} إعدادا في هذا العرض."),
    "autolook_score": ("score {}", "التقييم {}"),
    "hist_autolook": ("Auto look: {}", "اختيار تلقائي: {}"),
    
    "status_zoom_rendering": ("Rendering the full-resolution view...", "جاري تجهيز العرض بالدقة الكاملة..."),
    "status_zoom_on": ("100% view: real pixels. Drag to pan. Double-click or Ctrl+0 to fit.", "عرض 100%: بكسلات حقيقية. اسحب للتحريك. نقر مزدوج أو Ctrl+0 للعودة."),
    "status_zoom_fit": ("Fit to window", "ملائمة النافذة"),
    "status_zoom_toobig": ("100% view is limited to {} MP photos", "عرض 100% محدود بصور حتى {} ميجابكسل"),
    "status_imported": ("Imported preset {} ({} fields).", "تم استيراد الإعداد المسبق {} ({} حقلاً)."),
    "status_crop": ("Crop applied (non-destructive; Undo reverts).",
                    "تم تطبيق الاقتصاص (غير إتلافي؛ التراجع يُرجعه)."),
    "status_exported": ("Exported {} {}x{}{} q{}", "تم تصدير {} {}x{}{} جودة {}"),
    "dlg_open": ("Open photo", "افتح صورة"),
    "save_none": ("Nothing to save: open a photo first", "لا يوجد شيء للحفظ: افتح صورة أولاً"),
    "saved_ok": ("Saved", "تم الحفظ"),
    "proj_restored": ("{n} recent photo(s) restored", "تمت استعادة {n} صورة حديثة"),
    "saved_alt": ("Saved in the Darkroom data folder (the photo's folder is read-only): {}", "تم الحفظ في مجلد بيانات Darkroom (مجلد الصورة للقراءة فقط): {}"),
    "lib_recent": ("Recent presets", "الإعدادات الأخيرة"),
    "lib_fav": ("Favorite presets", "الإعدادات المفضلة"),
    "fav_btn": ("Favorite", "مفضلة"),
    "fav_tip": ("Add or remove the applied preset from Favorites", "إضافة أو إزالة الإعداد الحالي من المفضلة"),
    "fav_none": ("Apply a preset first", "طبّق إعداداً أولاً"),
    "fav_added": ("Added to Favorites: {}", "أضيف إلى المفضلة: {}"),
    "fav_removed": ("Removed from Favorites: {}", "أزيل من المفضلة: {}"),
    "folder_btn": ("Add folder", "إضافة مجلد"),
    "dlg_folder": ("Add a folder of photos (sub-folders included)", "إضافة مجلد صور (مع المجلدات الفرعية)"),
    "no_photos": ("No supported photos found", "لا توجد صور مدعومة"),
    "formats_title": ("Supported formats", "الصيغ المدعومة"),
    "formats_btn": ("Formats", "الصيغ"),
    "shortcut_btn": ("Desktop shortcut", "اختصار سطح المكتب"),
    "shortcut_ok": ("Shortcut created:", "تم إنشاء الاختصار:"),
    "shortcut_fail": ("Shortcut failed:", "فشل إنشاء الاختصار:"),
    "status_imported_many": ("Imported {} presets ({} failed, {} duplicates skipped).", "تم استيراد {} إعدادًا مسبقًا ({} فشل، {} مكرر تم تخطيه)."),
    "btn_cancel": ("Cancel", "إلغاء"),
    "import_progress": ("Reading presets... {} files", "جارٍ قراءة الإعدادات المسبقة... {} ملف"),
    "import_cancelled_kept": ("Import cancelled: kept {} preset(s), {} failed, {} duplicate(s) skipped.", "تم إلغاء الاستيراد: تم الاحتفاظ بـ {} إعداد، فشل {}، تم تخطي {} مكرر."),
    "watch_folder": ("Watch folder...", "راقب مجلداً..."),
    "watch_session": ("New session...", "جلسة جديدة..."),
    "watch_stop": ("Stop watching", "إيقاف المراقبة"),
    "watch_auto": ("Open newest", "افتح الأحدث"),
    "lib_rate": ("Rating", "التقييم"),
    "lib_pick": ("Pick", "مختارة"),
    "lib_reject": ("Reject", "مرفوضة"),
    "lib_unflag": ("Clear flag", "ازالة العلامة"),
    "lib_paste_sel": ("Apply copied adjustments to selected photos", "تطبيق التعديلات المنسوخة على الصور المحددة"),
    "lib_filter_all": ("All photos", "كل الصور"),
    "lib_filter_pick": ("Picks", "المختارة"),
    "lib_filter_not_reject": ("Not rejected", "غير المرفوضة"),
    "lib_filter_reject": ("Rejected", "المرفوضة"),
    "lib_filter_unrated": ("Unrated", "بدون تقييم"),
    "lib_filter_stars": ("{0} stars or more", "{0} نجوم او اكثر"),
    "lib_pasted": ("Applied to {0} photo(s); skipped {1}", "تم التطبيق على {0} صورة؛ تم تخطي {1}"),
    "lib_no_clip": ("Copy adjustments from a photo first (Develop > Copy adjustments).", "انسخ التعديلات من صورة اولا."),
    "lib_none_selected": ("Select one or more photos in the library first.", "حدد صورة او اكثر في المكتبة اولا."),
    "watch_idle": ("Not watching a folder. Hot folder: new photos dropped into the chosen folder appear here (that folder only, subfolders are not watched). No camera control.", "لا يوجد مجلد مراقب. المجلد الساخن: تظهر الصور الجديدة في المجلد المختار (هذا المجلد فقط، المجلدات الفرعية غير مراقبة). بلا تحكم بالكاميرا."),
    "watch_existing": ("Include existing photos", "تضمين الصور الموجودة"),
    "watch_not_opened": ("New photo ready: {} (not opened, you are editing).", "صورة جديدة جاهزة: {} (لم تُفتح، أنت تحرّر الآن)."),
    "watch_retry_giveup": ("Gave up on {} after several tries: {}", "تم التخلي عن {} بعد عدة محاولات: {}"),
    "watch_active": ("Watching: {} (this folder only) | {} new photo(s)", "مراقبة: {} (هذا المجلد فقط) | {} صورة جديدة"),
    "watch_pick": ("Folder to watch", "مجلد المراقبة"),
    "watch_session_root": ("Where to create the session folder", "مكان إنشاء مجلد الجلسة"),
    "watch_session_name": ("Session name", "اسم الجلسة"),
    "layers_title": ("Layers (local edits)", "الطبقات (التعديلات الموضعية)"),
    "layer_gradient": ("Gradient", "تدرج"),
    "layer_brush": ("Brush", "فرشاة"),
    "layer_spot": ("Spot", "بقعة"),
    "layer_clone": ("Clone brush", "فرشاة استنساخ"),
    "layer_delete": ("Delete layer", "حذف الطبقة"),
    "layer_up": ("Up", "أعلى"),
    "layer_down": ("Down", "أسفل"),
    "layer_hide": ("Hide", "إخفاء"),
    "layer_show": ("Show", "إظهار"),
    "layer_hidden": ("hidden", "مخفية"),
    "layer_name_ph": ("Layer name", "اسم الطبقة"),
    "layer_spot_na": ("Spot layers have no opacity or luma range.", "طبقات البقع بلا شفافية أو نطاق سطوع."),
    "import_cancelled": ("Import cancelled.", "تم إلغاء الاستيراد."),
    "import_failed_list": ("{} file(s) could not be imported. See details for the file names.", "تعذّر استيراد {} ملف. راجع التفاصيل لأسماء الملفات."),
    "dlg_import": ("Import preset", "استيراد إعداد مسبق"),
    "lib_default": ("Built-in + imported", "المدمجة + المستوردة"),
    "dlg_import_failed": ("Import failed", "فشل الاستيراد"),
    "dlg_import_body": ("Could not parse preset: {}", "تعذّر تحليل الإعداد المسبق: {}"),
    "selected": ("Selected", "المحدد"),
    "endpoints": ("Endpoints", "الطرفان"),
    "Exposure": ("Exposure", "التعرض"),
    "Contrast": ("Contrast", "التباين"),
    "Highlights": ("Highlights", "الإضاءات"),
    "Shadows": ("Shadows", "الظلال"),
    "Whites": ("Whites", "البياض"),
    "Blacks": ("Blacks", "السواد"),
    "Texture": ("Texture", "الملمس"),
    "Clarity": ("Clarity", "الوضوح"),
    "Dehaze": ("Dehaze", "إزالة الضباب"),
    "Vibrance": ("Vibrance", "الحيوية"),
    "Saturation": ("Saturation", "التشبع"),
    "Temp (K shift)": ("Temp (K shift)", "الحرارة (إزاحة K)"),
    "Tint": ("Tint", "الصبغة"),
    "Sharpening": ("Sharpening", "الحدة"),
    "Luminance NR": ("Luminance NR", "تقليل ضوضاء السطوع"),
    "Color NR": ("Color NR", "تقليل ضوضاء اللون"),
    "Grain": ("Grain", "الحبيبات"),
    "Vignette": ("Vignette", "تظليل الحواف"),
    "Levels black": ("Levels black", "مستوى الأسود"),
    "Levels white": ("Levels white", "مستوى الأبيض"),
    "Levels gamma": ("Levels gamma", "جاما المستويات"),
    "Brightness": ("Brightness", "السطوع"),
    "Shadows hue": ("Shadows hue", "لون الظلال"),
    "Shadows sat": ("Shadows sat", "تشبع الظلال"),
    "Midtones hue": ("Midtones hue", "لون الوسط"),
    "Midtones sat": ("Midtones sat", "تشبع الوسط"),
    "Highlights hue": ("Highlights hue", "لون الإضاءات"),
    "Highlights sat": ("Highlights sat", "تشبع الإضاءات"),
    "Shadows lum": ("Shadows lum", "سطوع الظلال"),
    "Midtones lum": ("Midtones lum", "سطوع الوسط"),
    "Highlights lum": ("Highlights lum", "سطوع الإضاءات"),
    "Global hue": ("Global hue", "اللون العام"),
    "Global sat": ("Global sat", "التشبع العام"),
    "Global lum": ("Global lum", "السطوع العام"),
    "Grade blending (50 = default)": ("Grade blending (50 = default)", "دمج التدرج (50 = الافتراضي)"),
    "Grade balance": ("Grade balance", "توازن التدرج"),
    "Calib shadows tint": ("Calib shadows tint", "معايرة: صبغة الظلال"),
    "Calib red hue": ("Calib red hue", "معايرة: لون الأحمر"),
    "Calib red sat": ("Calib red sat", "معايرة: تشبع الأحمر"),
    "Calib green hue": ("Calib green hue", "معايرة: لون الأخضر"),
    "Calib green sat": ("Calib green sat", "معايرة: تشبع الأخضر"),
    "Calib blue hue": ("Calib blue hue", "معايرة: لون الأزرق"),
    "Calib blue sat": ("Calib blue sat", "معايرة: تشبع الأزرق"),
    "local_gradient": ("Gradient", "تدرج"),
    "local_brush": ("Brush", "فرشاة"),
    "local_spot": ("Spot", "بقعة"),
    "clone_pick": ("Pick clone source", "اختر مصدر الاستنساخ"),
    "clone_source_set": ("Clone source set at ({:.0f}%, {:.0f}%). Paint to clone from there; each stroke keeps the same offset from where it starts.", "تم تحديد مصدر الاستنساخ ({:.0f}%، {:.0f}%). ارسم للاستنساخ منه؛ كل ضربة تحافظ على نفس الإزاحة من نقطة بدايتها."),
    "clone_pick_hint": ("Click the image to set the source (Alt+click with the clone brush does the same).", "انقر على الصورة لتحديد المصدر (Alt+نقر مع فرشاة الاستنساخ يفعل الشيء نفسه)."),
    "local_clone_brush": ("Clone brush", "فرشاة استنساخ"),
    "local_exposure": ("Exposure", "التعرض"),
    "local_clarity": ("Clarity", "الوضوح"),
    "local_saturation": ("Saturation", "التشبع"),
    "local_sharpness": ("Sharpness", "الحدة"),
    "local_contrast": ("Contrast", "التباين"),
    "local_highlights": ("Highlights", "الإضاءات"),
    "local_shadows": ("Shadows", "الظلال"),
    "local_dehaze": ("Dehaze", "إزالة الضباب"),
    "local_opacity": ("Layer opacity", "شفافية الطبقة"),
    "local_luma_min": ("Luma range min", "أدنى سطوع"),
    "local_luma_max": ("Luma range max", "أقصى سطوع"),
    "local_brush_size": ("Brush size", "حجم الفرشاة"),
    "local_spot_mode": ("Spot mode", "وضع البقعة"),
    "local_heal": ("heal", "ترميم"),
    "local_clone": ("clone", "استنساخ"),
    "local_clear": ("Clear local edits", "مسح التعديلات الموضعية"),
    "local_note": ("Gradient applies exposure and clarity only; brush applies all four sliders.",
                   "التدرج يطبق التعرض والوضوح فقط؛ الفرشاة تطبق الأربعة."),
    "mask_kind_color": ("Colour range", "نطاق اللون"),
    "mask_kind_lum": ("Luminosity", "السطوع"),
    "mask_kind_radial": ("Radial", "دائري"),
    "mask_kind_linear": ("Linear", "خطي"),
    "mask_kind_ai": ("AI select", "تحديد ذكي"),
    "mask_ai_grow": ("Expand / contract edge", "توسيع / تقليص الحافة"),
    "mask_ai_feather": ("Feather edge", "تنعيم الحافة"),
    "lens_title": ("Lens correction", "تصحيح العدسة"),
    "lens_enable": ("Enable lens profile", "تفعيل ملف العدسة"),
    "lens_dist": ("Distortion", "التشويه"),
    "lens_ca": ("Colour fringing (CA)", "الحواف الملونة"),
    "lens_vig": ("Vignetting", "التعتيم عند الأطراف"),
    "lens_none": ("No lens profile found in this photo's EXIF (nothing is guessed).", "لا يوجد ملف عدسة في بيانات الصورة (لا يتم التخمين)."),
    "lens_found": ("Profile: {}", "الملف: {}"),
    "hist_lens": ("Lens correction", "تصحيح العدسة"),
    "lens_found_status": ("Lens profile found: {}. Turn it on in Lens correction.", "تم العثور على ملف العدسة: {}. فعّله من تصحيح العدسة."),
    "view_clip": ("Show clipping (J)", "إظهار القص (J)"),
    "view_clip_tip": ("Red = blown highlights, blue = crushed shadows. Preview only, never exported.", "أحمر = إضاءة محروقة، أزرق = ظلال مسحوقة. للمعاينة فقط ولا تُصدَّر."),
    "view_fixclip": ("Fix clipping (one click)", "إصلاح القص (بضغطة واحدة)"),
    "view_fixclip_tip": ("Lowers blown highlights and lifts crushed shadows with the Highlights, Whites, Shadows and Blacks sliders until the clipping overlay clears. One undo step.", "يخفض الإضاءة المحروقة ويرفع الظلال المسحوقة بسلايدرات Highlights وWhites وShadows وBlacks حتى يختفي تحذير القص. خطوة تراجع واحدة."),
    "hist_fix_clip": ("Fix clipping", "إصلاح القص"),
    "fixclip_status": ("Fix clipping: blown {0:.1f}% -> {1:.1f}%, crushed {2:.1f}% -> {3:.1f}%. Undo reverts.", "إصلاح القص: المحروق {0:.1f}% -> {1:.1f}%، المسحوق {2:.1f}% -> {3:.1f}%. التراجع يعيد الحالة."),
    "fixclip_none": ("No clipping to fix.", "لا يوجد قص لإصلاحه."),
    "fixclip_limited": (" (the rest is already pure white/black in the file)", " (الباقي أبيض/أسود خالص في الملف نفسه)"),
    "lib_fixclip": ("Fix clipping", "إصلاح القص"),
    "lib_fixclip_done": ("Fix clipping on {0} photo(s); skipped {1}", "إصلاح القص على {0} صورة؛ تم تخطي {1}"),
    "view_clip_status": ("Clipping: {:.1f}% blown, {:.1f}% crushed", "القص: {:.1f}% محروق، {:.1f}% مسحوق"),
    "wb_pick": ("White balance eyedropper", "قطارة توازن الأبيض"),
    "wb_pick_hint": ("Click something that should be neutral grey or white (not blown out).", "انقر على شيء يجب أن يكون رماديًا أو أبيض محايدًا (غير محروق)."),
    "hist_wb_pick": ("White balance picked", "تم اختيار توازن الأبيض"),
    "wb_pick_done": ("White balance: {} K, tint {}", "توازن الأبيض: {} K، الصبغة {}"),
    "wb_pick_partial": ("White balance set as far as the sliders go ({} K, tint {}); the colour is not fully neutral.", "تم ضبط توازن الأبيض حتى حدود المنزلقات ({} K، الصبغة {})؛ اللون ليس محايدًا تمامًا."),
    "wb_pick_bad": ("Cannot pick there: {}", "لا يمكن الاختيار هنا: {}"),
    "lib_cull": ("Cull mode", "وضع الفرز"),
    "lib_best": ("Best of bursts", "افضل لقطة"),
    "lib_best_tip": ("Finds near-identical shots (bursts) and suggests the sharpest, best-exposed frame of each. Eyes and expressions are not judged. Nothing is changed until you press a button.", "يجد اللقطات المتشابهة ويقترح الاحدّ والافضل اضاءة من كل مجموعة. لا يحكم على العيون او التعابير. لا يتغير شيء الا بعد الضغط على زر."),
    "best_title": ("Best of bursts", "افضل لقطة من كل مجموعة"),
    "best_none": ("No bursts found: every photo looks like a different shot.", "لا توجد لقطات متتابعة متشابهة."),
    "best_pick": ("Best = Pick", "الافضل = اختيار"),
    "best_pick_rej": ("Best = Pick, others = Reject", "الافضل = اختيار والباقي = رفض"),
    "best_head": ("{0} burst(s), {1} photos. Best frame shown for each.", "{0} مجموعة، {1} صورة. تظهر افضل لقطة لكل مجموعة."),
    "lib_cull_tip": ("Full-screen culling: one photo at a time, keys only. Shows a focus score.", "فرز بملء الشاشة: صورة واحدة كل مرة بالمفاتيح فقط. يعرض درجة الحدة."),
    "mask_ai_snap": ("Snap edge to image", "الصاق الحافة بحواف الصورة"),
    "mask_ai_click": ("Click object to select", "انقر على العنصر لتحديده"),
    "mask_ai_note": ("Local AI (MobileSAM), runs on this computer only. Click an object; each click adds one component using Add / Subtract / Intersect.",
                     "ذكاء محلي (MobileSAM) يعمل على هذا الجهاز فقط. انقر على عنصر؛ كل نقرة تضيف مكونا حسب اضافة / طرح / تقاطع."),
    "mask_ai_busy": ("AI select: working (first click loads the model)...", "التحديد الذكي: جار العمل..."),
    "mask_ai_missing": ("AI select is not available in this build: ", "التحديد الذكي غير متاح في هذا الاصدار: "),
    "mask_op_add": ("Add", "إضافة"),
    "mask_op_sub": ("Subtract", "طرح"),
    "mask_op_int": ("Intersect", "تقاطع"),
    "mask_invert": ("Invert", "عكس"),
    "mask_show": ("Show mask", "اظهار القناع"),
    "mask_pick": ("Pick colour from image", "التقاط اللون من الصورة"),
    "mask_add_comp": ("Add component", "إضافة مكون"),
    "mask_add_skin": ("Auto skin", "بشرة تلقائي"),
    "mask_add_hair": ("Auto hair", "شعر تلقائي"),
    "mask_add_clothes": ("Auto clothes", "ملابس تلقائي"),
    "mask_add_sky": ("Auto sky", "سماء تلقائي"),
    "mask_sky_dl_title": ("Model download", "تنزيل النموذج"),
    "mask_model_dl_body": ("Auto %s uses a model that is not in this build. It is a one-time download of %.1f MB, checked with SHA-256 and cached.\n\nDownload it now?", "ماسك %s يستخدم نموذجًا غير موجود في هذه النسخة. التنزيل مرة واحدة فقط بحجم %.1f ميجابايت، ويُتحقق منه بـ SHA-256 ويُحفظ.\n\nتنزّله الآن؟"),
    "mask_sky_dl_body": ("Auto sky uses a sky-segmentation model that is not bundled. It is a one-time download of %.0f MB, checked with SHA-256 and cached, so it never downloads twice.\n\nDownload it now?", "ماسك السماء التلقائي يستخدم نموذجًا غير مضمّن. التنزيل مرة واحدة فقط بحجم %.0f ميجابايت، ويُتحقق منه بـ SHA-256 ويُحفظ، فلا يُنزّل مرتين.\n\nتنزّله الآن؟"),
    "mask_remove_comp": ("Remove last", "حذف الأخير"),
    "mask_create": ("Create mask layer", "إنشاء طبقة قناع"),
    "mask_hue": ("Hue", "الصبغة"),
    "mask_hue_range": ("Hue range", "نطاق الصبغة"),
    "mask_sat_min": ("Saturation min", "أدنى تشبع"),
    "mask_sat_max": ("Saturation max", "أقصى تشبع"),
    "mask_lum_lo": ("Luminosity from", "السطوع من"),
    "mask_lum_hi": ("Luminosity to", "السطوع إلى"),
    "mask_cx": ("Centre X", "المركز س"),
    "mask_cy": ("Centre Y", "المركز ص"),
    "mask_size": ("Size", "الحجم"),
    "mask_feather": ("Feather", "التنعيم"),
    "mask_angle": ("Angle", "الزاوية"),
    "mask_pos": ("Position", "الموضع"),
    "mask_width": ("Transition width", "عرض الانتقال"),
    "mask_pending": ("Components (combined in order)", "المكونات (تدمج بالترتيب)"),
    "mask_note": ("Set the Local sliders above first: the mask layer applies them through the mask.",
                  "اضبط منزلقات الموضعي أعلاه اولا: طبقة القناع تطبقها عبر القناع."),
    "shadow_none": ("No shadow", "بدون ظل"),
    "shadow_opacity": ("Shadow opacity", "شفافية الظل"),
    "shadow_scale": ("Shadow scale", "حجم الظل"),
    "shadow_x": ("Shadow move left / right", "تحريك الظل يمين / يسار"),
    "shadow_y": ("Shadow move up / down", "تحريك الظل فوق / تحت"),
    "shadow_note": ("Pick a shadow from the list. It is multiplied over the photo (dark areas only darken), moves with the sliders, saves with the edit and is part of the export.",
                    "اختر ظلا من القائمة. يضرب فوق الصورة (يغمق فقط)، يتحرك بالمنزلقات، يحفظ مع التعديل ويدخل في التصدير."),
    "mask_need_adjust": ("Set at least one Local slider first; nothing added.", "اضبط منزلقا موضعيا واحدا على الاقل؛ لم تتم الاضافة."),
}


def ui_tr(key: str, lang: str = "en") -> str:
    en, ar = UI_STRINGS[key]
    return ar if lang == "ar" else en


# Stable, language-independent history entry kinds. Every decision (autosave
# guard, is-this-the-import-entry, undo/redo identity, sidecar write) uses
# these keys, never the translated display text, so labels may be translated
# freely without changing behaviour.
HIST_IMPORT = "hist_import"


def _collapsible(box: QGroupBox, open_: bool):
    box.setCheckable(True)
    box.setChecked(open_)
    kids = [c for c in box.children() if isinstance(c, QWidget)]
    def _sync(on):
        for c in kids:
            c.setVisible(on)
        lay = box.layout()
        if lay is not None:
            lay.activate()
        box.adjustSize()
    box.toggled.connect(_sync)
    _sync(open_)
    return box


def _letterbox(img: Image.Image, w: int, h: int, fill=(10, 10, 10)) -> Image.Image:
    r = min(w / img.width, h / img.height)
    nw, nh = max(int(img.width * r), 1), max(int(img.height * r), 1)
    out = Image.new("RGB", (w, h), fill)
    out.paste(img.resize((nw, nh), Image.BILINEAR), ((w - nw) // 2, (h - nh) // 2))
    return out


class _ValueEdit(QLineEdit):
    """Typed numeric entry: click and type an exact value, Enter commits."""

    def __init__(self):
        super().__init__("0")
        self.setObjectName("value")
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setFixedWidth(48)
        self.setFrame(False)


class _SliderRow(QWidget):
    """Label + slider + typed numeric entry; double-click the name resets."""

    def __init__(self, label, field, lo, hi, scale, on_change, on_commit=None):
        super().__init__()
        self.field, self.scale = field, scale
        lay = QGridLayout(self)
        lay.setContentsMargins(4, 1, 4, 1)
        lay.setHorizontalSpacing(8)
        self.name = QLabel(label)
        self.name.setAccessibleName(f"{label} label")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setAccessibleName(f"{label} slider")
        self.slider.setRange(lo, hi)
        self.slider.setValue(0)
        self.value = _ValueEdit()
        self.value.setAccessibleName(f"{label} value")
        self.value.editingFinished.connect(self._typed)
        lay.addWidget(self.name, 0, 0)
        lay.addWidget(self.value, 0, 1)
        lay.addWidget(self.slider, 1, 0, 1, 2)
        lay.setColumnStretch(0, 1)
        self.slider.valueChanged.connect(self._changed)
        self._on_change = on_change
        self._on_commit = on_commit
        if on_commit is not None:
            self.slider.sliderReleased.connect(self._commit)
        self._typed_live = False

    def _commit(self):
        if self._on_commit is not None:
            self._on_commit(self)

    def _fmt(self, raw):
        v = raw * self.scale
        text = f"{v:.2f}".rstrip("0").rstrip(".") if self.scale < 1 else str(int(round(v)))
        return ("+" + text) if v > 0 else text

    def _changed(self, raw):
        if not self._typed_live:
            self.value.setText(self._fmt(raw))
        self._on_change()

    def _typed(self):
        """Commit a typed value: accepts '+12', '-1.5', clamps to range."""
        try:
            v = float(self.value.text().replace("+", "", 1))
        except ValueError:
            self.value.setText(self._fmt(self.slider.value()))
            return
        raw = int(round(v / self.scale))
        raw = max(self.slider.minimum(), min(self.slider.maximum(), raw))
        self._typed_live = True
        self.slider.setValue(raw)
        self._typed_live = False
        self.value.setText(self._fmt(raw))
        self._commit()

    def mouseDoubleClickEvent(self, _e):
        self.set_engine_value(0)
        self._on_change()
        self._commit()

    def set_engine_value(self, v):
        try:
            raw = int(round(float(v) / self.scale))
        except (TypeError, ValueError):
            raw = 0
        self.slider.blockSignals(True)
        self.slider.setValue(max(self.slider.minimum(), min(self.slider.maximum(), raw)))
        self.value.setText(self._fmt(self.slider.value()))
        self.slider.blockSignals(False)

    def engine_value(self):
        return self.slider.value() * self.scale


_LIVE_IMPORT_WORKERS = set()  # keeps a running worker alive if its window is deleted mid-import


class _PresetImportWorker(QThread):
    """Reads and parses presets off the GUI thread. Emits progress and the result."""
    progress = Signal(int, str)
    done = Signal(object)

    def __init__(self, paths, seen, parent=None):
        super().__init__(parent)
        self._paths, self._seen = list(paths), seen
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        res = lrpreset.collect_presets(self._paths, seen=self._seen,
                                       progress=lambda n, label: self.progress.emit(n, label),
                                       cancel=lambda: self._cancel)
        self.done.emit(res)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Elmohamdy Darkroom")
        self.resize(1500, 950)
        self.setMinimumSize(960, 600)  # R258: fits 1024x768 desktops; responsive docks do the rest
        self.source: Image.Image | None = None
        self.source_path: str | None = None
        self.base_settings: dict = {}
        self.crop_settings: dict = {}
        self._pre_crop: dict = {}
        self._undo: list = []
        self._history: list[tuple[str, dict]] = []
        self._history_keys: list[tuple[str | None, tuple]] = []
        self._current_preset = None
        self._unsaved_reason = None
        self._presets: list[tuple[str, dict]] = []
        self._pending_auto = None
        self._thumb_base: Image.Image | None = None
        self._photos: list[str] = []

        self._build_header()
        self._build_center()
        self._build_docks()
        self._build_toolbar()
        self._load_presets()
        self._compact = None
        self._apply_responsive()
        self.statusBar().showMessage(ui_tr("status_start", getattr(self, "lang", "en")))

    # ---- responsive layout (R258, additive) ---------------------------
    # Below COMPACT_W the docks shrink and the left panel's tall minimums
    # relax, so a 1024x768 desktop keeps every control visible/reachable;
    # at/above it the R257 geometry is restored exactly. Triggered by real
    # resizes only (window clamps, user drags, smoke sizing), never hidden.
    COMPACT_W = 1240

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply_responsive()

    def _apply_responsive(self):
        if getattr(self, "navigator", None) is None:
            return  # resize during early __init__, before docks exist
        compact = self.width() < self.COMPACT_W
        if compact == self._compact:
            return
        self._compact = compact
        dock_l = self.findChild(QDockWidget, "leftDock")
        dock_r = self.findChild(QDockWidget, "rightDock")
        if dock_l and dock_r:
            self.resizeDocks([dock_l, dock_r], [210, 240] if compact else [260, 300], Qt.Horizontal)
        self.navigator.setMinimumHeight(64 if compact else 90)
        self.preset_list.setMinimumHeight(120 if compact else 170)
        self.history_list.setMinimumHeight(40 if compact else 56)
        # Compact header: keep the ELMOHAMDY DARKROOM wordmark, hide the
        # decorative owner/rule so all 5 Main actions stay directly visible
        # (no overflow popup needed) down to 1024-class widths.
        owner = self.findChild(QLabel, "brandOwner")
        rule = self.findChild(QFrame, "brandRule")
        if owner:
            owner.setVisible(not compact)
        if rule:
            rule.setVisible(not compact)

    # ---- layout --------------------------------------------------------
    def _build_header(self):
        bar = QToolBar("Brand")
        bar.setMovable(False)
        bar.setFloatable(False)
        self.addToolBar(Qt.TopToolBarArea, bar)
        w = QWidget(); lay = QHBoxLayout(w)
        lay.setContentsMargins(4, 2, 4, 2)
        name = QLabel("ELMOHAMDY"); name.setObjectName("brandName")
        sub = QLabel("DARKROOM"); sub.setObjectName("brandSub")
        owner = QLabel("by Mahmoud Elmohamdy"); owner.setObjectName("brandOwner")
        lay.addWidget(name); lay.addWidget(sub)
        rule = QFrame(); rule.setObjectName("brandRule"); rule.setFixedWidth(20)
        lay.addSpacing(4); lay.addWidget(rule); lay.addSpacing(4); lay.addWidget(owner)
        lay.addStretch(1)
        bar.addWidget(w)

        mods = QToolBar("Modules")
        mods.setMovable(False); mods.setFloatable(False)
        self.addToolBar(Qt.TopToolBarArea, mods)
        self._mod_group = QButtonGroup(self)
        self._mod_group.setExclusive(True)
        self._mod_buttons = {}
        # Stable lookup keys stay "LIBRARY"/"DEVELOP"; the catalog key is kept
        # separately so retranslation never depends on display text.
        self._mod_catalog = {"LIBRARY": "dock_library", "DEVELOP": "dock_develop"}
        for i, (stable, m) in enumerate((("LIBRARY", "dock_library"), ("DEVELOP", "dock_develop"))):
            b = QPushButton(ui_tr(m, getattr(self, "lang", "en")))
            b.setCheckable(True)
            b.setObjectName("accent" if i == 1 else "")
            b.setChecked(i == 1)
            b.clicked.connect(lambda _c, idx=i: self._switch_module(idx))
            self._mod_group.addButton(b, i)
            mods.addWidget(b)
            self._mod_buttons[stable] = b
        spacer = QWidget(); spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        mods.addWidget(spacer)

    def _build_center(self):
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        # Library: real grid of opened photos
        self.library_grid = QListWidget()
        self.library_grid.setViewMode(QListWidget.IconMode)
        self.library_grid.setIconSize(QSize(200, 134))
        self.library_grid.setGridSize(QSize(230, 180))
        self.library_grid.setResizeMode(QListWidget.Adjust)
        self.library_grid.setMovement(QListWidget.Static)
        self.library_grid.setWordWrap(True)
        self.library_grid.itemDoubleClicked.connect(self._library_open)
        _lib = QWidget()
        _lv = QVBoxLayout(_lib); _lv.setContentsMargins(0, 0, 0, 0)
        _wr = QHBoxLayout()
        self._watch_tr = []
        for _attr, _k, _slot in (("watch_btn", "watch_folder", self._watch_pick), ("session_btn", "watch_session", self._watch_new_session),
                                 ("watch_stop_btn", "watch_stop", self._watch_stop)):
            _b = QPushButton(ui_tr(_k, getattr(self, "lang", "en")))
            _b.setObjectName(_attr)
            _b.clicked.connect(_slot)
            self._watch_tr.append((_b, _k))
            setattr(self, _attr, _b)
            _wr.addWidget(_b)
        self.watch_stop_btn.setEnabled(False)
        self.watch_auto_chk = QPushButton(ui_tr("watch_auto", getattr(self, "lang", "en")))
        self.watch_auto_chk.setObjectName("watchAuto"); self.watch_auto_chk.setCheckable(True)
        self._watch_tr.append((self.watch_auto_chk, "watch_auto"))
        _wr.addWidget(self.watch_auto_chk)
        self.watch_existing_chk = QPushButton(ui_tr("watch_existing", getattr(self, "lang", "en")))
        self.watch_existing_chk.setObjectName("watchExisting"); self.watch_existing_chk.setCheckable(True)
        self._watch_tr.append((self.watch_existing_chk, "watch_existing"))
        _wr.addWidget(self.watch_existing_chk)
        self._hot_tries = {}
        _wr.addStretch(1)
        _lv.addLayout(_wr)
        self.watch_label = QLabel(ui_tr("watch_idle", getattr(self, "lang", "en")))
        self.watch_label.setObjectName("hint"); self.watch_label.setWordWrap(True)
        _lv.addWidget(self.watch_label)
        self.library_grid.setSelectionMode(QListWidget.ExtendedSelection)
        _rr = QHBoxLayout()
        self.lib_rating_combo = QComboBox(); self.lib_rating_combo.setObjectName("libRating"); self.lib_rating_combo.setAccessibleName("Library rating")
        for _n in range(6):
            self.lib_rating_combo.addItem(("\u2605" * _n) if _n else "\u2606 0", _n)
        self.lib_rating_combo.activated.connect(lambda i: self._lib_set_rating(self.lib_rating_combo.itemData(i)))
        self.lib_pick_btn = QPushButton(ui_tr("lib_pick", getattr(self, "lang", "en"))); self.lib_pick_btn.setObjectName("libPick"); self.lib_pick_btn.setAccessibleName("Library pick")
        self.lib_reject_btn = QPushButton(ui_tr("lib_reject", getattr(self, "lang", "en"))); self.lib_reject_btn.setObjectName("libReject"); self.lib_reject_btn.setAccessibleName("Library reject")
        self.lib_unflag_btn = QPushButton(ui_tr("lib_unflag", getattr(self, "lang", "en"))); self.lib_unflag_btn.setObjectName("libUnflag"); self.lib_unflag_btn.setAccessibleName("Library clear flag")
        self.lib_pick_btn.clicked.connect(lambda: self._lib_set_flag("pick")); self.lib_reject_btn.clicked.connect(lambda: self._lib_set_flag("reject"))
        self.lib_unflag_btn.clicked.connect(lambda: self._lib_set_flag(""))
        self._lib_tr = [(self.lib_pick_btn, "lib_pick"), (self.lib_reject_btn, "lib_reject"), (self.lib_unflag_btn, "lib_unflag")]
        _rr.addWidget(self.lib_rating_combo); _rr.addWidget(self.lib_pick_btn); _rr.addWidget(self.lib_reject_btn); _rr.addWidget(self.lib_unflag_btn)
        _lv.addLayout(_rr)
        _fr = QHBoxLayout()
        self.lib_filter_combo = QComboBox(); self.lib_filter_combo.setObjectName("libFilter"); self.lib_filter_combo.setAccessibleName("Library filter")
        self.lib_filter_combo.currentIndexChanged.connect(self._lib_apply_filter)
        self.lib_paste_sel_btn = QPushButton(ui_tr("lib_paste_sel", getattr(self, "lang", "en"))); self.lib_paste_sel_btn.setObjectName("libPasteSel")
        self.lib_paste_sel_btn.setAccessibleName("Apply copied adjustments to selected photos"); self.lib_paste_sel_btn.clicked.connect(self._lib_paste_selected)
        self._lib_tr.append((self.lib_paste_sel_btn, "lib_paste_sel"))
        _fr.addWidget(self.lib_filter_combo, 1); _fr.addWidget(self.lib_paste_sel_btn)
        self.lib_cull_btn = QPushButton(ui_tr("lib_cull", getattr(self, "lang", "en"))); self.lib_cull_btn.setObjectName("libCull")
        self.lib_cull_btn.setToolTip(ui_tr("lib_cull_tip", getattr(self, "lang", "en"))); self.lib_cull_btn.clicked.connect(self._open_cull)
        self._lib_tr.append((self.lib_cull_btn, "lib_cull"))
        _fr.addWidget(self.lib_cull_btn)
        self.lib_best_btn = QPushButton(ui_tr("lib_best", getattr(self, "lang", "en"))); self.lib_best_btn.setObjectName("libBest")
        self.lib_best_btn.setToolTip(ui_tr("lib_best_tip", getattr(self, "lang", "en"))); self.lib_best_btn.clicked.connect(self._best_of)
        self._lib_tr.append((self.lib_best_btn, "lib_best"))
        _fr.addWidget(self.lib_best_btn)
        self.lib_fixclip_btn = QPushButton(ui_tr("lib_fixclip", getattr(self, "lang", "en"))); self.lib_fixclip_btn.setObjectName("libFixClip")
        self.lib_fixclip_btn.setToolTip(ui_tr("view_fixclip_tip", getattr(self, "lang", "en"))); self.lib_fixclip_btn.clicked.connect(self._lib_fix_clipping)
        self._lib_tr.append((self.lib_fixclip_btn, "lib_fixclip"))
        _fr.addWidget(self.lib_fixclip_btn)
        _lv.addLayout(_fr)
        self._lib_fill_filter_combo()
        _lv.addWidget(self.library_grid, 1)
        self._hot = None
        self._hot_new = 0
        from PySide6.QtCore import QTimer as _QTm
        self._hot_timer = _QTm(self); self._hot_timer.setInterval(1000)
        self._hot_timer.timeout.connect(self._watch_poll)
        self.stack.addWidget(_lib)
        # Develop: canvas with in-viewport before/after divider
        self.canvas = CanvasWidget()
        self.canvas.on_local_gesture = self._local_gesture
        self.stack.addWidget(self.canvas)
        self.stack.setCurrentIndex(1)

    def _switch_module(self, idx: int):
        self.stack.setCurrentIndex(idx)
        develop = (idx == 1) and self.source is not None
        if hasattr(self, "_develop_panel"):
            self._develop_panel.setEnabled(develop)
        for b in (getattr(self, "split_btn", None), getattr(self, "compare_btn", None), getattr(self, "crop_btn", None)):
            if b is not None:
                b.setEnabled(develop)
        for i, b in enumerate(self._mod_group.buttons()):
            b.setObjectName("accent" if i == idx else "")
            b.style().unpolish(b)
            b.style().polish(b)

    def _build_toolbar(self):
        tb = QToolBar("Main")
        tb.setMovable(False)
        self.addToolBar(Qt.TopToolBarArea, tb)
        # QAction-based so the toolbar overflow chevron (>>) exposes every action
        # on narrow windows; addWidget items are clipped without a usable popup.
        # self.*_btn point at the QToolButton instances so setEnabled/setChecked
        # and pressed/released (hold) semantics are unchanged.
        from PySide6.QtGui import QAction
        def _mk(text, obj=None, checkable=False):
            a = QAction(text, self)
            a.setCheckable(checkable)
            tb.addAction(a)
            b = tb.widgetForAction(a)
            if obj:
                b.setObjectName(obj)
            b.setMinimumWidth(b.sizeHint().width())  # keep full text visible when space allows
            return a, b
        open_a, _ob = _mk(ui_tr("open", getattr(self, "lang", "en")), "accent")
        self._tb = {"open": open_a}
        open_a.triggered.connect(self._open_dialog)
        split_a, self.split_btn = _mk(ui_tr("split", getattr(self, "lang", "en")), checkable=True)
        self._tb["split"] = split_a
        split_a.toggled.connect(self._toggle_split)
        crop_a, self.crop_btn = _mk(ui_tr("crop_btn", getattr(self, "lang", "en")), checkable=True)
        self._tb["crop_btn"] = crop_a
        crop_a.toggled.connect(self._crop_toggled)
        _cmp_a, self.compare_btn = _mk(ui_tr("orig_hold", getattr(self, "lang", "en")))
        self._tb["orig_hold"] = _cmp_a
        self.compare_btn.pressed.connect(self._before_on)
        self.compare_btn.released.connect(self._before_off)
        export_a, _eb = _mk(ui_tr("export", getattr(self, "lang", "en")))
        self._tb["export"] = export_a
        export_a.triggered.connect(self._export)
        for _b in (self.split_btn, self.crop_btn, self.compare_btn):
            _b.setEnabled(False)

        # Stage-4 fix round: the bilingual toggle lives in the STATUS BAR, not
        # the toolbar - the toolbar keeps exactly the 5 required actions so
        # 960x600 and 1008x697 never overflow or displace one.
        # Real strings via panel set_lang methods; RTL mirroring by layout
        # direction on the whole window.
        self.lang = "en"
        self.lang_btn = QPushButton("AR / EN")
        self.lang_btn.setObjectName("lang")
        self.lang_btn.setToolTip("Arabic / English")
        self.lang_btn.setCursor(Qt.PointingHandCursor)
        self.lang_btn.setFlat(True)
        self.lang_btn.setAutoDefault(False)
        self.lang_btn.clicked.connect(self._toggle_lang)
        sb = self.statusBar()
        sb.addPermanentWidget(self.lang_btn)
        self.folder_btn = QPushButton("Add folder")
        self.folder_btn.setObjectName("folder_btn")
        self.folder_btn.setFlat(True); self.folder_btn.setAutoDefault(False)
        self.folder_btn.setCursor(Qt.PointingHandCursor)
        self.folder_btn.clicked.connect(self._add_folder)
        sb.addPermanentWidget(self.folder_btn)
        self.formats_btn = QPushButton("Formats")
        self.formats_btn.setObjectName("formats_btn")
        self.formats_btn.setFlat(True); self.formats_btn.setAutoDefault(False)
        self.formats_btn.setCursor(Qt.PointingHandCursor)
        self.formats_btn.clicked.connect(self._show_formats)
        sb.addPermanentWidget(self.formats_btn)
        self.shortcut_btn = QPushButton("Desktop shortcut")
        self.shortcut_btn.setObjectName("shortcut_btn")
        self.shortcut_btn.setFlat(True); self.shortcut_btn.setAutoDefault(False)
        self.shortcut_btn.setCursor(Qt.PointingHandCursor)
        self.shortcut_btn.clicked.connect(self._make_shortcut)
        import sys as _sys_sc
        if _sys_sc.platform == "win32":
            sb.addPermanentWidget(self.shortcut_btn)
        else:   # r267: the desktop shortcut is a Windows .lnk feature; on macOS/Linux the button is not shown at all
            self.shortcut_btn.setVisible(False)
        self.setAcceptDrops(True)
        from PySide6.QtGui import QShortcut, QKeySequence
        self._save_sc = QShortcut(QKeySequence("Ctrl+S"), self); self._save_sc.activated.connect(self._save_now)
        self._lib_scs = []
        for _w in (self.library_grid, self.filmstrip):   # plain keys only while the library or filmstrip has focus
            for _k in range(6):
                _sc = QShortcut(QKeySequence(str(_k)), _w); _sc.setContext(Qt.WidgetShortcut); _sc.activated.connect(lambda n=_k: self._lib_set_rating(n)); self._lib_scs.append(_sc)
            for _k, _f in (("P", "pick"), ("X", "reject"), ("U", "")):
                _sc = QShortcut(QKeySequence(_k), _w); _sc.setContext(Qt.WidgetShortcut); _sc.activated.connect(lambda f=_f: self._lib_set_flag(f)); self._lib_scs.append(_sc)
        self._z100_sc = QShortcut(QKeySequence("Ctrl+1"), self); self._z100_sc.activated.connect(lambda: self._toggle_zoom100(True))
        self._zfit_sc = QShortcut(QKeySequence("Ctrl+0"), self); self._zfit_sc.activated.connect(lambda: self._toggle_zoom100(False))
        self.canvas.on_zoom_double_click = self._toggle_zoom100
        self.save_btn = QPushButton("Save"); self.save_btn.setObjectName("save_btn"); self.save_btn.setFlat(True)
        self.save_btn.setAutoDefault(False); self.save_btn.setCursor(Qt.PointingHandCursor)
        self.save_btn.clicked.connect(self._save_now); sb.addPermanentWidget(self.save_btn)

    # Bilingual group-box titles around the new panels: key -> (en, ar).
    TITLED_GROUPS = {
        "color_mixer": ("C O L O R   M I X E R", "مزج الألوان"),
        "masks": ("M A S K S", "أقنعة"),
        "shadows": ("S H A D O W S", "ظلال"),
        "tone_curve": ("T O N E   C U R V E", "منحنى الدرجات"),
        "curve_editor": ("C U R V E   E D I T O R", "محرر المنحنى"),
        "look_profile": ("L O O K   P R O F I L E", "ملف الإطار اللوني"),
        "crop": ("C R O P", "اقتصاص"),
        "auto": ("A U T O", "تلقائي"),
        "local": ("L O C A L", "موضعي"),
        "navigator": UI_STRINGS["navigator"],
        "presets": UI_STRINGS["presets"],
        "history": UI_STRINGS["history"],
        "histogram": UI_STRINGS["histogram"],
        "basic": UI_STRINGS["basic"],
    }

    def _register_titled_group(self, key: str, box) -> None:
        if not hasattr(self, "_titled_groups"):
            self._titled_groups = {}
        self._titled_groups[key] = box

    def _toggle_lang(self):
        self.lang = "ar" if self.lang != "ar" else "en"
        self._apply_lang()

    @staticmethod
    def _fit_scroll_min_width(sa) -> None:
        """Dock scroll areas exist for HEIGHT. Keep the content's natural
        minimum width plus the vertical scrollbar so the group frames are never
        clipped by the viewport (LTR and RTL; the minimum changes with language)."""
        w = sa.widget()
        if w is None:
            return
        lay = w.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()
        sa.setMinimumWidth(w.minimumSizeHint().width() + sa.verticalScrollBar().sizeHint().width()
                           + 2 * sa.frameWidth())

    def _dock_scrolls(self):
        return (("leftDock", getattr(self, "_left_scroll", None)),
                ("rightDock", getattr(self, "_right_scroll", None)))

    def _fit_dock_minimums(self) -> None:
        """Called from _apply_lang. Synchronous part: snapshot each dock's width
        once (before Qt clamps it to a grown minimum) and refit the minimums.
        The width decision runs once on the next event pass."""
        if not hasattr(self, "_dock_min"):
            self._dock_min, self._dock_pref, self._dock_snap = {}, {}, {}
            self._dock_pending = False
        if not self._dock_pending:
            self._dock_pending = True
            for name, sa in self._dock_scrolls():
                dock = self.findChild(QDockWidget, name)
                if sa is not None and dock is not None:
                    self._dock_snap[name] = dock.width()
            from PySide6.QtCore import QTimer as _QT
            _QT.singleShot(0, self, self._settle_dock_widths)
        for name, sa in self._dock_scrolls():
            if sa is not None:
                self._fit_scroll_min_width(sa)

    def _settle_dock_widths(self) -> None:
        """A dock the minimum forced wider returns to its earlier width when the
        minimum drops again; a width the user chose (not at the previous minimum)
        is kept and remembered; floating docks are left alone."""
        self._dock_pending = False
        want = []
        for name, sa in self._dock_scrolls():
            dock = self.findChild(QDockWidget, name)
            if sa is None or dock is None or name not in self._dock_snap:
                continue
            self._fit_scroll_min_width(sa)
            snap, new_min = self._dock_snap.pop(name), sa.minimumWidth()
            old_min = self._dock_min.get(name, new_min)
            self._dock_min[name] = new_min
            at_old_min = snap <= old_min + 2
            desired = self._dock_pref.get(name, snap) if at_old_min else snap
            self._dock_pref[name] = desired
            target = max(new_min, desired)
            if not dock.isFloating() and abs(dock.width() - target) > 1:
                want.append((dock, target))
        if want:
            self.resizeDocks([d for d, _ in want], [w for _, w in want], Qt.Horizontal)

    def _apply_lang(self):
        """Retranslate every MainWindow chrome string from UI_STRINGS (stage-4
        fix round). The panels translate themselves via their set_lang methods;
        numeric readouts keep Western digits and neutral units."""
        rtl = self.lang == "ar"
        if hasattr(self, "clip_cb"):
            self.clip_cb.setText(ui_tr("view_clip", self.lang)); self.clip_cb.setToolTip(ui_tr("view_clip_tip", self.lang)); self.wb_pick_btn.setText(ui_tr("wb_pick", self.lang))
            if hasattr(self, "fix_clip_btn"):
                self.fix_clip_btn.setText(ui_tr("view_fixclip", self.lang)); self.fix_clip_btn.setToolTip(ui_tr("view_fixclip_tip", self.lang))
        if hasattr(self, "lens_cb"):
            for _k, (_c, _tk) in self.lens_cb.items():
                _c.setText(ui_tr(_tk, self.lang))
            self.lens_group.setTitle(ui_tr("lens_title", self.lang))
            self._lens_sync()
        if hasattr(self, "library_combo"):
            self.library_combo.setItemText(0, ui_tr("lib_default", self.lang))
            for _i in range(self.library_combo.count()):
                _d = self.library_combo.itemData(_i)
                if _d == "__recent": self.library_combo.setItemText(_i, ui_tr("lib_recent", self.lang))
                if _d == "__fav": self.library_combo.setItemText(_i, ui_tr("lib_fav", self.lang))
        QApplication.instance().setLayoutDirection(
            Qt.RightToLeft if rtl else Qt.LeftToRight)
        for _w, _k, _ in getattr(self, "_local_tr", []):
            _w.setText(ui_tr(_k, self.lang))
        for _w, _k in getattr(self, "_watch_tr", []):
            _w.setText(ui_tr(_k, self.lang))
        if hasattr(self, "watch_label"):
            self._watch_refresh_label()
        if getattr(self, "local_spot_mode", None) is not None:
            self.local_spot_mode.setItemText(0, ui_tr("local_heal", self.lang))
            self.local_spot_mode.setItemText(1, ui_tr("local_clone", self.lang))
        self.hsl_panel.set_lang(self.lang)
        self.tc_panel.set_lang(self.lang)
        self.lang_btn.setText("EN / AR" if rtl else "AR / EN")
        self.save_btn.setText("حفظ" if rtl else "Save")
        self.folder_btn.setText(ui_tr("folder_btn", self.lang))
        self.formats_btn.setText(ui_tr("formats_btn", self.lang))
        self.shortcut_btn.setText(ui_tr("shortcut_btn", self.lang))
        for stable, btn in self._mod_buttons.items():
            btn.setText(ui_tr(self._mod_catalog[stable], self.lang))
        # Group-box titles (all of them, panel and chrome groups).
        for key, box in self._titled_groups.items():
            en, ar = MainWindow.TITLED_GROUPS[key]
            box.setTitle(ar if rtl else en)
        # Toolbar action texts; recompute button minimum widths from the new
        # sizeHint so the longer Arabic labels are not clipped at 960x600.
        for key, action in self._tb.items():
            action.setText(ui_tr(key, self.lang))
        for tb in self.findChildren(QToolBar):
            for a in tb.actions():
                b = tb.widgetForAction(a)
                if b is not None and hasattr(b, "setMinimumWidth"):
                    hint = b.sizeHint().width()
                    if hint > 0:
                        b.setMinimumWidth(hint)
        # Dock titles.
        for key, dock in self._docks.items():
            dock.setWindowTitle(ui_tr(key, self.lang))
        # Labels, buttons, hints.
        # Only the empty-state text is translated; a loaded photo's preview
        # pixmap must survive a language switch (setText would wipe it).
        if self.source is None:
            self.navigator.setText(ui_tr("no_photo", self.lang))
        self.import_btn.setText(ui_tr("import_preset", self.lang))
        if hasattr(self, "gen_btn"): self.gen_btn.setText(ui_tr("gen_btn", self.lang))
        self.curve_hint.setText(ui_tr("curve_hint", self.lang))
        self.crop_aspect_label.setText(ui_tr("aspect", self.lang))
        self.crop_angle_label.setText(ui_tr("angle", self.lang))
        self.crop_apply_btn.setText(ui_tr("apply_crop", self.lang))
        self.crop_cancel_btn.setText(ui_tr("cancel", self.lang))
        self.auto_btn.setText(ui_tr("analyze", self.lang))
        self.auto_apply_btn.setText(ui_tr("apply_proposals", self.lang))
        if hasattr(self, "autolook_btn"): self.autolook_btn.setText(ui_tr("autolook_btn", self.lang))
        if hasattr(self, "abatch_btn"): self.abatch_btn.setText(ui_tr("abatch_btn", self.lang))
        if hasattr(self, "match_btn"): self.match_btn.setText(ui_tr("match_btn", self.lang))
        if hasattr(self, "taste_btn"): self.taste_btn.setText(ui_tr("taste_forget", self.lang))
        if hasattr(self, "autolook_invent_btn"): self.autolook_invent_btn.setText(ui_tr("autolook_invent_btn", self.lang))
        self.auto_note.setText(ui_tr("auto_note", self.lang))
        self.undo_btn.setText(ui_tr("undo_last", self.lang))
        self.copy_adj_btn.setText(ui_tr("copy_adj", self.lang))
        for _b, _k in getattr(self, "_lib_tr", []):
            _b.setText(ui_tr(_k, self.lang))
        if hasattr(self, "lib_filter_combo"):
            self._lib_fill_filter_combo()
        self.paste_adj_btn.setText(ui_tr("paste_adj", self.lang))
        self._retranslate_history()
        self.curve_sel_label.setText(ui_tr("selected", self.lang))
        self.curve_ep_label.setText(ui_tr("endpoints", self.lang))
        # Basic slider labels (catalog keyed by the English label).
        for row in self.rows.values():
            en = row.name.property("en_label") or row.name.text()
            row.name.setText(ui_tr(en, self.lang) if en in UI_STRINGS else en)
        # Aspect combo: data keys stay stable; visible text translates.
        for i in range(self.aspect_combo.count()):
            data = self.aspect_combo.itemData(i)
            if data in ("free", "original"):
                self.aspect_combo.setItemText(
                    i, ui_tr("aspect_free" if data == "free" else "aspect_original", self.lang))
        self.statusBar().showMessage(
            ui_tr("status_lang_ar", self.lang) if rtl else ui_tr("status_lang_en", self.lang))
        # All labels are retranslated now; retranslated labels change each dock's natural minimum width.
        self._fit_dock_minimums()

    def _build_docks(self):
        # LEFT: Navigator + Presets + History (reference layout)
        left = QWidget(); lv = QVBoxLayout(left)
        lv.setContentsMargins(6, 6, 6, 6); lv.setSpacing(8)

        nav_box = QGroupBox("N A V I G A T O R")
        self._register_titled_group("navigator", nav_box)
        nl = QVBoxLayout(nav_box)
        self.navigator = QLabel("No photo")
        self.navigator.setAlignment(Qt.AlignCenter)
        self.navigator.setMinimumHeight(90)
        self.navigator.setMaximumHeight(110)
        nl.addWidget(self.navigator)
        lv.addWidget(nav_box)

        preset_box = QGroupBox("P R E S E T S")
        self._register_titled_group("presets", preset_box)
        pl = QVBoxLayout(preset_box)
        self.library_combo = QComboBox()
        self.library_combo.setToolTip("Preset libraries")
        self.library_combo.setMaxVisibleItems(24)      # all libraries visible in the popup without scrolling
        self.library_combo.addItem(ui_tr("lib_default", getattr(self, "lang", "en")), None)
        self.library_combo.currentIndexChanged.connect(self._on_library_changed)
        self.fav_btn = QPushButton("\u2606 " + ui_tr("fav_btn", getattr(self, "lang", "en")))
        self.fav_btn.setObjectName("fav_btn"); self.fav_btn.setAutoDefault(False)
        self.fav_btn.setToolTip(ui_tr("fav_tip", getattr(self, "lang", "en")))
        self.fav_btn.clicked.connect(self._toggle_favorite)
        self.library_combo.setMinimumWidth(60)
        _crow = QHBoxLayout(); _crow.setContentsMargins(0, 0, 0, 0); _crow.setSpacing(4)
        _crow.addWidget(self.library_combo, 1); _crow.addWidget(self.fav_btn)
        pl.addLayout(_crow)
        self.preset_list = QListWidget()
        self.preset_list.setViewMode(QListWidget.ListMode)
        self.preset_list.setIconSize(QSize(PRESET_THUMB_W, PRESET_THUMB_H))
        self.preset_list.setSpacing(2)
        self.preset_list.setMinimumHeight(170)
        self.preset_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.preset_list.setMovement(QListWidget.Static)
        self.preset_list.setWordWrap(True)
        from darkroom.ui.preset_guard import PresetActivationGuard
        self._preset_guard = PresetActivationGuard(self.preset_list, self._apply_preset_row)
        pl.addWidget(self.preset_list, 1)
        imp = QPushButton(ui_tr("import_preset", getattr(self, "lang", "en")))
        self.import_btn = imp
        imp.clicked.connect(self._import_preset)
        pl.addWidget(imp)
        self.gen_btn = QPushButton(ui_tr("gen_btn", getattr(self, "lang", "en")))
        self.gen_btn.setToolTip("Creates original graded presets on demand: undamaged, each at least 8 dE from every other preset, unique names. Saved as a user library.")
        self.gen_btn.clicked.connect(self._generate_looks)
        pl.addWidget(self.gen_btn)
        self.fav_btn.setFixedWidth(104)
        lv.addWidget(preset_box, 1)

        hist_box = QGroupBox("H I S T O R Y")
        self._register_titled_group("history", hist_box)
        hl = QVBoxLayout(hist_box)
        self.history_list = QListWidget()
        self.history_list.setMinimumHeight(56)
        self.history_list.setMaximumHeight(84)
        self.history_list.itemClicked.connect(self._history_jump)
        hl.addWidget(self.history_list)
        lv.addWidget(hist_box)

        dock_l = QDockWidget(ui_tr("dock_library", getattr(self, "lang", "en")))
        self._docks = {"dock_library": dock_l}
        dock_l.setObjectName("leftDock")
        # Scroll area mirrors the Develop dock: at small heights (e.g. a 600px
        # window on a 1024x768 work area) Navigator/Presets/History stay
        # reachable by scrolling instead of being clipped.
        lscroll = QScrollArea()
        lscroll.setWidget(left)
        lscroll.setWidgetResizable(True)
        lscroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Horizontal: keep the panel's natural content minimum (Import button
        # text) plus the scrollbar, so compact widths never clip controls;
        # the scroll area exists for HEIGHT, not for squeezing width.
        dock_l.setWidget(lscroll)
        self._left_scroll = lscroll
        self._fit_scroll_min_width(lscroll)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock_l)

        # RIGHT: Histogram + Basic + Auto (reference layout)
        right = QWidget(); rv = QVBoxLayout(right)
        rv.setContentsMargins(8, 4, 8, 8); rv.setSpacing(8)

        hg_box = QGroupBox("H I S T O G R A M")
        self._register_titled_group("histogram", hg_box)
        hgl = QVBoxLayout(hg_box)
        self.histogram = HistogramWidget()
        hgl.addWidget(self.histogram)
        rv.addWidget(hg_box)

        basic = QGroupBox("B A S I C")
        self._register_titled_group("basic", basic)
        _basic_to_collapse = basic
        bl = QVBoxLayout(basic)
        self.rows: dict[str, _SliderRow] = {}
        for label, field, lo, hi, scale in SLIDERS:
            row = _SliderRow(label, field, lo, hi, scale, self._render_soon, self._slider_committed)
            row.name.setProperty("en_label", label)
            self.rows[field] = row
            bl.addWidget(row)
        rv.addWidget(_collapsible(basic, True))

        # r279: camera-style looks (our own, not manufacturer profiles)
        from ..colorlab import profile_names
        prof_box = QGroupBox("L O O K   P R O F I L E")
        self._register_titled_group("look_profile", prof_box)
        pbl = QVBoxLayout(prof_box)
        self.profile_combo = QComboBox()
        self.profile_combo.setObjectName("profile_combo")
        for _pn in profile_names():
            self.profile_combo.addItem(_pn, "" if _pn == "Neutral" else _pn)
        self.profile_combo.currentIndexChanged.connect(self._profile_changed)
        pbl.addWidget(self.profile_combo)
        rv.addWidget(_collapsible(prof_box, True))

        # HSL / Color Mixer / B&W (stage 2 panel wired into the Develop panel)
        hslg = QGroupBox("C O L O R   M I X E R")
        self.hsl_group = hslg
        self._register_titled_group("color_mixer", hslg)
        hl = QVBoxLayout(hslg)
        hl.setContentsMargins(0, 0, 0, 0)
        self.hsl_panel = HslPanel(lang=getattr(self, "lang", "en"))
        self.hsl_panel.settingsChanged.connect(self._hsl_live)
        self.hsl_panel.settingsCommitted.connect(self._hsl_changed)
        hl.addWidget(self.hsl_panel)
        rv.addWidget(_collapsible(hslg, True))

        # Parametric + point tone curve (stage 3 panel wired into the Develop panel)
        tcg = QGroupBox("T O N E   C U R V E")
        self.tc_group = tcg
        self._register_titled_group("tone_curve", tcg)
        tl = QVBoxLayout(tcg)
        tl.setContentsMargins(0, 0, 0, 0)
        self.tc_panel = ToneCurvePanel(lang=getattr(self, "lang", "en"))
        self.tc_panel.settingsChanged.connect(self._tc_changed)
        tl.addWidget(self.tc_panel)
        rv.addWidget(_collapsible(tcg, False))

        curveg = QGroupBox("C U R V E   E D I T O R")
        self.curve_group = curveg
        self._register_titled_group("curve_editor", curveg)
        cl = QVBoxLayout(curveg)
        self.curve = ToneCurveWidget(on_commit=self._curve_committed)
        cl.addWidget(self.curve, 0, Qt.AlignHCenter)
        # Numeric readouts (stage-4 fix item 8): selected point (x,y) and the
        # pinned endpoints, kept in sync by the widget's pointSelected signal.
        ep = self.curve.endpoints()
        self.curve_ep_label = QLabel(f"0 → {ep[0][1]:.0f}   ·   255 → {ep[1][1]:.0f}")
        self.curve_ep_label.setObjectName("value")
        cl.addWidget(self.curve_ep_label)
        self.curve_sel_label = QLabel(ui_tr("selected", getattr(self, "lang", "en")) + ": -")
        self.curve_sel_label.setObjectName("value")
        cl.addWidget(self.curve_sel_label)
        self.curve.pointSelected.connect(self._curve_point_selected)
        curve_hint = QLabel(ui_tr("curve_hint", getattr(self, "lang", "en")))
        self.curve_hint = curve_hint
        curve_hint.setObjectName("hint")
        curve_hint.setWordWrap(True)
        cl.addWidget(curve_hint)
        rv.addWidget(_collapsible(curveg, False))

        cropg = QGroupBox("C R O P")
        self.crop_group = cropg
        self._register_titled_group("crop", cropg)
        crl = QVBoxLayout(cropg)
        ar = QHBoxLayout()
        self.crop_aspect_label = QLabel(ui_tr("aspect", getattr(self, "lang", "en")))
        ar.addWidget(self.crop_aspect_label)
        self.aspect_combo = QComboBox()
        # itemData keys keep _aspect_ratio() language-independent.
        for key, text in (("free", ui_tr("aspect_free", getattr(self, "lang", "en"))),
                          ("original", ui_tr("aspect_original", getattr(self, "lang", "en"))),
                          (None, "1:1"), (None, "4:3"), (None, "3:2"), (None, "16:9")):
            self.aspect_combo.addItem(text, key)
        ar.addWidget(self.aspect_combo)
        crl.addLayout(ar)
        ang = QHBoxLayout()
        self.crop_angle_label = QLabel(ui_tr("angle", getattr(self, "lang", "en")))
        ang.addWidget(self.crop_angle_label)
        self.angle_slider = QSlider(Qt.Horizontal)
        self.angle_slider.setRange(-100, 100)
        self.angle_slider.setValue(0)
        self.angle_value = QLabel("0.0")
        self.angle_value.setObjectName("value")
        self.angle_slider.valueChanged.connect(lambda v: self.angle_value.setText(f"{v/10:.1f}"))
        self.angle_slider.sliderReleased.connect(self._crop_live)
        ang.addWidget(self.angle_slider)
        ang.addWidget(self.angle_value)
        crl.addLayout(ang)
        btns = QHBoxLayout()
        self.crop_apply_btn = QPushButton(ui_tr("apply_crop", getattr(self, "lang", "en")))
        self.crop_apply_btn.setObjectName("accent")
        self.crop_apply_btn.clicked.connect(self._crop_apply)
        self.crop_cancel_btn = QPushButton(ui_tr("cancel", getattr(self, "lang", "en")))
        self.crop_cancel_btn.clicked.connect(self._crop_cancel)
        btns.addWidget(self.crop_apply_btn)
        btns.addWidget(self.crop_cancel_btn)
        crl.addLayout(btns)
        rv.addWidget(_collapsible(cropg, False))

        autog = QGroupBox("A U T O")
        self.auto_group = autog
        self._register_titled_group("auto", autog)
        al = QVBoxLayout(autog)
        self.auto_btn = QPushButton(ui_tr("analyze", getattr(self, "lang", "en")))
        self.auto_btn.clicked.connect(self._auto_suggest)
        al.addWidget(self.auto_btn)
        self.auto_apply_btn = QPushButton(ui_tr("apply_proposals", getattr(self, "lang", "en")))
        self.auto_apply_btn.setEnabled(False)
        self.auto_apply_btn.clicked.connect(self._auto_apply)
        al.addWidget(self.auto_apply_btn)
        self.autolook_btn = QPushButton(ui_tr("autolook_btn", getattr(self, "lang", "en")))
        self.autolook_btn.setToolTip(ui_tr("autolook_tip", getattr(self, "lang", "en")))
        self.autolook_btn.clicked.connect(lambda: self._auto_look(False))
        al.addWidget(self.autolook_btn)
        self.abatch_btn = QPushButton(ui_tr("abatch_btn", getattr(self, "lang", "en")))
        self.abatch_btn.setToolTip(ui_tr("abatch_tip", getattr(self, "lang", "en")))
        self.abatch_btn.clicked.connect(self._auto_look_batch)
        al.addWidget(self.abatch_btn)
        self.match_btn = QPushButton(ui_tr("match_btn", getattr(self, "lang", "en")))
        self.match_btn.setToolTip(ui_tr("match_tip", getattr(self, "lang", "en")))
        self.match_btn.clicked.connect(self._match_look)
        al.addWidget(self.match_btn)
        self.taste_note = QLabel(""); self.taste_note.setObjectName("hint"); self.taste_note.setWordWrap(True)
        al.addWidget(self.taste_note)
        self.taste_btn = QPushButton(ui_tr("taste_forget", getattr(self, "lang", "en")))
        self.taste_btn.setToolTip(ui_tr("taste_tip", getattr(self, "lang", "en")))
        self.taste_btn.clicked.connect(self._taste_forget)
        al.addWidget(self.taste_btn)
        self._taste_refresh()
        self.autolook_invent_btn = QPushButton(ui_tr("autolook_invent_btn", getattr(self, "lang", "en")))
        self.autolook_invent_btn.setToolTip(ui_tr("autolook_invent_tip", getattr(self, "lang", "en")))
        self.autolook_invent_btn.clicked.connect(lambda: self._auto_look(True))
        al.addWidget(self.autolook_invent_btn)
        self.auto_note = QLabel(ui_tr("auto_note", getattr(self, "lang", "en")))
        self.auto_note.setObjectName("hint")
        self.auto_note.setWordWrap(True)
        al.addWidget(self.auto_note)
        self.undo_btn = QPushButton(ui_tr("undo_last", getattr(self, "lang", "en")))
        self.undo_btn.setEnabled(False)
        self.undo_btn.clicked.connect(self._undo_last)
        al.addWidget(self.undo_btn)
        self._adj_clip = None
        self.copy_adj_btn = QPushButton(ui_tr("copy_adj", getattr(self, "lang", "en")))
        self.copy_adj_btn.clicked.connect(self._copy_adjustments)
        al.addWidget(self.copy_adj_btn)
        self.paste_adj_btn = QPushButton(ui_tr("paste_adj", getattr(self, "lang", "en")))
        self.paste_adj_btn.setEnabled(False)
        self.paste_adj_btn.clicked.connect(self._paste_adjustments)
        al.addWidget(self.paste_adj_btn)
        rv.addWidget(_collapsible(autog, False))

        # LOCAL: gradient / brush / spot tools (R246 feature batch)
        locg = QGroupBox("L O C A L")
        self.local_group = locg
        self._register_titled_group("local", locg)
        loc = QVBoxLayout(locg)
        self._local_tr = []
        self.local_gradients: list[dict] = []
        self.local_brushes: list[dict] = []
        self.local_spots: list[dict] = []
        tools_row = QGridLayout()  # 2x2: four tool buttons in one row were wider than the dock on Windows (1280x720)
        self.local_tool_group = QButtonGroup(self)
        self.local_tool_group.setExclusive(True)
        for key, name in (("gradient", "localToolGradient"), ("brush", "localToolBrush"), ("spot", "localToolSpot"), ("clone", "localToolClone")):
            _tk = "local_clone_brush" if key == "clone" else "local_" + key
            btn = QPushButton(ui_tr(_tk, getattr(self, "lang", "en")))
            btn.setAccessibleName(key.capitalize() + " tool")
            self._local_tr.append((btn, _tk, False))
            btn.setObjectName(name)
            btn.setCheckable(True)
            btn.toggled.connect(lambda checked, k=key: self._local_tool_toggled(k, checked))
            self.local_tool_group.addButton(btn)
            tools_row.addWidget(btn, (len(self.local_tool_group.buttons()) - 1) // 2, (len(self.local_tool_group.buttons()) - 1) % 2)
        loc.addLayout(tools_row)
        self.local_sliders: dict[str, QSlider] = {}
        for field, lo, hi, default in (("LocalExposure2012", -20, 20, 0),
                                       ("LocalContrast2012", -100, 100, 0),
                                       ("LocalHighlights2012", -100, 100, 0),
                                       ("LocalShadows2012", -100, 100, 0),
                                       ("LocalClarity2012", -100, 100, 0),
                                       ("LocalDehaze", -100, 100, 0),
                                       ("LocalSaturation", -100, 100, 0),
                                       ("LocalSharpness", 0, 100, 0),
                                       ("LocalOpacity", 0, 100, 100),
                                       ("LocalLumaMin", 0, 100, 0),
                                       ("LocalLumaMax", 0, 100, 100)):
            _k = {"LocalExposure2012": "local_exposure", "LocalClarity2012": "local_clarity",
                  "LocalContrast2012": "local_contrast", "LocalHighlights2012": "local_highlights",
                  "LocalShadows2012": "local_shadows", "LocalDehaze": "local_dehaze",
                  "LocalOpacity": "local_opacity", "LocalLumaMin": "local_luma_min", "LocalLumaMax": "local_luma_max",
                  "LocalSaturation": "local_saturation", "LocalSharpness": "local_sharpness"}[field]
            lab = QLabel(ui_tr(_k, getattr(self, "lang", "en")))
            self._local_tr.append((lab, _k, False))
            sl = QSlider(Qt.Horizontal)
            sl.setObjectName("localSlider" + field)
            sl.setAccessibleName(field + " local slider")
            sl.setRange(lo, hi)
            sl.setValue(default)
            loc.addWidget(lab)
            loc.addWidget(sl)
            self.local_sliders[field] = sl
        brush_row = QHBoxLayout()
        _bl = QLabel(ui_tr("local_brush_size", getattr(self, "lang", "en")))
        self._local_tr.append((_bl, "local_brush_size", False))
        brush_row.addWidget(_bl)
        self.local_brush_size = QSlider(Qt.Horizontal)
        self.local_brush_size.setObjectName("localBrushSize")
        self.local_brush_size.setRange(1, 20)
        self.local_brush_size.setValue(5)
        brush_row.addWidget(self.local_brush_size)
        loc.addLayout(brush_row)
        spot_row = QHBoxLayout()
        _sl = QLabel(ui_tr("local_spot_mode", getattr(self, "lang", "en")))
        self._local_tr.append((_sl, "local_spot_mode", False))
        spot_row.addWidget(_sl)
        self.local_spot_mode = QComboBox()
        self.local_spot_mode.setObjectName("localSpotMode")
        self.local_spot_mode.addItem(ui_tr("local_heal", getattr(self, "lang", "en")), "heal")
        self.local_spot_mode.addItem(ui_tr("local_clone", getattr(self, "lang", "en")), "clone")
        spot_row.addWidget(self.local_spot_mode)
        loc.addLayout(spot_row)
        self.clone_pick_btn = QPushButton(ui_tr("clone_pick", getattr(self, "lang", "en")))
        self.clone_pick_btn.setObjectName("localClonePick")
        self.clone_pick_btn.setAccessibleName("Pick clone source")
        self.clone_pick_btn.setCheckable(True)
        self._local_tr.append((self.clone_pick_btn, "clone_pick", False))
        self.clone_pick_btn.toggled.connect(self._clone_pick_toggled)
        loc.addWidget(self.clone_pick_btn)
        self._clone_source = None
        self.local_clear_btn = QPushButton(ui_tr("local_clear", getattr(self, "lang", "en")))
        self.local_clear_btn.setAccessibleName("Clear local edits")
        self._local_tr.append((self.local_clear_btn, "local_clear", False))
        self.local_clear_btn.setObjectName("localClear")
        self.local_clear_btn.clicked.connect(self._local_clear)
        loc.addWidget(self.local_clear_btn)
        # ---- Layers list: select an existing local edit, edit opacity / luma range, delete ----
        _lt = QLabel(ui_tr("layers_title", getattr(self, "lang", "en")))
        self._local_tr.append((_lt, "layers_title", False))
        loc.addWidget(_lt)
        self.layers_list = QListWidget()
        self.layers_list.setObjectName("layersList")
        self.layers_list.setAccessibleName("Layers list")
        self.layers_list.setMaximumHeight(110)
        self.layers_list.setFixedHeight(40)  # grows with the entries (see _layers_sync); an empty list stays small
        self.layers_list.currentRowChanged.connect(self._layer_selected)
        loc.addWidget(self.layers_list)
        self.layer_sliders = {}
        for _f, _k in (("opacity", "local_opacity"), ("luma_min", "local_luma_min"), ("luma_max", "local_luma_max")):
            _ll = QLabel(ui_tr(_k, getattr(self, "lang", "en")))
            self._local_tr.append((_ll, _k, False))
            _sl2 = QSlider(Qt.Horizontal)
            _sl2.setObjectName("layerSlider_" + _f)
            _sl2.setAccessibleName({"opacity": "Layer opacity slider", "luma_min": "Layer luma min slider", "luma_max": "Layer luma max slider"}[_f])
            _sl2.setRange(0, 100)
            _sl2.setValue(0 if _f == "luma_min" else 100)
            _sl2.setEnabled(False)
            _sl2.sliderPressed.connect(self._layer_press)
            _sl2.sliderReleased.connect(self._layer_release)
            _sl2.valueChanged.connect(self._layer_edit)
            loc.addWidget(_ll)
            loc.addWidget(_sl2)
            self.layer_sliders[_f] = _sl2
        self.layer_name_edit = QLineEdit()
        self.layer_name_edit.setObjectName("layerName")
        self.layer_name_edit.setAccessibleName("Layer name")
        self.layer_name_edit.setPlaceholderText(ui_tr("layer_name_ph", getattr(self, "lang", "en")))
        self.layer_name_edit.setEnabled(False)
        self.layer_name_edit.editingFinished.connect(self._layer_rename)
        loc.addWidget(self.layer_name_edit)
        _lrow = QHBoxLayout()
        self.layer_up_btn = QPushButton(ui_tr("layer_up", getattr(self, "lang", "en")))
        self.layer_up_btn.setObjectName("layerUp"); self.layer_up_btn.setAccessibleName("Move layer up")
        self.layer_down_btn = QPushButton(ui_tr("layer_down", getattr(self, "lang", "en")))
        self.layer_down_btn.setObjectName("layerDown"); self.layer_down_btn.setAccessibleName("Move layer down")
        self.layer_hide_btn = QPushButton(ui_tr("layer_hide", getattr(self, "lang", "en")))
        self.layer_hide_btn.setObjectName("layerHide"); self.layer_hide_btn.setAccessibleName("Hide layer")
        for _b, _k in ((self.layer_up_btn, "layer_up"), (self.layer_down_btn, "layer_down")):
            self._local_tr.append((_b, _k, False))
        for _b in (self.layer_up_btn, self.layer_down_btn, self.layer_hide_btn):
            _b.setEnabled(False); _lrow.addWidget(_b)
        self.layer_up_btn.clicked.connect(lambda: self._layer_move(-1))
        self.layer_down_btn.clicked.connect(lambda: self._layer_move(1))
        self.layer_hide_btn.clicked.connect(self._layer_toggle_hidden)
        loc.addLayout(_lrow)
        self.layer_delete_btn = QPushButton(ui_tr("layer_delete", getattr(self, "lang", "en")))
        self.layer_delete_btn.setObjectName("layerDelete")
        self.layer_delete_btn.setAccessibleName("Delete layer")
        self._local_tr.append((self.layer_delete_btn, "layer_delete", False))
        self.layer_delete_btn.setEnabled(False)
        self.layer_delete_btn.clicked.connect(self._layer_delete)
        loc.addWidget(self.layer_delete_btn)
        self._layers_sig = None
        self._layer_dragging = False
        _note = QLabel(ui_tr("local_note", getattr(self, "lang", "en")))
        _note.setObjectName("hint"); _note.setWordWrap(True)
        self._local_tr.append((_note, "local_note", False))
        loc.addWidget(_note)
        rv.addWidget(_collapsible(locg, False))

        # MASKS (r272): colour range / luminosity / radial / linear components, combined add/subtract/intersect.
        # A mask layer is stored as a local_brushes entry with "masks" (specs) instead of "strokes", so the
        # Layers list, opacity/luma, hide, order, delete, undo, sidecar save and export all work unchanged.
        mkg = QGroupBox("M A S K S")
        self.mask_group = mkg
        self._register_titled_group("masks", mkg)
        mk = QVBoxLayout(mkg)
        self.mask_pending: list[dict] = []
        self.mask_kind = "color"
        self.mask_op = "add"
        _krow = QGridLayout()
        self.mask_kind_group = QButtonGroup(self); self.mask_kind_group.setExclusive(True)
        for _i, (_key, _name, _tk) in enumerate((("color", "maskKindColor", "mask_kind_color"), ("lum", "maskKindLum", "mask_kind_lum"),
                                                  ("radial", "maskKindRadial", "mask_kind_radial"), ("linear", "maskKindLinear", "mask_kind_linear"),
                                                  ("ai", "maskKindAi", "mask_kind_ai"))):
            _b = QPushButton(ui_tr(_tk, getattr(self, "lang", "en"))); _b.setCheckable(True); _b.setObjectName(_name)
            _b.setAccessibleName("Mask kind " + _key); _b.setChecked(_key == "color")
            self._local_tr.append((_b, _tk, False))
            _b.toggled.connect(lambda on, k=_key: on and self._mask_kind_set(k))
            self.mask_kind_group.addButton(_b); _krow.addWidget(_b, _i // 2, _i % 2)
        mk.addLayout(_krow)
        self.mask_stack = QStackedWidget(); self.mask_stack.setObjectName("maskStack")
        self.mask_sliders: dict[str, QSlider] = {}
        def _mk_page(rows):
            _w = QWidget(); _l = QVBoxLayout(_w); _l.setContentsMargins(0, 0, 0, 0)
            for _field, _lo, _hi, _def, _tk in rows:
                _lab = QLabel(ui_tr(_tk, getattr(self, "lang", "en"))); self._local_tr.append((_lab, _tk, False))
                _sl = QSlider(Qt.Horizontal); _sl.setObjectName("maskSlider_" + _field); _sl.setAccessibleName("Mask " + _field + " slider")
                _sl.setRange(_lo, _hi); _sl.setValue(_def); _sl.valueChanged.connect(self._mask_params_changed)
                _l.addWidget(_lab); _l.addWidget(_sl); self.mask_sliders[_field] = _sl
            return _w
        _pg_color = _mk_page((("hue", 0, 360, 20, "mask_hue"), ("hue_range", 1, 90, 20, "mask_hue_range"),
                              ("sat_min", 0, 100, 0, "mask_sat_min"), ("sat_max", 0, 100, 100, "mask_sat_max")))
        self.mask_pick_btn = QPushButton(ui_tr("mask_pick", getattr(self, "lang", "en"))); self.mask_pick_btn.setCheckable(True)
        self.mask_pick_btn.setObjectName("maskPick"); self.mask_pick_btn.setAccessibleName("Pick colour")
        self._local_tr.append((self.mask_pick_btn, "mask_pick", False)); self.mask_pick_btn.toggled.connect(self._mask_pick_toggled)
        _pg_color.layout().addWidget(self.mask_pick_btn)
        self.mask_stack.addWidget(_pg_color)
        self.mask_stack.addWidget(_mk_page((("lum_lo", 0, 100, 60, "mask_lum_lo"), ("lum_hi", 0, 100, 100, "mask_lum_hi"))))
        self.mask_stack.addWidget(_mk_page((("cx", 0, 100, 50, "mask_cx"), ("cy", 0, 100, 50, "mask_cy"),
                                            ("size", 5, 100, 30, "mask_size"), ("feather", 0, 100, 50, "mask_feather"))))
        self.mask_stack.addWidget(_mk_page((("angle", 0, 359, 90, "mask_angle"), ("pos", 0, 100, 50, "mask_pos"),
                                            ("width", 1, 100, 30, "mask_width"))))
        _pg_ai = QWidget(); _al = QVBoxLayout(_pg_ai); _al.setContentsMargins(0, 0, 0, 0)
        self.mask_ai_btn = QPushButton(ui_tr("mask_ai_click", getattr(self, "lang", "en"))); self.mask_ai_btn.setCheckable(True)
        self.mask_ai_btn.setObjectName("maskAiClick"); self.mask_ai_btn.setAccessibleName("AI select click")
        self._local_tr.append((self.mask_ai_btn, "mask_ai_click", False)); self.mask_ai_btn.toggled.connect(self._mask_ai_toggled)
        _ain = QLabel(ui_tr("mask_ai_note", getattr(self, "lang", "en"))); _ain.setObjectName("hint"); _ain.setWordWrap(True)
        self._local_tr.append((_ain, "mask_ai_note", False))
        _al.addWidget(self.mask_ai_btn); _al.addWidget(_ain)
        for _field, _lo, _hi, _def, _tk in (("ai_grow", -30, 30, 0, "mask_ai_grow"), ("ai_feather", 0, 50, 0, "mask_ai_feather"), ("ai_snap", 0, 100, 0, "mask_ai_snap")):
            _lab = QLabel(ui_tr(_tk, getattr(self, "lang", "en"))); self._local_tr.append((_lab, _tk, False))
            _sl = QSlider(Qt.Horizontal); _sl.setObjectName("maskSlider_" + _field); _sl.setAccessibleName("Mask " + _field + " slider")
            _sl.setRange(_lo, _hi); _sl.setValue(_def); _sl.valueChanged.connect(self._mask_ai_edge_changed)
            _al.addWidget(_lab); _al.addWidget(_sl); self.mask_sliders[_field] = _sl
        self.mask_stack.addWidget(_pg_ai)
        mk.addWidget(self.mask_stack)
        _orow = QHBoxLayout()
        self.mask_op_group = QButtonGroup(self); self.mask_op_group.setExclusive(True)
        for _key, _name, _tk in (("add", "maskOpAdd", "mask_op_add"), ("subtract", "maskOpSub", "mask_op_sub"), ("intersect", "maskOpInt", "mask_op_int")):
            _b = QPushButton(ui_tr(_tk, getattr(self, "lang", "en"))); _b.setCheckable(True); _b.setObjectName(_name)
            _b.setAccessibleName("Mask op " + _key); _b.setChecked(_key == "add"); self._local_tr.append((_b, _tk, False))
            _b.toggled.connect(lambda on, k=_key: on and setattr(self, "mask_op", k))
            self.mask_op_group.addButton(_b); _orow.addWidget(_b)
        mk.addLayout(_orow)
        from PySide6.QtWidgets import QCheckBox
        self.mask_invert_cb = QCheckBox(ui_tr("mask_invert", getattr(self, "lang", "en"))); self.mask_invert_cb.setObjectName("maskInvert")
        self.mask_invert_cb.setAccessibleName("Mask invert"); self._local_tr.append((self.mask_invert_cb, "mask_invert", False))
        self.mask_invert_cb.toggled.connect(self._mask_params_changed)
        self.mask_show_cb = QCheckBox(ui_tr("mask_show", getattr(self, "lang", "en"))); self.mask_show_cb.setObjectName("maskShow")
        self.mask_show_cb.setAccessibleName("Show mask"); self._local_tr.append((self.mask_show_cb, "mask_show", False))
        self.mask_show_cb.toggled.connect(self._mask_params_changed)
        mk.addWidget(self.mask_invert_cb); mk.addWidget(self.mask_show_cb)
        _pl = QLabel(ui_tr("mask_pending", getattr(self, "lang", "en"))); self._local_tr.append((_pl, "mask_pending", False)); mk.addWidget(_pl)
        self.mask_pending_list = QListWidget(); self.mask_pending_list.setObjectName("maskPending"); self.mask_pending_list.setAccessibleName("Mask components")
        self.mask_pending_list.setFixedHeight(54); mk.addWidget(self.mask_pending_list)
        _brow = QHBoxLayout()
        self.mask_add_btn = QPushButton(ui_tr("mask_add_comp", getattr(self, "lang", "en"))); self.mask_add_btn.setObjectName("maskAddComp")
        self.mask_add_btn.setAccessibleName("Add mask component"); self._local_tr.append((self.mask_add_btn, "mask_add_comp", False))
        self.mask_add_btn.clicked.connect(self._mask_add_component)
        self.mask_rm_btn = QPushButton(ui_tr("mask_remove_comp", getattr(self, "lang", "en"))); self.mask_rm_btn.setObjectName("maskRemoveComp")
        self.mask_rm_btn.setAccessibleName("Remove last mask component"); self._local_tr.append((self.mask_rm_btn, "mask_remove_comp", False))
        self.mask_rm_btn.clicked.connect(self._mask_remove_component)
        _brow.addWidget(self.mask_add_btn); _brow.addWidget(self.mask_rm_btn); mk.addLayout(_brow)
        _srow = QHBoxLayout()
        for _kind, _tk, _on in (("skin", "mask_add_skin", "maskAutoSkin"), ("hair", "mask_add_hair", "maskAutoHair"),
                                ("clothes", "mask_add_clothes", "maskAutoClothes"), ("sky", "mask_add_sky", "maskAutoSky")):
            _b = QPushButton(ui_tr(_tk, getattr(self, "lang", "en"))); _b.setObjectName(_on); _b.setAccessibleName("Add " + _kind + " mask component")
            self._local_tr.append((_b, _tk, False)); _b.clicked.connect(lambda _c=False, k=_kind: self._mask_add_scene(k))
            setattr(self, "mask_auto_" + _kind + "_btn", _b); _srow.addWidget(_b)
        mk.addLayout(_srow)
        self.mask_create_btn = QPushButton(ui_tr("mask_create", getattr(self, "lang", "en"))); self.mask_create_btn.setObjectName("maskCreate")
        self.mask_create_btn.setAccessibleName("Create mask layer"); self._local_tr.append((self.mask_create_btn, "mask_create", False))
        self.mask_create_btn.clicked.connect(self._mask_create_layer)
        mk.addWidget(self.mask_create_btn)
        _mn = QLabel(ui_tr("mask_note", getattr(self, "lang", "en"))); _mn.setObjectName("hint"); _mn.setWordWrap(True)
        self._local_tr.append((_mn, "mask_note", False)); mk.addWidget(_mn)
        rv.addWidget(_collapsible(mkg, False))

        # SHADOWS (r275): built-in shadow overlay set (darkroom.shadows). Multiply blend, opacity / scale / move, picked from a thumbnail list.
        from .. import shadows as _shd
        shg = QGroupBox("S H A D O W S")
        self.shadow_group = shg
        self._register_titled_group("shadows", shg)
        shl = QVBoxLayout(shg)
        self.shadow = dict(_shd.DEFAULTS)
        self.shadow_list = QListWidget(); self.shadow_list.setObjectName("shadowList"); self.shadow_list.setAccessibleName("Shadow list")
        from PySide6.QtWidgets import QListView as _QLV
        from PySide6.QtCore import QSize as _QS
        self.shadow_list.setViewMode(_QLV.IconMode); self.shadow_list.setIconSize(_QS(96, 54)); self.shadow_list.setGridSize(_QS(104, 78))
        self.shadow_list.setResizeMode(_QLV.Adjust); self.shadow_list.setMovement(_QLV.Static); self.shadow_list.setWordWrap(True)
        self.shadow_list.setFixedHeight(172); self.shadow_list.setUniformItemSizes(True)
        self._shadow_ids = [""] + _shd.list_ids()
        for _sid in self._shadow_ids:
            _it = QListWidgetItem(ui_tr("shadow_none", getattr(self, "lang", "en")) if not _sid else _sid); _it.setData(Qt.UserRole, _sid)
            self.shadow_list.addItem(_it)
        self.shadow_list.setCurrentRow(0)
        self.shadow_list.currentRowChanged.connect(self._shadow_list_changed)
        shl.addWidget(self.shadow_list)
        self.shadow_sliders = {}
        for _f, _k, _lo, _hi, _dv in (("opacity", "shadow_opacity", 0, 100, 60), ("scale", "shadow_scale", 50, 300, 100), ("x", "shadow_x", -100, 100, 0), ("y", "shadow_y", -100, 100, 0)):
            _ll = QLabel(ui_tr(_k, getattr(self, "lang", "en"))); self._local_tr.append((_ll, _k, False))
            _sl = QSlider(Qt.Horizontal); _sl.setObjectName("shadowSlider_" + _f); _sl.setAccessibleName({"opacity": "Shadow opacity slider", "scale": "Shadow scale slider", "x": "Shadow move x slider", "y": "Shadow move y slider"}[_f])
            _sl.setRange(_lo, _hi); _sl.setValue(_dv); _sl.valueChanged.connect(self._shadow_slider_changed)
            shl.addWidget(_ll); shl.addWidget(_sl); self.shadow_sliders[_f] = _sl
        _sn = QLabel(ui_tr("shadow_note", getattr(self, "lang", "en"))); _sn.setObjectName("hint"); _sn.setWordWrap(True)
        self._local_tr.append((_sn, "shadow_note", False)); shl.addWidget(_sn)
        self._shadow_thumbs_done = False
        rv.addWidget(_collapsible(shg, False))

        lng = QGroupBox("L E N S"); self.lens_group = lng
        lnl = QVBoxLayout(lng)
        from PySide6.QtWidgets import QCheckBox as _CB
        self._lens_auto = None
        self.lens_info = QLabel(ui_tr("lens_none", getattr(self, "lang", "en"))); self.lens_info.setObjectName("hint"); self.lens_info.setWordWrap(True)
        lnl.addWidget(self.lens_info)
        self.lens_cb = {}
        for _k, _tk in (("lens_on", "lens_enable"), ("lens_do_dist", "lens_dist"), ("lens_do_ca", "lens_ca"), ("lens_do_vig", "lens_vig")):
            _c = _CB(ui_tr(_tk, getattr(self, "lang", "en"))); _c.setObjectName(_k); _c.setEnabled(False)
            _c.toggled.connect(self._lens_changed); self.lens_cb[_k] = (_c, _tk); lnl.addWidget(_c)
        rv.addWidget(_collapsible(lng, False))

        vwg = QGroupBox("V I E W"); self.view_group = vwg
        vwl = QVBoxLayout(vwg)
        from PySide6.QtWidgets import QCheckBox as _CB2
        self.clip_cb = _CB2(ui_tr("view_clip", getattr(self, "lang", "en"))); self.clip_cb.setObjectName("viewClip")
        self.clip_cb.setToolTip(ui_tr("view_clip_tip", getattr(self, "lang", "en")))
        self.clip_cb.toggled.connect(self._clip_toggled); vwl.addWidget(self.clip_cb)
        self.fix_clip_btn = QPushButton(ui_tr("view_fixclip", getattr(self, "lang", "en"))); self.fix_clip_btn.setObjectName("fixClip")
        self.fix_clip_btn.setToolTip(ui_tr("view_fixclip_tip", getattr(self, "lang", "en"))); self.fix_clip_btn.clicked.connect(self._fix_clipping); vwl.addWidget(self.fix_clip_btn)
        self.wb_pick_btn = QPushButton(ui_tr("wb_pick", getattr(self, "lang", "en"))); self.wb_pick_btn.setObjectName("wbPick")
        self.wb_pick_btn.setCheckable(True); self.wb_pick_btn.toggled.connect(self._wb_pick_toggled); vwl.addWidget(self.wb_pick_btn)
        rv.addWidget(_collapsible(vwg, False))
        from PySide6.QtGui import QShortcut, QKeySequence
        self._clip_shortcut = QShortcut(QKeySequence("J"), self); self._clip_shortcut.activated.connect(self._clip_key)

        rv.addStretch(1)

        self._develop_panel = right
        self._develop_panel.setEnabled(False)
        scroll = QScrollArea()
        self._right_scroll = scroll
        scroll.setWidget(right)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        dock_r = QDockWidget(ui_tr("dock_develop", getattr(self, "lang", "en")))
        self._docks["dock_develop"] = dock_r
        dock_r.setObjectName("rightDock")
        dock_r.setWidget(scroll)
        self.addDockWidget(Qt.RightDockWidgetArea, dock_r)
        self._fit_scroll_min_width(scroll)

        # BOTTOM: real filmstrip of opened photos
        self.filmstrip = QListWidget()
        self.filmstrip.setViewMode(QListWidget.IconMode)
        self.filmstrip.setIconSize(QSize(110, 74))
        self.filmstrip.setFixedHeight(118)
        self.filmstrip.setFlow(QListWidget.LeftToRight)
        self.filmstrip.setMovement(QListWidget.Static)
        self.filmstrip.itemClicked.connect(self._filmstrip_open)
        dock_b = QDockWidget(ui_tr("dock_filmstrip", getattr(self, "lang", "en")))
        self._docks["dock_filmstrip"] = dock_b
        dock_b.setObjectName("filmstripDock")
        dock_b.setWidget(self.filmstrip)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock_b)

    # ---- state ---------------------------------------------------------
    def _slider_committed(self, row):
        """A slider drag-release / typed entry / double-click reset is one
        Lightroom-style edit: undoable, one history line, autosaved."""
        if self.source is None:
            return
        _t = getattr(self, "_render_timer", None)
        if _t is not None and _t.isActive():
            _t.stop()
        self._fast_preview = False
        self._render()
        merged = self.effective_settings()
        if merged == self.base_settings:
            return  # release without an actual change: no history spam
        self._push_undo()
        self.base_settings = merged
        self._push_history(f"{row.name.text()} {row.value.text()}")
        self._render()

    def effective_settings(self) -> dict:
        s = dict(self.base_settings)
        for row in self.rows.values():
            v = row.engine_value()
            if abs(v) > 1e-9:
                s[row.field] = v
            else:
                s.pop(row.field, None)
        gb = s.pop("GradeBlendShift", None)
        if gb:
            s["ColorGradeBlending"] = 50 + gb
        ts = s.pop("TempShift", None)
        if (ts is not None or s.get("Tint")
                or str(s.get("WhiteBalance", "")).lower() == "custom"):
            s["WhiteBalance"] = "Custom"
            s["Temperature"] = 6500 + (ts or 0)
        # The HSL / B&W and tone-curve panels own their keys: the panel value (a zero / identity omitted from panel.settings()) must win over a stale copy in
        # base_settings left by Apply copied adjustments, a preset or a history jump. ToneCurvePV2012 stays with the main curve editor in base_settings.
        if getattr(self, "hsl_panel", None) is not None:
            for k in list(self.hsl_panel._sliders) + ["ConvertToGrayscale"]:
                s.pop(k, None)
            s.update(self.hsl_panel.settings())
        if getattr(self, "tc_panel", None) is not None:
            from ..ui.tonecurve_panel import PARAMETRIC, SPLITS, CHANNELS
            for k in list(PARAMETRIC) + list(SPLITS) + ["ToneCurveName2012"] + [c for c in CHANNELS if c != "ToneCurvePV2012"]:
                s.pop(k, None)
            s.update(self.tc_panel.settings())
        s.update(self.crop_settings)
        if getattr(self, "local_gradients", None):
            _vg = [{k: v for k, v in g.items() if k not in ("hidden", "name")}
                   for g in self.local_gradients if not g.get("hidden")]
            if _vg:
                s["GradientBasedCorrections"] = _vg
        return s

    def _sync_sliders_from(self, settings: dict):
        self._panel_sync = True
        try:
            if getattr(self, "profile_combo", None) is not None:
                _ix = self.profile_combo.findData(settings.get("CameraProfile") or "")
                self.profile_combo.setCurrentIndex(max(_ix, 0))
            for row in self.rows.values():
                if row.field == "GradeBlendShift":
                    row.set_engine_value(float(settings.get("ColorGradeBlending", 50)) - 50)
                elif row.field == "TempShift":
                    wbc = str(settings.get("WhiteBalance", "")).lower() == "custom"
                    row.set_engine_value(float(settings.get("Temperature", 6500)) - 6500 if wbc else 0)
                else:
                    row.set_engine_value(settings.get(row.field, 0))
            pts = settings.get("ToneCurvePV2012")
            if pts:
                self.curve.set_points(pts)
            else:
                self.curve.reset_linear()
            if getattr(self, "hsl_panel", None) is not None:
                self.hsl_panel.set_settings(settings)
            if getattr(self, "tc_panel", None) is not None:
                self.tc_panel.set_settings(settings)
        finally:
            self._panel_sync = False

    def _curve_committed(self, points):
        self._push_undo()
        if self.curve.is_linear():
            self.base_settings.pop("ToneCurvePV2012", None)
        else:
            self.base_settings["ToneCurvePV2012"] = [list(p) for p in points]
        self._push_history(ui_tr("hist_tone", self.lang), key="hist_tone")
        self._curve_ep_refresh()
        self._render()

    def _curve_ep_refresh(self):
        """Endpoint readout: '0 -> y   .   255 -> y' (stage-4 fix item 8)."""
        (bx, by), (wx, wy) = self.curve.endpoints()
        self.curve_ep_label.setText(f"{bx:.0f} → {by:.0f}   ·   {wx:.0f} → {wy:.0f}")

    def _curve_point_selected(self, idx: int):
        """Selected-point readout; cleared when no point is active."""
        pt = self.curve.selected_point()
        if pt is None:
            self.curve_sel_label.setText(ui_tr("selected", self.lang) + ": -")
        else:
            x, y = pt
            self.curve_sel_label.setText(f"{ui_tr('selected', self.lang)}: ({x:.0f}, {y:.0f})")

    def _clip_key(self):
        self.clip_cb.toggle()

    def _fix_clipping(self):
        """One click: move Highlights/Whites/Exposure and Shadows/Blacks until the clipping overlay clears. One undo step, one history entry."""
        if self.source is None:
            return
        from .. import clipfix
        res = clipfix.solve(self._preview_source(), self.effective_settings())
        if not res["changes"]:
            self.statusBar().showMessage(ui_tr("fixclip_none", self.lang)); return
        self._push_undo()
        merged = dict(self.base_settings); merged.update(res["changes"])
        self.base_settings = merged
        self._current_preset = None
        self._sync_sliders_from(self.base_settings)
        self._push_history(ui_tr("hist_fix_clip", self.lang), key="hist_fix_clip")
        self._autosave_edits()
        self._render()
        (b0, c0), (b1, c1) = res["before"], res["after"]
        msg = ui_tr("fixclip_status", self.lang).format(b0 * 100, b1 * 100, c0 * 100, c1 * 100)
        if res["limited"]:
            msg += ui_tr("fixclip_limited", self.lang)
        self._fixclip_last = res
        self.statusBar().showMessage(msg)

    def _lib_fix_clipping(self):
        """Fix clipping on every selected library photo (the open one through the normal undoable path, the others via their sidecars)."""
        from .. import clipfix
        paths = [it.data(Qt.UserRole) for it in self.library_grid.selectedItems()]
        if not paths:
            self.statusBar().showMessage(ui_tr("lib_none_selected", self.lang)); return
        others = [p for p in paths if p != self.source_path]
        n_done = 0; n_skip = 0
        if self.source_path in paths:
            self._fix_clipping(); n_done += 1
        r = clipfix.fix_paths(others, self._load_image, ui_tr("hist_fix_clip", self.lang))
        n_done += len(r["done"]); n_skip += len(r["skipped"])
        self.statusBar().showMessage(ui_tr("lib_fixclip_done", self.lang).format(n_done, n_skip))
        return r

    def _clip_toggled(self, on):
        if self.source is not None:
            self._render()
        elif not on:
            self.statusBar().clearMessage()

    def _wb_pick_toggled(self, on):
        if self.canvas is None:
            return
        self.canvas.set_local_mode("wb_pick" if on else None)
        if on:
            self.statusBar().showMessage(ui_tr("wb_pick_hint", self.lang))

    def _wb_pick_at(self, x, y):
        from .. import wbpick
        self.wb_pick_btn.blockSignals(True); self.wb_pick_btn.setChecked(False); self.wb_pick_btn.blockSignals(False)
        self.canvas.set_local_mode(None)
        if self.source is None:
            return
        try:
            temp, tint, res = wbpick.solve(wbpick.sample(self._preview_source(), x, y))
        except ValueError as e:
            self.statusBar().showMessage(ui_tr("wb_pick_bad", self.lang).format(e))
            return
        self._push_undo()
        self.base_settings["WhiteBalance"] = "Custom"
        self.base_settings.pop("AutoWhiteBalance", None)
        self.rows["TempShift"].set_engine_value(round(temp - 6500.0))
        self.rows["Tint"].set_engine_value(round(tint))
        self.base_settings = self.effective_settings()
        self._push_history(ui_tr("hist_wb_pick", self.lang), key="hist_wb_pick")
        self._autosave_edits()
        self.statusBar().showMessage(ui_tr("wb_pick_done" if res < 0.02 else "wb_pick_partial", self.lang).format(int(round(temp)), int(round(tint))))
        self._render()

    def _lens_sync(self):
        """Show this photo's lens profile and the saved toggle state (no edit, no history)."""
        if not hasattr(self, "lens_cb"):
            return
        a = getattr(self, "_lens_auto", None)
        have = a is not None or bool(self.base_settings.get("lens_key"))
        key = (a or self.base_settings).get("lens_key", "")
        self._panel_sync = True
        try:
            on = bool(self.base_settings.get("lens_on"))
            for k, (c, _tk) in self.lens_cb.items():
                c.setEnabled(have if k == "lens_on" else (have and on))
                c.setChecked(on if k == "lens_on" else bool(self.base_settings.get(k, 1)))
        finally:
            self._panel_sync = False
        self.lens_info.setText(ui_tr("lens_found", self.lang).format(key.replace("|", " ")) if have else ui_tr("lens_none", self.lang))

    def _lens_changed(self, *_a):
        if self.source is None or getattr(self, "_panel_sync", False):
            return
        a = getattr(self, "_lens_auto", None)
        on = self.lens_cb["lens_on"][0].isChecked()
        self._push_undo()
        if on:
            spec = dict(a) if a else {k: v for k, v in self.base_settings.items() if k.startswith("lens_")}
            if not spec:
                return
            spec["lens_on"] = 1
            for k in ("lens_do_dist", "lens_do_ca", "lens_do_vig"):
                spec[k] = 1 if self.lens_cb[k][0].isChecked() else 0
            self.base_settings.update(spec)
        else:
            self.base_settings["lens_on"] = 0
        self._push_history(ui_tr("hist_lens", self.lang), key="hist_lens")
        self._lens_sync()
        self._autosave_edits()
        self._render()

    def _panel_commit(self, panel, label: str, fields, key: str | None = None):
        """Stage-4: a panel edit follows the same path as a Basic slider:
        undo push, base_settings update, one history entry, render, autosave."""
        if self.source is None:
            return
        if getattr(self, "_panel_sync", False):
            return  # programmatic sync (open/undo/history), not a user edit
        vals = panel.settings()
        merged = self.effective_settings()
        if merged == self.base_settings:
            return
        self._push_undo()
        for f in fields:
            if f in vals and vals[f] != CONTRACT_DEFAULTS.get(f, 0):
                self.base_settings[f] = vals[f]
            else:
                self.base_settings.pop(f, None)
        self._push_history(label, key=key)
        self._render()

    def _hsl_live(self, _vals):
        # live preview while a slider moves: render only; the single undo / history entry is pushed by _hsl_changed on commit
        if self.source is None or getattr(self, "_panel_sync", False):
            return
        self._render()

    def _profile_changed(self, _i):
        if getattr(self, "_panel_sync", False):
            return
        name = self.profile_combo.currentData() or ""
        if (self.base_settings.get("CameraProfile") or "") == name:
            return
        self._push_undo()
        if name:
            self.base_settings["CameraProfile"] = name
        else:
            self.base_settings.pop("CameraProfile", None)
        self._render_soon()

    def _hsl_changed(self, _vals):
        self._panel_commit(self.hsl_panel, ui_tr("hist_hsl", self.lang),
                           [f for f in self.hsl_panel.settings()], key="hist_hsl")

    def _tc_changed(self, _vals):
        self._panel_commit(self.tc_panel, ui_tr("hist_tc_panel", self.lang),
                           list(self.tc_panel.settings()), key="hist_tc_panel")

    def _push_undo(self):
        self._undo.append((dict(self.base_settings), dict(self.crop_settings),
                           list(getattr(self, "local_gradients", [])),
                           list(getattr(self, "local_brushes", [])),
                           list(getattr(self, "local_spots", []))))
        self.undo_btn.setEnabled(True)

    def _push_history(self, label: str, autosave: bool = True, key: str | None = None, args: tuple = ()):
        """Append a history entry. `key` is the stable entry kind (a UI_STRINGS
        catalog key with optional format `args`); every decision uses the key,
        never the translated display text. Import entries (key == HIST_IMPORT)
        never autosave, whichever label they carry."""
        self._history.append((label, dict(self.base_settings), dict(self.crop_settings)))
        self._history_keys.append((key, args))
        QListWidgetItem(label, self.history_list)
        self.history_list.setCurrentRow(self.history_list.count() - 1)
        if autosave and key != HIST_IMPORT:
            if key == "hist_preset":
                self._autosave_soon()   # a preset click must not wait for a full session write (measured: more than the render itself)
            else:
                self._autosave_edits()

    def _autosave_soon(self, delay_ms: int = 500):
        """Coalesce rapid preset clicks into one sidecar write shortly after the last one. Flushed on image switch, save and close."""
        from PySide6.QtCore import QTimer
        t = getattr(self, "_autosave_timer", None)
        if t is None:
            t = self._autosave_timer = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._flush_autosave)
        self._autosave_pending = True
        t.start(delay_ms)

    def _flush_autosave(self):
        t = getattr(self, "_autosave_timer", None)
        if t is not None:
            t.stop()
        if getattr(self, "_autosave_pending", False):
            self._autosave_pending = False
            self._autosave_edits()
            self._taste_nudge_check()

    def _retranslate_history(self):
        """Rebuild visible history labels from their catalog keys."""
        self.history_list.clear()
        for (label, _b, _c), (key, args) in zip(self._history, self._history_keys):
            text = ui_tr(key, self.lang).format(*args) if key else label
            self.history_list.addItem(QListWidgetItem(text))
        self.history_list.setCurrentRow(self.history_list.count() - 1)

    def _autosave_edits(self):
        """Persist the edit session beside the photo; the photo itself is never written.
        Any failure is visible (title marker + status line); nothing claims saved state."""
        if self.source_path is None:
            return
        try:
            persist.save(self.source_path, self.base_settings,
                         getattr(self, "crop_settings", None), self._history,
                         getattr(self, "_current_preset", None),
                         (self.source.width, self.source.height) if self.source is not None else None,
                         history_keys=self._history_keys,
                         local={"gradients": getattr(self, "local_gradients", []),
                                "brushes": getattr(self, "local_brushes", []),
                                "spots": getattr(self, "local_spots", []),
                                "shadow": (self._shadow_state() if self._shadow_state().get("id") else {})})
        except persist.IncompatibleSidecar as e:
            self._mark_unsaved(str(e))
        except OSError as e:
            # the photo's folder is not writable: keep the edits in the user data folder instead, and say where
            try:
                self._mirror_edits()
                self.statusBar().showMessage(ui_tr("saved_alt", self.lang).format(str(projects.store_dir())))
            except Exception as e2:
                self._mark_unsaved(f"sidecar write failed: {e}; backup failed: {e2}")
        else:
            try:
                projects.mirror_path(self.source_path).unlink(missing_ok=True)   # redundant cache copy; the sidecar now holds the state
            except OSError:
                pass
            self._clear_unsaved()

    def _mirror_edits(self):
        state = persist.make_state(self.base_settings, getattr(self, "crop_settings", None), self._history,
                                   getattr(self, "_current_preset", None),
                                   (self.source.width, self.source.height) if self.source is not None else None,
                                   self._history_keys,
                                   {"gradients": getattr(self, "local_gradients", []),
                                    "brushes": getattr(self, "local_brushes", []),
                                    "spots": getattr(self, "local_spots", [])})
        projects.write_mirror(self.source_path, state)

    def _save_now(self):
        """Ctrl+S / Save button: write the edit state now and say so."""
        self._autosave_pending = False
        if self.source_path is None:
            self.statusBar().showMessage(ui_tr("save_none", self.lang)); return
        self._autosave_edits()
        if not getattr(self, "_unsaved_reason", None):
            self.statusBar().showMessage(ui_tr("saved_ok", self.lang) + " " + Path(self.source_path).name)

    def restore_session(self):
        """On launch: put the recent projects back in the library/filmstrip and reopen the last photo with its edits."""
        try:
            items = projects.recent(24)
            for p in items:
                try:
                    self._add_photo_tiles(p)
                except Exception:
                    pass
            last = projects.last_open()
            if last:
                self.open_image(last)
            self.statusBar().showMessage(ui_tr("proj_restored", self.lang).format(n=len(items)))
            return len(items)
        except Exception:
            return 0

    def _mark_unsaved(self, reason: str):
        self._unsaved_reason = reason
        self.setWindowTitle("Elmohamdy Darkroom - EDITS NOT SAVED")
        self.statusBar().showMessage(f"Edits NOT saved: {reason}")

    def _clear_unsaved(self):
        if getattr(self, "_unsaved_reason", None):
            self._unsaved_reason = None
            self.setWindowTitle("Elmohamdy Darkroom")
            self.statusBar().showMessage("Edits auto-saved to sidecar. Original untouched.")

    def _history_jump(self, item: QListWidgetItem):
        row = self.history_list.row(item)
        if 0 <= row < len(self._history):
            self._push_undo()
            self.base_settings = dict(self._history[row][1])
            self.crop_settings = dict(self._history[row][2])
            self._sync_sliders_from(self.base_settings)
            self.statusBar().showMessage(ui_tr("status_hist_back", self.lang).format(self._history[row][0]))
            self._autosave_edits()
            self._render()

    def _copy_adjustments(self):
        """Copy every global develop setting shown for the open photo (sliders, tone curve, HSL / B&W, tone-curve panel). Crop and local edits are not copied (stated in the status line)."""
        if self.source is None:
            return
        eff = self.effective_settings()
        for k in set(self.crop_settings) | {"GradientBasedCorrections", "CircularGradientBasedCorrections"}:
            eff.pop(k, None)
        for k in [k for k in eff if k.startswith("lens_")]:
            eff.pop(k)   # the lens profile belongs to one photo (its EXIF), never copied
        self._adj_clip = eff  # basic rows + curve + HSL/B&W + tone-curve panel + color-balance rows, as currently shown (uncommitted panel values included)
        self.paste_adj_btn.setEnabled(True)
        self.statusBar().showMessage(ui_tr("status_copied", self.lang).format(len(self._adj_clip)))

    def _paste_adjustments(self):
        """Replace the open photo's global develop settings with the copied set (one undo step, one history entry)."""
        if self.source is None or self._adj_clip is None:
            return
        self._push_undo()
        _own_lens = {k: v for k, v in self.base_settings.items() if k.startswith("lens_")}
        self.base_settings = dict(self._adj_clip)  # this photo's own crop and local edits are untouched
        self.base_settings.update(_own_lens)
        self._current_preset = None  # the settings are no longer a named preset
        self._sync_sliders_from(self.base_settings)
        self._push_history(ui_tr("hist_paste_adj", self.lang), key="hist_paste_adj")
        self.statusBar().showMessage(ui_tr("status_pasted", self.lang).format(len(self._adj_clip)))
        self._autosave_edits()
        self._render()

    def _undo_last(self):
        if not self._undo:
            return
        entry = self._undo.pop()
        self.base_settings, self.crop_settings = entry[0], entry[1]
        if len(entry) >= 5:
            self.local_gradients, self.local_brushes, self.local_spots = entry[2], entry[3], entry[4]
        self._sync_sliders_from(self.base_settings)
        self.undo_btn.setEnabled(bool(self._undo))
        self._autosave_edits()
        self._render()

    # ---- masks (r272) -----------------------------------------------------
    _MASK_PAGES = {"color": 0, "lum": 1, "radial": 2, "linear": 3, "ai": 4}
    _MASK_NAMES = {"color": "colour range", "lum": "luminosity", "radial": "radial", "linear": "linear", "ai": "AI select", "skin": "auto skin", "sky": "auto sky"}
    _MASK_KIND_LABEL = {"color": "colour", "luminosity": "luminosity", "radial": "radial", "linear": "linear", "ai": "AI select", "skin": "auto skin", "hair": "auto hair", "clothes": "auto clothes", "sky": "auto sky"}

    def _mask_kind_set(self, key):
        self.mask_kind = key
        self.mask_stack.setCurrentIndex(self._MASK_PAGES[key])
        if key != "color" and self.mask_pick_btn.isChecked():
            self.mask_pick_btn.setChecked(False)
        if key != "ai" and self.mask_ai_btn.isChecked():
            self.mask_ai_btn.setChecked(False)
        self._mask_params_changed()

    def _mask_current_spec(self):
        v = {k: sl.value() for k, sl in self.mask_sliders.items()}
        k = self.mask_kind
        if k == "ai":
            return None                      # AI components only exist once an object was clicked (they go straight to the pending list)
        if k == "color":
            sp = {"kind": "color", "hue": float(v["hue"]), "hue_range": float(v["hue_range"]),
                  "sat_min": v["sat_min"] / 100.0, "sat_max": v["sat_max"] / 100.0, "soft": 10.0}
        elif k == "lum":
            sp = {"kind": "luminosity", "lo": v["lum_lo"] / 100.0, "hi": v["lum_hi"] / 100.0, "soft": 0.08}
        elif k == "radial":
            cx, cy, r = v["cx"] / 100.0, v["cy"] / 100.0, v["size"] / 200.0
            sp = {"kind": "radial", "Left": cx - r, "Right": cx + r, "Top": cy - r, "Bottom": cy + r, "Feather": float(v["feather"])}
        else:
            import math
            a = math.radians(v["angle"]); pos = v["pos"] / 100.0; hw = max(v["width"], 1) / 200.0
            dx, dy = math.cos(a), math.sin(a)       # direction of increasing mask (0 at "zero", 1 at "full")
            sp = {"kind": "linear", "ZeroX": 0.5 + dx * (pos - 0.5 - hw), "ZeroY": 0.5 + dy * (pos - 0.5 - hw),
                  "FullX": 0.5 + dx * (pos - 0.5 + hw), "FullY": 0.5 + dy * (pos - 0.5 + hw), "MaskValue": 1.0}
        if self.mask_invert_cb.isChecked():
            sp["invert"] = True
        sp["op"] = self.mask_op
        return sp

    def _mask_params_changed(self, *_a):
        if getattr(self, "source", None) is not None and self.mask_show_cb.isChecked():
            self._render()

    def _mask_pick_toggled(self, on):
        if self.canvas is None:
            return
        self.canvas.set_local_mode("mask_pick" if on else None)

    def _mask_pick_at(self, x, y):
        """Click on the preview: sample the colour under the point, set the hue slider (and a sensible saturation floor)."""
        import numpy as np
        src = self._preview_source()
        w, h = src.size
        px = src.convert("RGB").getpixel((min(max(int(x * w), 0), w - 1), min(max(int(y * h), 0), h - 1)))
        c = np.array([[px]], dtype=np.float32) / 255.0
        hh, ss, _ = maskops._hsv(c)
        self.mask_sliders["hue"].setValue(int(round(float(hh[0, 0]))) % 361)
        self.mask_sliders["sat_min"].setValue(max(0, int(float(ss[0, 0]) * 100) - 25))
        self.mask_pick_btn.blockSignals(True); self.mask_pick_btn.setChecked(False); self.mask_pick_btn.blockSignals(False)
        self.canvas.set_local_mode(None)
        self.statusBar().showMessage("Picked colour RGB %d,%d,%d: hue %d" % (px[0], px[1], px[2], self.mask_sliders["hue"].value()))
        self._mask_params_changed()

    def _mask_ai_toggled(self, on):
        if self.canvas is None:
            return
        if on:
            from .. import aiselect
            ok, why = aiselect.availability()
            if not ok:
                self.mask_ai_btn.blockSignals(True); self.mask_ai_btn.setChecked(False); self.mask_ai_btn.blockSignals(False)
                self.statusBar().showMessage(ui_tr("mask_ai_missing", self.lang) + why)
                return
            if self.mask_pick_btn.isChecked():
                self.mask_pick_btn.setChecked(False)
        self.canvas.set_local_mode("mask_ai" if on else None)

    def _mask_ai_edge_params(self):
        v = {k: self.mask_sliders[k].value() for k in ("ai_grow", "ai_feather", "ai_snap")}
        out = {}
        if v["ai_grow"]: out["grow"] = float(v["ai_grow"])
        if v["ai_feather"]: out["feather"] = float(v["ai_feather"])
        if v["ai_snap"]: out["snap"] = v["ai_snap"] / 100.0
        return out

    def _mask_ai_edge_changed(self, *_a):
        """Edge sliders (Expand/Contract, Feather, Snap to edges) edit the LAST pending AI component live."""
        if self.mask_pending and self.mask_pending[-1].get("kind") == "ai":
            sp = self.mask_pending[-1]
            for k in ("grow", "feather", "snap"):
                sp.pop(k, None)
            sp.update(self._mask_ai_edge_params())
        self._mask_params_changed()

    def _mask_ai_at(self, x, y):
        """Click on the preview: run the local MobileSAM model on the preview image and add the object as a pending component."""
        import numpy as np
        from .. import aiselect
        if self.source is None:
            return
        self.statusBar().showMessage(ui_tr("mask_ai_busy", self.lang)); QApplication.processEvents()
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            rgb = np.asarray(self._preview_source().convert("RGB"))
            sp = aiselect.segment(rgb, [(min(max(float(x), 0.0), 1.0), min(max(float(y), 0.0), 1.0))])
        except Exception as e:
            self.statusBar().showMessage("AI select failed: %s" % e)
            return
        finally:
            QApplication.restoreOverrideCursor()
        if self.mask_invert_cb.isChecked():
            sp["invert"] = True
        sp["op"] = self.mask_op
        sp.update(self._mask_ai_edge_params())
        self.mask_pending.append(sp)
        self.statusBar().showMessage("AI select: component %d added (%s)" % (len(self.mask_pending), self.mask_op))
        self._mask_pending_refresh()

    def _mask_pending_refresh(self):
        self.mask_pending_list.clear()
        for i, sp in enumerate(self.mask_pending, 1):
            self.mask_pending_list.addItem("%d. %s %s%s" % (i, sp.get("op", "add"), self._MASK_KIND_LABEL[sp["kind"]],
                                                            " (inverted)" if sp.get("invert") else ""))
        self._mask_params_changed()

    def _mask_add_component(self):
        sp = self._mask_current_spec()
        if sp is None:
            return                           # AI select: click the object instead
        self.mask_pending.append(sp)
        self._mask_pending_refresh()

    def _mask_add_scene(self, kind):
        """Auto skin / hair / clothes / sky: add the learned mask (darkroom.aimask) as a pending component."""
        if self.source is None:
            return
        from .. import aimask
        if kind != "sky":
            # skin / hair / clothes ship inside the app; a source checkout without the bundled model
            # fetches it once, with the same size + hash contract, instead of failing silently.
            if not aimask.model_ready(kind):
                mb = aimask.MODEL_INFO[kind][2] / 1e6
                r = QMessageBox.question(self, ui_tr("mask_sky_dl_title", getattr(self, "lang", "en")),
                                         ui_tr("mask_model_dl_body", getattr(self, "lang", "en")) % (kind, mb),
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if r != QMessageBox.Yes:
                    self.statusBar().showMessage("Auto %s: needs the one-time %.1f MB model download" % (kind, mb))
                    return
                try:
                    self.statusBar().showMessage("Downloading the %s model (%.1f MB)..." % (kind, mb))
                    aimask.fetch_model(kind)
                    self.statusBar().showMessage("%s model downloaded and verified (sha256)" % kind)
                except Exception:
                    self.statusBar().showMessage("Auto %s: the %.1f MB model download failed; nothing was changed" % (kind, mb))
                    return
        if kind == "sky":
            if not aimask.sky_ready():
                mb = aimask.SKY_BYTES / 1e6
                r = QMessageBox.question(self, ui_tr("mask_sky_dl_title", getattr(self, "lang", "en")),
                                         ui_tr("mask_sky_dl_body", getattr(self, "lang", "en")) % mb,
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if r != QMessageBox.Yes:
                    self.statusBar().showMessage("Auto sky: needs the one-time %.0f MB sky model download" % mb)
                    return
                try:
                    self.statusBar().showMessage("Downloading the sky model (%.0f MB)..." % mb)
                    aimask.fetch_sky(progress=lambda done, total: self.statusBar().showMessage(
                        "Downloading the sky model: %d%% of %.0f MB" % (100 * done // max(total, 1), mb)))
                    self.statusBar().showMessage("Sky model downloaded and verified (sha256)")
                except Exception:
                    self.statusBar().showMessage("Auto sky: the %.0f MB model download failed; nothing was changed" % mb)
                    return
        sp = {"kind": kind, "op": self.mask_op}
        if self.mask_invert_cb.isChecked():
            sp["invert"] = True
        self.mask_pending.append(sp)
        self.statusBar().showMessage("Auto %s: component %d added (%s)" % (kind, len(self.mask_pending), self.mask_op))
        self._mask_pending_refresh()

    def _mask_remove_component(self):
        if self.mask_pending:
            self.mask_pending.pop()
        self._mask_pending_refresh()

    def _mask_specs_for_view(self):
        if self.mask_pending:
            return list(self.mask_pending)
        sp = self._mask_current_spec()
        return [sp] if sp is not None else []

    def _mask_create_layer(self):
        if self.source is None:
            return
        subset = self._local_subset()
        if not subset:
            self.statusBar().showMessage(ui_tr("mask_need_adjust", self.lang))
            return
        specs = self._mask_specs_for_view()
        if not specs:
            self.statusBar().showMessage(ui_tr("mask_ai_click", self.lang))
            return
        _op, _luma = self._local_layer_mods()
        self._push_undo()
        names = []
        for sp in specs:
            n = self._MASK_KIND_LABEL[sp["kind"]]
            if n not in names: names.append(n)
        layer = {"masks": specs, "subset": subset, "name": "Mask: " + " + ".join(names)}
        if _op < 1.0:
            layer["opacity"] = _op
        if _luma is not None:
            layer["luma"] = list(_luma)
        self.local_brushes.append(layer)
        self.mask_pending = []
        self._mask_pending_refresh()
        self.statusBar().showMessage("Mask layer added (%d local edit(s) active)" % (len(self.local_gradients) + len(self.local_brushes) + len(self.local_spots)))
        self._autosave_edits()
        self._render()

    def _mask_overlay(self, out):
        """Preview-only red overlay of the mask being built (never exported, never saved)."""
        import numpy as np
        arr = np.asarray(out.convert("RGB"), dtype=np.float32) / 255.0
        m = maskops.build_mask(arr, self._mask_specs_for_view())[..., None]
        red = np.array([1.0, 0.0, 0.0], dtype=np.float32)
        arr = arr * (1.0 - 0.55 * m) + red * (0.55 * m)
        return Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8))

    # ---- local tools (R246) --------------------------------------------
    def _local_subset(self) -> dict:
        """Global-name subset for the engine stages (brush path). Sliders are
        in Lightroom slider units (stops / percent)."""
        subset = {}
        exp = self.local_sliders["LocalExposure2012"].value() / 10.0
        if exp:
            subset["Exposure2012"] = exp
        for slider_key, engine_key in (("LocalContrast2012", "Contrast2012"),
                                       ("LocalHighlights2012", "Highlights2012"),
                                       ("LocalShadows2012", "Shadows2012"),
                                       ("LocalClarity2012", "Clarity2012"),
                                       ("LocalDehaze", "Dehaze"),
                                       ("LocalSaturation", "Saturation"),
                                       ("LocalSharpness", "Sharpness")):
            v = self.local_sliders[slider_key].value()
            if v:
                subset[engine_key] = v
        return subset

    def _local_layer_mods(self) -> tuple[float, tuple[float, float] | None]:
        """Layer opacity (0..1) and luma range (lo, hi in 0..1, or None when unrestricted) from the Local sliders."""
        op = self.local_sliders["LocalOpacity"].value() / 100.0
        lo = self.local_sliders["LocalLumaMin"].value() / 100.0
        hi = self.local_sliders["LocalLumaMax"].value() / 100.0
        return op, (None if (lo <= 0.0 and hi >= 1.0) else (lo, hi))

    def _local_tool_toggled(self, key: str, checked: bool):
        if self.canvas is not None:
            self.canvas.set_local_mode(key if checked else None)

    def _clone_pick_toggled(self, on):
        if self.canvas is None:
            return
        if on:
            self.canvas.set_local_mode("clone_source")
            self.statusBar().showMessage(ui_tr("clone_pick_hint", self.lang))
        else:
            clone_on = any(b.objectName() == "localToolClone" and b.isChecked() for b in self.local_tool_group.buttons())
            self.canvas.set_local_mode("clone" if clone_on else None)

    def _local_gesture(self, mode, payload):
        if self.source is None:
            return
        if mode == "clone_source":
            self._clone_source = (float(payload[0]), float(payload[1]))
            self.clone_pick_btn.blockSignals(True); self.clone_pick_btn.setChecked(False); self.clone_pick_btn.blockSignals(False)
            self.canvas.set_local_mode("clone")
            if not any(b.objectName() == "localToolClone" and b.isChecked() for b in self.local_tool_group.buttons()):
                self.local_tool_group.buttons()[[b.objectName() for b in self.local_tool_group.buttons()].index("localToolClone")].setChecked(True)
            self.statusBar().showMessage(ui_tr("clone_source_set", self.lang).format(payload[0] * 100, payload[1] * 100))
            return
        if mode == "wb_pick":
            self._wb_pick_at(float(payload[0]), float(payload[1]))
            return
        if mode == "mask_pick":
            self._mask_pick_at(float(payload[0]), float(payload[1]))
            return
        if mode == "mask_ai":
            self._mask_ai_at(float(payload[0]), float(payload[1]))
            return
        subset = self._local_subset()
        if mode == "gradient":
            (zx, zy), (fx, fy) = payload
            if abs(fx - zx) < 0.01 and abs(fy - zy) < 0.01:
                # click without a real drag: start==end would build a degenerate
                # full-image mask. Ignore and say so.
                self.statusBar().showMessage("Gradient needs a drag (start and end differ); nothing added")
                return
            # native Lightroom correction dict: only modern PV2012 local names
            # localmask translates (exposure + clarity; documented scope).
            _op, _luma = self._local_layer_mods()
            corr = {"CorrectionActive": True, "CorrectionAmount": _op,
                    "CorrectionMasks": [{"What": "Mask/Gradient", "ZeroX": zx, "ZeroY": zy,
                                         "FullX": fx, "FullY": fy, "MaskValue": 1.0}]}
            for _lk, _gk in localmask.LOCAL_MAP.items():
                if _gk in subset and _lk != "LocalLuminanceNoise":
                    corr[_lk] = subset[_gk]
            if "Saturation" in subset:
                corr["LocalSaturation"] = subset["Saturation"] / 100.0  # legacy local field is a fraction
            if "Sharpness" in subset:
                corr["LocalSharpness"] = subset["Sharpness"] / 100.0
            if _luma is not None:
                corr["LumaRangeMin"], corr["LumaRangeMax"] = _luma
            self._push_undo()
            self.local_gradients.append(corr)
        elif mode == "brush":
            self._push_undo()
            _op, _luma = self._local_layer_mods()
            _b = {"strokes": [{"points": payload,
                               "radius": self.local_brush_size.value() / 200.0,
                               "feather": 50, "flow": 100}],
                  "subset": subset}
            if _op < 1.0:
                _b["opacity"] = _op
            if _luma is not None:
                _b["luma"] = list(_luma)
            self.local_brushes.append(_b)
        elif mode == "clone":
            # painted clone/heal brush: stored in local_spots as kind="brush"
            self._push_undo()
            import numpy as np
            base = lrrender.render(self._preview_source(), self.effective_settings())
            arr = np.asarray(base.convert("RGB"), dtype=np.float32) / 255.0
            radius = self.local_brush_size.value() / 200.0
            x0, y0 = payload[0]
            if self._clone_source is not None:
                sx, sy = self._clone_source        # manual source: same offset for every stroke start
            else:
                sx, sy = spotheal.auto_source(arr, x0, y0, min(radius, 0.05))
            self.local_spots.append({"kind": "brush",
                                     "strokes": [{"points": [tuple(p) for p in payload], "radius": radius,
                                                  "feather": 50, "flow": 100}],
                                     "dx": sx - x0, "dy": sy - y0,
                                     "mode": self.local_spot_mode.currentData()})
        elif mode == "spot":
            self._push_undo()
            import numpy as np
            x, y = payload
            base = lrrender.render(self._preview_source(), self.effective_settings())
            arr = np.asarray(base.convert("RGB"), dtype=np.float32) / 255.0
            sx, sy = spotheal.auto_source(arr, x, y, 0.02)
            self.local_spots.append({"x": x, "y": y, "radius": 0.02,
                                     "src_x": sx, "src_y": sy,
                                     "mode": self.local_spot_mode.currentData()})
        # one-shot tool: release the button and the canvas mode after a gesture
        self.local_tool_group.setExclusive(False)
        for b in self.local_tool_group.buttons():
            b.setChecked(False)
        self.local_tool_group.setExclusive(True)
        self.canvas.set_local_mode(None)
        n = len(self.local_gradients) + len(self.local_brushes) + len(self.local_spots)
        self.statusBar().showMessage(f"Local {mode} added ({n} local edit(s) active)")
        self._autosave_edits()
        self._render()

    # ---- Layers list helpers ----------------------------------------------
    def _layer_refs(self):
        refs = [("gradient", i) for i in range(len(self.local_gradients))]
        refs += [("brush", i) for i in range(len(self.local_brushes))]
        refs += [("spot", i) for i in range(len(self.local_spots))]
        return refs

    def _layers_sync(self):
        """Rebuild the Layers list when the set of local edits changed (cheap identity check)."""
        sig = tuple(id(d) for d in self.local_gradients + self.local_brushes + self.local_spots)
        if sig == getattr(self, "_layers_sig", None):
            return
        self._layers_sig = sig
        cur = self.layers_list.currentRow()
        self.layers_list.blockSignals(True)
        self.layers_list.clear()
        for n, (kind, i) in enumerate(self._layer_refs(), 1):
            _nm = "clone" if (kind == "spot" and self.local_spots[i].get("kind") == "brush") else kind
            _d = self._layer_dict(kind, i)
            _lbl = "%d. %s" % (n, (_d.get("name") or ui_tr("layer_" + _nm, self.lang)))
            if _d.get("hidden"):
                _lbl += " (%s)" % ui_tr("layer_hidden", self.lang)
            self.layers_list.addItem(_lbl)
        _n = self.layers_list.count()
        self.layers_list.setFixedHeight(40 if _n == 0 else min(110, 12 + _n * max(self.layers_list.sizeHintForRow(0), 20)))
        if 0 <= cur < self.layers_list.count():
            self.layers_list.setCurrentRow(cur)
        self.layers_list.blockSignals(False)
        self._layer_selected(self.layers_list.currentRow())

    def _layer_values(self, kind, i):
        """(opacity 0-100, luma_lo 0-100, luma_hi 0-100) of a layer; None for spots."""
        if kind == "gradient":
            g = self.local_gradients[i]
            return (round(g.get("CorrectionAmount", 1.0) * 100),
                    round(g.get("LumaRangeMin", 0.0) * 100), round(g.get("LumaRangeMax", 1.0) * 100))
        if kind == "brush":
            b = self.local_brushes[i]
            lu = b.get("luma") or [0.0, 1.0]
            return (round(b.get("opacity", 1.0) * 100), round(lu[0] * 100), round(lu[1] * 100))
        if self.local_spots[i].get("kind") == "brush":   # clone brush: opacity only
            return (round(self.local_spots[i].get("opacity", 1.0) * 100), 0, 100)
        return None

    def _layer_selected(self, row):
        refs = self._layer_refs()
        vals = None
        if 0 <= row < len(refs):
            vals = self._layer_values(*refs[row])
        _clone = (0 <= row < len(refs) and refs[row][0] == "spot" and self.local_spots[refs[row][1]].get("kind") == "brush")
        for _f, sl in self.layer_sliders.items():
            sl.setEnabled(vals is not None and (not _clone or _f == "opacity"))
        self.layer_delete_btn.setEnabled(0 <= row < len(refs))
        _ok = 0 <= row < len(refs)
        self.layer_name_edit.setEnabled(_ok)
        self.layer_hide_btn.setEnabled(_ok)
        self.layer_up_btn.setEnabled(_ok and row > 0 and refs[row - 1][0] == refs[row][0])
        self.layer_down_btn.setEnabled(_ok and row + 1 < len(refs) and refs[row + 1][0] == refs[row][0])
        if _ok:
            _d = self._layer_dict(*refs[row])
            self.layer_name_edit.setText(_d.get("name") or "")
            self.layer_hide_btn.setText(ui_tr("layer_show" if _d.get("hidden") else "layer_hide", self.lang))
        else:
            self.layer_name_edit.setText("")
        if vals is not None:
            for sl, v in zip(self.layer_sliders.values(), vals):
                sl.blockSignals(True); sl.setValue(v); sl.blockSignals(False)
        elif 0 <= row < len(refs):
            self.statusBar().showMessage(ui_tr("layer_spot_na", self.lang))

    def _layer_list(self, kind):
        return {"gradient": self.local_gradients, "brush": self.local_brushes, "spot": self.local_spots}[kind]

    def _layer_dict(self, kind, i):
        return self._layer_list(kind)[i]

    def _layer_replace(self, kind, i, new, select_row=None):
        """Replace one layer dict (undo snapshots keep the old object) and refresh."""
        self._push_undo()
        self._layer_list(kind)[i] = new
        self._autosave_edits()
        self._render()
        if select_row is not None and 0 <= select_row < self.layers_list.count():
            self.layers_list.setCurrentRow(select_row)

    def _layer_rename(self):
        row = self.layers_list.currentRow()
        refs = self._layer_refs()
        if not (0 <= row < len(refs)):
            return
        kind, i = refs[row]
        old = self._layer_dict(kind, i)
        name = self.layer_name_edit.text().strip()
        if name == (old.get("name") or ""):
            return
        new = dict(old)
        if name: new["name"] = name
        else: new.pop("name", None)
        self._layer_replace(kind, i, new, row)

    def _layer_toggle_hidden(self):
        row = self.layers_list.currentRow()
        refs = self._layer_refs()
        if not (0 <= row < len(refs)):
            return
        kind, i = refs[row]
        new = dict(self._layer_dict(kind, i))
        if new.get("hidden"): new.pop("hidden")
        else: new["hidden"] = True
        self._layer_replace(kind, i, new, row)

    def _layer_move(self, delta):
        """Reorder within the same kind. Render order is gradients, then brushes, then
        spots/clones, so cross-kind moves are not offered; within a kind the order is
        the application order (it matters for overlapping brushes and clones)."""
        row = self.layers_list.currentRow()
        refs = self._layer_refs()
        if not (0 <= row < len(refs)):
            return
        kind, i = refs[row]
        j = i + delta
        lst = self._layer_list(kind)
        if not (0 <= j < len(lst)):
            return
        self._push_undo()
        lst[i], lst[j] = lst[j], lst[i]
        self._autosave_edits()
        self._render()
        self.layers_list.setCurrentRow(row + delta)

    @staticmethod
    def _visible(items):
        return [d for d in items if not d.get("hidden")]

    def _layer_press(self):
        self._layer_dragging = True
        self._push_undo()

    def _layer_release(self):
        self._layer_dragging = False

    def _layer_edit(self, _v=None):
        row = self.layers_list.currentRow()
        refs = self._layer_refs()
        if not (0 <= row < len(refs)):
            return
        kind, i = refs[row]
        if kind == "spot" and self.local_spots[i].get("kind") != "brush":
            return
        op = self.layer_sliders["opacity"].value() / 100.0
        lo = self.layer_sliders["luma_min"].value() / 100.0
        hi = self.layer_sliders["luma_max"].value() / 100.0
        if not self._layer_dragging:
            self._push_undo()
        # replace the dict (undo snapshots hold the old object), never mutate in place
        if kind == "spot":
            sp = dict(self.local_spots[i])
            if op < 1.0: sp["opacity"] = op
            else: sp.pop("opacity", None)
            self.local_spots[i] = sp
        elif kind == "gradient":
            g = dict(self.local_gradients[i]); g["CorrectionAmount"] = op
            if (lo, hi) != (0.0, 1.0):
                g["LumaRangeMin"], g["LumaRangeMax"] = lo, hi
            else:
                g.pop("LumaRangeMin", None); g.pop("LumaRangeMax", None)
            self.local_gradients[i] = g
        else:
            b = dict(self.local_brushes[i])
            if op < 1.0: b["opacity"] = op
            else: b.pop("opacity", None)
            if (lo, hi) != (0.0, 1.0): b["luma"] = [lo, hi]
            else: b.pop("luma", None)
            self.local_brushes[i] = b
        self._layers_sig = tuple(id(d) for d in self.local_gradients + self.local_brushes + self.local_spots)
        self._autosave_edits()
        self._render()

    def _layer_delete(self):
        row = self.layers_list.currentRow()
        refs = self._layer_refs()
        if not (0 <= row < len(refs)):
            return
        kind, i = refs[row]
        self._push_undo()
        lst = {"gradient": self.local_gradients, "brush": self.local_brushes, "spot": self.local_spots}[kind]
        lst.pop(i)
        self._autosave_edits()
        self._render()

    def _local_clear(self):
        if self.local_gradients or self.local_brushes or self.local_spots:
            self._push_undo()
            self.local_gradients, self.local_brushes, self.local_spots = [], [], []
            self._autosave_edits()
            self._render()
            self.statusBar().showMessage("Local edits cleared")

    # ---- presets -------------------------------------------------------
    def _add_header(self, text: str):
        item = QListWidgetItem(text.upper())
        item.setFlags(Qt.NoItemFlags)
        from PySide6.QtGui import QColor
        from PySide6.QtCore import QSize as _QS
        item.setForeground(QColor(GOLD))
        item.setSizeHint(_QS(200, 22))
        self.preset_list.addItem(item)
        if getattr(self, "_lib_view", None) is None:
            self._default_rows.append(("h", text))

    def _add_preset_item(self, preset_index: int):
        name, _settings = self._presets[preset_index]
        item = QListWidgetItem(name)
        item.setData(Qt.UserRole, preset_index)
        self.preset_list.addItem(item)
        if getattr(self, "_lib_view", None) is None:
            self._default_rows.append(("p", preset_index))
        return item

    # ---- recent / favourite presets (kept in the user data folder, never in the preset files) ----
    def _pkey(self, idx: int) -> str:
        import hashlib
        name, st = self._presets[idx]
        return name + "#" + hashlib.sha1(json.dumps(st, sort_keys=True, default=str).encode()).hexdigest()[:8]

    def _prefs_file(self):
        return projects.store_dir() / "preset_prefs.json"

    def _prefs(self) -> dict:
        try:
            d = json.loads(self._prefs_file().read_text(encoding="utf-8"))
            return {"recent": list(d.get("recent", [])), "fav": list(d.get("fav", []))}
        except Exception:
            return {"recent": [], "fav": []}

    def _save_prefs(self, d: dict):
        try:
            self._prefs_file().write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def _key_index(self) -> dict:
        if getattr(self, "_pkey_cache", None) is None or len(self._pkey_cache) != len(self._presets):
            self._pkey_cache = {self._pkey(i): i for i in range(len(self._presets))}
        return self._pkey_cache

    def _note_recent(self, idx: int):
        d = self._prefs(); k = self._pkey(idx)
        d["recent"] = [k] + [x for x in d["recent"] if x != k]
        d["recent"] = d["recent"][:20]
        self._save_prefs(d)
        self._update_fav_btn(idx)

    def _current_idx(self):
        return getattr(self, "_current_preset_idx", None)

    def _update_fav_btn(self, idx):
        if idx is None or not hasattr(self, "fav_btn"):
            return
        isfav = self._pkey(idx) in self._prefs()["fav"]
        nm = self._presets[idx][0]
        self.fav_btn.setText(("\u2605 " if isfav else "\u2606 ") + (nm if len(nm) <= 12 else nm[:11] + "\u2026"))
        self.fav_btn.setToolTip(nm)

    def _toggle_favorite(self):
        idx = self._current_idx()
        if idx is None:
            self.statusBar().showMessage(ui_tr("fav_none", self.lang)); return
        d = self._prefs(); k = self._pkey(idx)
        if k in d["fav"]:
            d["fav"].remove(k); msg = ui_tr("fav_removed", self.lang)
        else:
            d["fav"].insert(0, k); msg = ui_tr("fav_added", self.lang)
        self._save_prefs(d); self._update_fav_btn(idx)
        self.statusBar().showMessage(msg.format(self._presets[idx][0]))
        if self._lib_view == "__fav":
            self._on_library_changed(self.library_combo.currentIndex())

    def _on_library_changed(self, i: int):
        """Show the built-in + imported presets, or one bundled library. Libraries are listed one at a
        time (thousands of rows at once would freeze the list and the accessibility tree)."""
        lib = self.library_combo.itemData(i)
        self.preset_list.blockSignals(True)
        self.preset_list.clear()
        self._lib_view = lib
        if lib is None:
            rows, self._default_rows = list(self._default_rows), []
            for kind, v in rows:
                if kind == "h":
                    self._add_header(v)
                else:
                    self._add_preset_item(v)
        elif lib in ("__recent", "__fav"):
            keys = self._prefs()["recent" if lib == "__recent" else "fav"]
            self._add_header(ui_tr("lib_recent" if lib == "__recent" else "lib_fav", self.lang))
            ki = self._key_index()
            for k in keys:
                if k in ki:
                    self._add_preset_item(ki[k])
        else:
            start, end, title = self._lib_ranges[lib]
            self._add_header(title)
            for k in range(start, end):
                self._add_preset_item(k)
        self.preset_list.blockSignals(False)
        self._refresh_thumbnails()

    def _load_presets(self):
        self._default_rows = []
        self._lib_view = None
        for f in sorted(PRESETS_DIR.glob("series-*.json")):
            data = json.loads(f.read_text())
            self._add_header(data["series"])
            for pr in data["presets"]:
                self._presets.append((pr["name"], pr["settings"]))
                self._add_preset_item(len(self._presets) - 1)
        # Bundled libraries: separate named groups, picked in the combo above the list. Thumbnails are
        # not rendered for them (thousands of live previews would freeze the window).
        self._library_rows = set()
        self.library_counts = {}
        self._lib_ranges = {}
        for f in sorted(PRESETS_DIR.glob("library-*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                prs = data["presets"]
            except (OSError, ValueError, KeyError):
                continue
            lid = data.get("library", f.stem)
            start = len(self._presets)
            for pr in prs:
                self._presets.append((pr["name"], pr["settings"]))
                self._library_rows.add(len(self._presets) - 1)
            title = "%s (%d)" % (data.get("series", f.stem), len(prs))
            self._lib_ranges[lid] = (start, len(self._presets), title)
            self.library_counts[lid] = len(prs)
            self.library_combo.addItem(title, lid)
        try:
            for f in sorted((projects.store_dir() / "presets_user").glob("library-user-*.json")):
                self._register_user_library(json.loads(f.read_text(encoding="utf-8")), combo=True)
        except Exception:
            pass
        self.library_combo.addItem(ui_tr("lib_recent", getattr(self, "lang", "en")), "__recent")
        self.library_combo.addItem(ui_tr("lib_fav", getattr(self, "lang", "en")), "__fav")
        self._refresh_thumbnails()

    def _register_user_library(self, data: dict, combo: bool = True):
        prs = data.get("presets") or []
        if not prs: return None
        lid = data.get("library", "user"); start = len(self._presets)
        for pr in prs:
            self._presets.append((pr["name"], pr["settings"])); self._library_rows.add(len(self._presets) - 1)
        title = "%s (%d)" % (data.get("series", lid), len(prs))
        self._lib_ranges[lid] = (start, len(self._presets), title); self.library_counts[lid] = len(prs)
        if combo:
            self.library_combo.addItem(title, lid)
        else:      # after startup: insert before Recent / Favorites
            pos = self.library_combo.count()
            for i in range(self.library_combo.count()):
                if self.library_combo.itemData(i) in ("__recent", "__fav"): pos = i; break
            self.library_combo.insertItem(pos, title, lid)
        self._pkey_cache = None
        return lid

    def _generate_looks(self):
        """Creates new original presets on demand (darkroom.lookgen): unbounded, seeded, unique names, damage guard, >= 8 dE from every preset."""
        if getattr(self, "_gen_thread", None) is not None: return
        import time as _time
        from PySide6.QtWidgets import QInputDialog, QProgressDialog
        n, ok = QInputDialog.getInt(self, ui_tr("gen_title", self.lang), ui_tr("gen_count", self.lang), 50, 1, 5000, 10)
        if not ok: return
        seed = int(_time.time()) % 1_000_000_000
        self._gen_args = (n, seed)
        dlg = QProgressDialog(ui_tr("gen_busy", self.lang), None, 0, 0, self); dlg.setWindowTitle(ui_tr("gen_title", self.lang)); dlg.setMinimumDuration(0); dlg.setWindowModality(Qt.WindowModal)
        dlg.show(); self._gen_dlg = dlg
        presets = [(a, b) for a, b in self._presets]
        cache = str(projects.store_dir() / "presets_user" / "descriptors-cache.npz")

        from PySide6.QtCore import QThread, Signal
        class _T(QThread):
            done = Signal(object, int, str)
            def run(self_t):
                try:
                    from .. import lookgen
                    g = lookgen.Guard(lookgen.references())
                    D = lookgen.library_descriptors(presets, g, cache)
                    out, tries = lookgen.generate(n, seed, D, {x for x, _ in presets}, g)
                    self_t.done.emit(out, tries, "")
                except Exception as e:
                    self_t.done.emit([], 0, repr(e)[:200])
        t = _T(self); self._gen_thread = t
        t.done.connect(self._generate_done); t.start()

    def _generate_done(self, out, tries, err):
        n, seed = self._gen_args
        try: self._gen_dlg.close()
        except Exception: pass
        self._gen_thread = None
        if err or not out:
            self.statusBar().showMessage(ui_tr("gen_none", self.lang) if not err else "Generate failed: " + err); return
        d = projects.store_dir() / "presets_user"; d.mkdir(parents=True, exist_ok=True)
        data = {"series": "My new looks %d" % seed, "library": "user-%d" % seed, "sources": ["generated in the app (darkroom.lookgen)"], "presets": out}
        (d / ("library-user-%d.json" % seed)).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        lid = self._register_user_library(data, combo=False)
        self.library_combo.setCurrentIndex(self.library_combo.findData(lid))
        self.statusBar().showMessage(ui_tr("gen_done", self.lang).format(len(out), data["series"], tries))

    def _refresh_thumbnails(self):
        """Live preset previews rendered through the engine on the open photo,
        or a neutral tonal swatch before a photo is loaded."""
        if self.source is not None:
            base = self.source.copy()
            base.thumbnail((PRESET_THUMB_W * 2, PRESET_THUMB_H * 2), Image.BILINEAR)
            self._thumb_base = base
        for row in range(self.preset_list.count()):
            item = self.preset_list.item(row)
            idx = item.data(Qt.UserRole)
            if idx is None or idx in getattr(self, "_library_rows", ()):
                continue
            _name, settings = self._presets[idx]
            if self._thumb_base is not None:
                thumb = lrrender.render(self._thumb_base, settings) if settings else self._thumb_base
            else:
                swatch = Image.linear_gradient("L").resize((PRESET_THUMB_W * 2, PRESET_THUMB_H * 2)).convert("RGB")
                thumb = lrrender.render(swatch, settings) if settings else swatch
            item.setIcon(QIcon(to_qpixmap(_letterbox(thumb, PRESET_THUMB_W, PRESET_THUMB_H))))

    def _preset_item_changed(self, item: QListWidgetItem | None, _prev):
        if item is None or self.source is None:
            return
        idx = item.data(Qt.UserRole)
        if idx is None:
            return
        self._apply_preset_row(idx)

    def _apply_preset_row(self, idx: int):
        if idx < 0 or idx >= len(self._presets) or self.source is None:
            return
        import time as _time
        _t_ap = _time.perf_counter()
        try:
            self._apply_preset_row_inner(idx)
        finally:
            _perf("preset_apply", (_time.perf_counter() - _t_ap) * 1000, name=self._presets[idx][0])

    def _apply_preset_row_inner(self, idx: int):
        self._push_undo()
        self.base_settings = dict(self._presets[idx][1])
        try:
            self._sync_sliders_from(self.base_settings)
        except Exception as exc:  # a panel that cannot load a value must never stop the preset from rendering
            print("preset panel sync failed:", repr(exc)[:200], flush=True)
        name = self._presets[idx][0]
        self._current_preset = name
        self._current_preset_idx = idx
        try:
            self._note_recent(idx)
        except Exception:
            pass
        self._push_history(ui_tr("hist_preset", self.lang).format(name), key="hist_preset", args=(name,))
        _msg = ui_tr("status_preset", self.lang).format(name)
        try:
            _notes = lrrender.unapplied_profile_notes(self.base_settings)
        except Exception:
            _notes = []
        if _notes:
            # a profile the preset asked for was not applied: say it out loud
            _msg = _msg + "  -  " + _notes[0]
            print("preset %s: %s" % (name, _notes[0]), flush=True)
        self.statusBar().showMessage(_msg)

        self._render_interactive()

    def _import_preset(self):
        if self.source is None:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, ui_tr("dlg_import", self.lang), "",
                                                "Presets (*.xmp *.lrtemplate *.zip)")
        if not paths:
            return
        self._import_preset_paths(paths)

    BULK_THUMB_LIMIT = 40   # thumbnails rendered up front; larger batches stay light
    import_finished = Signal(object)

    def _import_preset_paths(self, paths, background=True):
        """Import presets from files, folders and .zip packs. Runs on a worker
        thread with a progress dialog (background=True); bad files are listed by
        name, duplicates of anything already in the library are skipped."""
        if not hasattr(self, "_import_seen"):
            self._import_seen = set()
        if not background:
            self._finish_import(lrpreset.collect_presets(paths, seen=self._import_seen))
            return
        if getattr(self, "_import_worker", None) is not None and self._import_worker.isRunning():
            return
        dlg = QProgressDialog(ui_tr("import_progress", self.lang).format(0), ui_tr("btn_cancel", self.lang),
                              0, 0, self)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setWindowTitle(ui_tr("dlg_import", self.lang))
        w = _PresetImportWorker(paths, self._import_seen, None)  # no QObject parent: deleting the window must not destroy a running thread
        _LIVE_IMPORT_WORKERS.add(w)
        w.finished.connect(lambda w=w: _LIVE_IMPORT_WORKERS.discard(w))
        self.destroyed.connect(w.cancel)
        def _on_prog(n, label, dlg=dlg):
            try:
                dlg.setLabelText(ui_tr("import_progress", self.lang).format(n))
            except RuntimeError:   # dialog already deleted with the window
                pass
        def _on_done(res, dlg=dlg):
            try:
                dlg.close()
            except RuntimeError:
                pass
            self._finish_import(res)
        w.progress.connect(_on_prog)
        dlg.canceled.connect(w.cancel)
        w.done.connect(_on_done)
        self._import_worker, self._import_dialog = w, dlg
        dlg.show()
        w.start()

    def _stop_import_worker(self):
        """Cancel and join the import thread so it is never destroyed while running."""
        w = getattr(self, "_import_worker", None)
        if w is not None:
            try:
                w.done.disconnect()
            except (TypeError, RuntimeError):
                pass
            w.cancel()
            w.wait()
            self._import_worker = None
        d = getattr(self, "_import_dialog", None)
        if d is not None:
            d.close()

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_shadow_thumbs_done", True):
            from PySide6.QtCore import QTimer as _QTs
            _QTs.singleShot(300, self._shadow_fill_thumbs)

    def closeEvent(self, event):
        self._stop_import_worker()
        try:
            self._flush_autosave()
        except Exception:
            pass
        super().closeEvent(event)

    def _finish_import(self, res):
        self._import_worker = None
        if not res.items:
            self._last_import_failures = list(res.failures)
            if res.cancelled and not res.failures:
                self.statusBar().showMessage(ui_tr("import_cancelled", self.lang))
            elif res.duplicates and not res.failures and not res.cancelled:
                self.statusBar().showMessage(ui_tr("status_imported_many", self.lang).format(0, 0, res.duplicates))
            else:
                detail = res.failures[0][1] if res.failures else "no .xmp / .lrtemplate found"
                if res.cancelled:
                    detail = ui_tr("import_cancelled", self.lang)
                box = QMessageBox(QMessageBox.Warning, ui_tr("dlg_import_failed", self.lang),
                                  ui_tr("dlg_import_body", self.lang).format(detail), QMessageBox.Ok, self)
                if res.failures:
                    box.setDetailedText("\n".join("%s  -  %s" % (n, why) for n, why in res.failures))
                box.setWindowModality(Qt.WindowModal)
                box.open()
                self._import_report_box = box
            self.import_finished.emit(res)
            return
        if getattr(self, "_lib_view", None) is not None:
            self.library_combo.setCurrentIndex(0)   # imported presets are listed in the default view
        if not getattr(self, "_imported_header_done", False):
            self._add_header("Imported")
            self._imported_header_done = True
        for k, (name, settings, _fmt) in enumerate(res.items):
            self._presets.append((name, settings))
            item = self._add_preset_item(len(self._presets) - 1)
            if self._thumb_base is not None and settings and k < self.BULK_THUMB_LIMIT:
                thumb = lrrender.render(self._thumb_base, settings)
                item.setIcon(QIcon(to_qpixmap(_letterbox(thumb, PRESET_THUMB_W, PRESET_THUMB_H))))
        if len(res.items) == 1 and not res.failures and not res.duplicates:
            name, settings, _f = res.items[0]
            self.statusBar().showMessage(ui_tr("status_imported", self.lang).format(name, len(settings)))
        elif res.cancelled:
            self.statusBar().showMessage(ui_tr("import_cancelled_kept", self.lang).format(
                len(res.items), len(res.failures), res.duplicates))
        else:
            self.statusBar().showMessage(ui_tr("status_imported_many", self.lang).format(
                len(res.items), len(res.failures), res.duplicates))
        # Some files imported: the status line already says how many failed or were skipped.
        # No warning box (it alarmed people for a few bad files); the names stay in _last_import_failures.
        self._last_import_failures = list(res.failures)
        self.import_finished.emit(res)

    # ---- image ---------------------------------------------------------
    @staticmethod
    def _load_image(path: str) -> Image.Image:
        """Open any supported photo: RAW formats decode through rawio (R246),
        everything else through PIL. Raises on failure; callers handle."""
        try:
            return formats.load_any(path)
        except ValueError as e:
            raise rawio.RawDecodeError(str(e)) from e

    def open_image(self, path: str):
        import time as _time
        _t_open = _time.perf_counter()
        try:
            self._open_image_inner(path)
        finally:
            _perf("open_image", (_time.perf_counter() - _t_open) * 1000, name=Path(path).name)

    def _open_image_inner(self, path: str):
        self._flush_autosave()   # write the previous photo's pending edits before the source changes
        try:
            _raw_img = self._load_image(path)
            try:
                from .. import lenscorr as _lc
                self._lens_auto_pending = _lc.auto_spec(_raw_img)
            except Exception:
                self._lens_auto_pending = None
            try:
                self.source, self._input_icc_info = exporter.normalize_input(_raw_img)
            except exporter.UnsupportedColorSpace as e:
                # a broken colour profile must not stop the photo opening: treat it as sRGB and say so
                from PIL import ImageOps
                self.source = ImageOps.exif_transpose(_raw_img).convert("RGB")
                self._input_icc_info = {"input_profile": None, "converted": False, "assumed_srgb": True}
                self.statusBar().showMessage(f"{Path(path).name}: colour profile unreadable, opened as sRGB")
        except (rawio.RawUnavailableError, rawio.RawDecodeError) as e:
            self.statusBar().showMessage(f"Cannot open {Path(path).name}: {e}")
            return
        self.source_path = path
        try:
            projects.add(path)
        except Exception:
            pass
        self.base_settings = {}
        self.local_gradients, self.local_brushes, self.local_spots = [], [], []
        self.shadow = {}; self._shadow_sync_ui()
        self._clone_source = None
        self._undo = []
        self.crop_settings = {}
        self.canvas.set_crop_mode(False)
        if hasattr(self, "crop_btn"):
            self.crop_btn.setChecked(False)
        self._undo.clear(); self.undo_btn.setEnabled(False)
        self._history.clear(); self._history_keys.clear(); self.history_list.clear()
        self._current_preset = None
        self._current_preset_idx = None   # r270: a new photo has no applied preset; the status button must not keep the previous photo's preset name
        if hasattr(self, "fav_btn"):
            self.fav_btn.setText("\u2606 " + ui_tr("fav_btn", self.lang)); self.fav_btn.setToolTip(ui_tr("fav_tip", self.lang))
        restored_status, restored_state = persist.probe(path)
        if restored_status == "absent":
            _m = projects.read_mirror(path)
            if _m is not None:
                restored_status, restored_state = "ok", _m
        if restored_status == "ok":
            n = persist.apply_state(self, restored_state)
            self.statusBar().showMessage(f"Restored {n} saved edit(s) from sidecar. Original untouched.")
        elif restored_status in ("corrupt", "newer"):
            # never auto-overwrite: edits stay unsaved until the user resolves the file
            self._mark_unsaved(f"existing sidecar is {restored_status}; edits will NOT auto-save over it")
            self._push_history(ui_tr("hist_import", self.lang), autosave=False, key="hist_import")
            self._sync_sliders_from({})
        else:
            self._push_history(ui_tr("hist_import", self.lang), autosave=False, key="hist_import")
            self._sync_sliders_from({})
        self._lens_auto = getattr(self, "_lens_auto_pending", None)
        self._lens_sync()
        if self._lens_auto and not self.base_settings.get("lens_on"):
            self.statusBar().showMessage(ui_tr("lens_found_status", self.lang).format(self._lens_auto["lens_key"].replace("|", " ")))
        self._preset_guard.open_photo()
        self.auto_apply_btn.setEnabled(False)
        self.auto_note.setText("Auto analyzes and proposes; nothing changes until you apply. Original stays untouched.")
        self.compare_btn.setEnabled(True)
        self.split_btn.setEnabled(True)
        self.crop_btn.setEnabled(True)
        self._develop_panel.setEnabled(True)
        if path not in self._photos:
            self._photos.append(path)
            self._add_photo_tiles(path)
        self._refresh_thumbnails()
        self._switch_module(1)
        self.statusBar().showMessage(f"{Path(path).name} - {self.source.width}x{self.source.height}")
        if self._unsaved_reason:
            # the unsaved warning outranks the filename line and must stay visible
            self._mark_unsaved(self._unsaved_reason)
        self._render()

    def _add_photo_tiles(self, path: str):
        thumb = formats.load_thumb(path)
        pm = to_qpixmap(_letterbox(thumb, 200, 134))
        _lab = library.label(path); _txt = Path(path).name + (("\n" + _lab) if _lab else "")
        it1 = QListWidgetItem(_txt)
        it1.setIcon(QIcon(pm))
        it1.setData(Qt.UserRole, path)
        self.library_grid.addItem(it1)
        it2 = QListWidgetItem(_txt)
        it2.setIcon(QIcon(pm))
        it2.setData(Qt.UserRole, path)
        self.filmstrip.addItem(it2)

    # ---- hot folder (tether-style) -----------------------------------------
    def _watch_pick(self):
        d = QFileDialog.getExistingDirectory(self, ui_tr("watch_pick", self.lang))
        if d:
            self.start_watch(d)

    def _watch_new_session(self):
        from PySide6.QtWidgets import QInputDialog
        root = QFileDialog.getExistingDirectory(self, ui_tr("watch_session_root", self.lang))
        if not root:
            return
        name, ok = QInputDialog.getText(self, ui_tr("watch_session", self.lang), ui_tr("watch_session_name", self.lang))
        if ok and name.strip():
            try:
                self.start_watch(hotfolder.create_session(root, name))
            except (ValueError, OSError) as e:
                self.statusBar().showMessage(f"Session not created: {e}")

    def start_watch(self, folder: str, include_existing=None):
        if include_existing is None:
            include_existing = self.watch_existing_chk.isChecked()
        try:
            self._hot = hotfolder.HotFolder(folder, include_existing=include_existing)
        except OSError as e:
            self.statusBar().showMessage(f"Cannot watch {folder}: {e}")
            return
        self._hot_new = 0
        self._hot_tries = {}
        self._hot_timer.start()
        self.watch_stop_btn.setEnabled(True)
        self._watch_refresh_label()

    def _watch_refresh_label(self):
        if getattr(self, "_hot", None) is None:
            self.watch_label.setText(ui_tr("watch_idle", self.lang))
        else:
            self.watch_label.setText(ui_tr("watch_active", self.lang).format(self._hot.folder, self._hot_new))

    def _watch_stop(self):
        self._hot_timer.stop()
        self._hot = None
        self.watch_stop_btn.setEnabled(False)
        self._watch_refresh_label()

    def _watch_remove_tiles(self, path):
        for lst in (self.library_grid, self.filmstrip):
            for r in range(lst.count() - 1, -1, -1):
                if lst.item(r).data(Qt.UserRole) == path:
                    lst.takeItem(r)
        if path in self._photos:
            self._photos.remove(path)

    def _is_editing(self) -> bool:
        return bool(self.source is not None and (self._undo or self.local_gradients or self.local_brushes or self.local_spots))

    def _watch_poll(self):
        if self._hot is None:
            return
        new = self._hot.poll()
        added = []
        for p in new:
            try:
                if p in self._photos:           # overwritten file: refresh its tiles (never reload the open photo)
                    self._watch_remove_tiles(p)
                self._add_photo_tiles(p)        # may raise: only then is the path recorded
                self._photos.append(p)
                added.append(p)
                self._hot_tries.pop(p, None)
            except Exception as e:              # half-written/corrupt: forget it so it is retried, give up after 5 tries
                n = self._hot_tries.get(p, 0) + 1
                self._hot_tries[p] = n
                if n >= 5:
                    self.statusBar().showMessage(ui_tr("watch_retry_giveup", self.lang).format(os.path.basename(p), e))
                else:
                    self._hot.forget(p)
                    self.statusBar().showMessage(f"Skipped {os.path.basename(p)} for now ({n}/5): {e}")
        if added:
            self._hot_new += len(added)
            self._watch_refresh_label()
            if self.watch_auto_chk.isChecked():
                if self._is_editing():
                    self.statusBar().showMessage(ui_tr("watch_not_opened", self.lang).format(os.path.basename(added[-1])))
                elif added[-1] != self.source_path:
                    self.open_image(added[-1])
        return added

    def _lib_fill_filter_combo(self):
        self.lib_filter_combo.blockSignals(True)
        cur = self.lib_filter_combo.currentData()
        self.lib_filter_combo.clear()
        for f in library.FILTERS:
            if f.startswith("r") and f[1:].isdigit():
                t = ui_tr("lib_filter_stars", getattr(self, "lang", "en")).format(f[1:])
            else:
                t = ui_tr("lib_filter_" + f, getattr(self, "lang", "en"))
            self.lib_filter_combo.addItem(t, f)
        i = self.lib_filter_combo.findData(cur) if cur else 0
        self.lib_filter_combo.setCurrentIndex(max(0, i))
        self.lib_filter_combo.blockSignals(False)

    def _open_cull(self):
        """Full-screen culling over the photos in the library (current filter respected); starts at the open photo."""
        from .cull_dialog import CullDialog
        paths = [self.library_grid.item(j).data(Qt.UserRole) for j in range(self.library_grid.count()) if not self.library_grid.item(j).isHidden()]
        if not paths:      # no library folder added: cull the photos open in the filmstrip
            paths = [self.filmstrip.item(j).data(Qt.UserRole) for j in range(self.filmstrip.count())]
            paths = [p for p in paths if p]
        if not paths:
            self.statusBar().showMessage(ui_tr("lib_none_selected", self.lang)); return
        start = paths.index(self.source_path) if self.source_path in paths else 0
        dlg = CullDialog(paths, self.lang, start, self); self.cull_dialog = dlg
        dlg.showMaximized()
        dlg.exec()
        self._lib_refresh_labels()

    def _best_of(self):
        """Best of bursts: group near-identical neighbours in the library (current filter respected) and suggest the best frame of each."""
        from .. import bestof, cull, formats
        from PIL import ImageOps
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        paths = [self.library_grid.item(j).data(Qt.UserRole) for j in range(self.library_grid.count()) if not self.library_grid.item(j).isHidden()]
        if not paths:
            paths = [p for p in (self.filmstrip.item(j).data(Qt.UserRole) for j in range(self.filmstrip.count())) if p]
        if len(paths) < 2:
            self.statusBar().showMessage(ui_tr("best_none", self.lang)); return
        def _load(p):
            im = ImageOps.exif_transpose(formats.load_any(p)).convert("RGB"); im.thumbnail((1000, 1000)); return im
        def _prog(i, n):
            self.statusBar().showMessage("%s %d/%d" % (ui_tr("best_title", self.lang), i, n)); QApplication.processEvents()
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            groups = bestof.group(paths, _load, lambda p, im: cull.sharpness(im), progress=_prog)
        finally:
            QApplication.restoreOverrideCursor()
        groups = [g for g in groups if len(g["paths"]) > 1]
        self._best_groups = groups
        if not groups:
            self.statusBar().showMessage(ui_tr("best_none", self.lang)); return
        dlg = QDialog(self); dlg.setWindowTitle(ui_tr("best_title", self.lang)); v = QVBoxLayout(dlg)
        head = QLabel(ui_tr("best_head", self.lang).format(len(groups), sum(len(g["paths"]) for g in groups))); v.addWidget(head)
        for g in groups[:60]:
            row = QHBoxLayout()
            try:
                pic = QLabel(); pic.setPixmap(to_qpixmap(_letterbox(_load(g["best"]), PRESET_THUMB_W, PRESET_THUMB_H))); row.addWidget(pic)
            except Exception:
                pass
            row.addWidget(QLabel("%s  (%d)" % (os.path.basename(g["best"]), len(g["paths"]))), 1); v.addLayout(row)
        self._best_btn_pick = QPushButton(ui_tr("best_pick", self.lang)); self._best_btn_pick.setObjectName("accent")
        self._best_btn_both = QPushButton(ui_tr("best_pick_rej", self.lang))
        self._best_btn_pick.clicked.connect(lambda _c=False, d=dlg: self._best_apply(False, d))
        self._best_btn_both.clicked.connect(lambda _c=False, d=dlg: self._best_apply(True, d))
        _b = QHBoxLayout(); _b.addWidget(self._best_btn_pick); _b.addWidget(self._best_btn_both); v.addLayout(_b)
        self._best_dlg = dlg; dlg.show()

    def _best_apply(self, reject_others, dlg):
        """Flag only: library Pick on each best frame (and Reject on the others when asked). Photos and edits are never touched."""
        best, rest = [], []
        for g in self._best_groups:
            best.append(g["best"]); rest += [p for p in g["paths"] if p != g["best"]]
        library.set_flags(best, "pick")
        if reject_others and rest:
            library.set_flags(rest, "reject")
        self._lib_refresh_labels()
        self.statusBar().showMessage("Best of bursts: %d pick(s)%s" % (len(best), (", %d reject(s)" % len(rest)) if reject_others else ""))
        try: dlg.close()
        except Exception: pass

    def _lib_target_paths(self):
        """Selected library tiles; if none, the open photo."""
        paths = [it.data(Qt.UserRole) for it in self.library_grid.selectedItems()]
        if not paths:
            paths = [it.data(Qt.UserRole) for it in self.filmstrip.selectedItems()]
        if not paths and self.source_path:
            paths = [self.source_path]
        return [p for p in paths if p]

    def _lib_refresh_labels(self):
        with library.snapshot():
          for lst in (self.library_grid, self.filmstrip):
            for j in range(lst.count()):
                it = lst.item(j); p = it.data(Qt.UserRole); lab = library.label(p)
                it.setText(Path(p).name + (("\n" + lab) if lab else ""))
        self._lib_apply_filter()

    def _lib_apply_filter(self, *_a):
        flt = self.lib_filter_combo.currentData() or "all"
        with library.snapshot():
          for lst in (self.library_grid, self.filmstrip):
            for j in range(lst.count()):
                it = lst.item(j); it.setHidden(not library.passes(it.data(Qt.UserRole), flt))

    def _lib_set_rating(self, n):
        paths = self._lib_target_paths()
        if not paths:
            self.statusBar().showMessage(ui_tr("lib_none_selected", self.lang)); return
        library.set_ratings(paths, int(n))
        self._lib_refresh_labels()
        self.statusBar().showMessage("%s: %s (%d)" % (ui_tr("lib_rate", self.lang), "\u2605" * int(n) if int(n) else "0", len(paths)))

    def _lib_set_flag(self, flag):
        paths = self._lib_target_paths()
        if not paths:
            self.statusBar().showMessage(ui_tr("lib_none_selected", self.lang)); return
        library.set_flags(paths, flag)
        self._lib_refresh_labels()
        self.statusBar().showMessage("%s: %s (%d)" % (ui_tr("lib_rate", self.lang), flag or "-", len(paths)))

    def _lib_paste_selected(self):
        """Apply the copied adjustments to every selected library photo. The open photo goes through the normal paste (undo + history);
        the others get their sidecar written without being opened. Each keeps its own crop and local edits."""
        if getattr(self, "_adj_clip", None) is None:
            self.statusBar().showMessage(ui_tr("lib_no_clip", self.lang)); return
        paths = [it.data(Qt.UserRole) for it in self.library_grid.selectedItems()]
        if not paths:
            self.statusBar().showMessage(ui_tr("lib_none_selected", self.lang)); return
        others = [p for p in paths if p != self.source_path]
        n_done = 0; n_skip = 0
        if self.source_path in paths:
            self._paste_adjustments(); n_done += 1
        r = library.paste_to(others, self._adj_clip, ui_tr("hist_paste_adj", self.lang))
        n_done += len(r["done"]); n_skip += len(r["skipped"])
        self.statusBar().showMessage(ui_tr("lib_pasted", self.lang).format(n_done, n_skip))
        return r

    def _library_open(self, item: QListWidgetItem):
        path = item.data(Qt.UserRole)
        if path and path != self.source_path:
            self.open_image(path)
        else:
            self._switch_module(1)

    def _filmstrip_open(self, item: QListWidgetItem):
        path = item.data(Qt.UserRole)
        if path and path != self.source_path:
            self.open_image(path)

    def _open_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, ui_tr("dlg_open", self.lang), "", formats.dialog_filter())
        if paths:
            self.open_paths(paths)

    def open_paths(self, paths):
        """Open files and/or folders (dialog, drag-drop, folder import): first photo opens, all get tiles."""
        files = formats.collect_photos(paths)
        if not files:
            self.statusBar().showMessage(ui_tr("no_photos", self.lang))
            return
        opened = 0
        have = {self.library_grid.item(j).data(Qt.UserRole) for j in range(self.library_grid.count())}
        for i, f in enumerate(files):
            try:
                if i == 0:
                    self.open_image(f)
                    if self.source_path == f:
                        opened += 1
                else:
                    if f not in have:
                        self._add_photo_tiles(f); have.add(f)
                    try:
                        projects.add(f, make_last=False)
                    except Exception:
                        pass
                    opened += 1
            except Exception:
                pass
            if i % 8 == 7:
                self.statusBar().showMessage(f"{i + 1} / {len(files)}")
                QApplication.processEvents()
        if len(files) > 1:
            self.statusBar().showMessage(f"{opened} / {len(files)} photos added")

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            e.acceptProposedAction()
            self.open_paths(paths)

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, ui_tr("dlg_folder", self.lang))
        if d:
            self.open_paths([d])

    def _show_formats(self):
        QMessageBox.information(self, ui_tr("formats_title", self.lang), formats.formats_text())

    def _make_shortcut(self):
        try:
            lnk = desktop.create_shortcut()
            self.statusBar().showMessage(ui_tr("shortcut_ok", self.lang) + " " + lnk)
        except Exception as e:
            self.statusBar().showMessage(ui_tr("shortcut_fail", self.lang) + " " + str(e)[:120])

    def _preview_source(self) -> Image.Image:
        """The downscaled proxy every preview render starts from; built once per opened photo, not per render."""
        return self._preview_source_full()

    def _preview_source_fast(self) -> Image.Image:
        img = self.source
        if True:
            f = getattr(self, "_fast_cache", None)
            if f is not None and f[0] is img:
                return f[1]
            base = self._preview_source_full()
            if max(base.size) > PREVIEW_FAST:
                r = PREVIEW_FAST / max(base.size)
                small = base.resize((max(1, int(base.width * r)), max(1, int(base.height * r))), Image.BILINEAR)
            else:
                small = base
            self._fast_cache = (img, small)
            return small

    def _preview_source_full(self) -> Image.Image:
        img = self.source
        c = getattr(self, "_proxy_cache", None)
        if c is not None and c[0] is img:
            return c[1]
        if max(img.size) > PREVIEW_MAX:
            r = PREVIEW_MAX / max(img.size)
            small = img.resize((int(img.width * r), int(img.height * r)), Image.BILINEAR)
        else:
            small = img
        self._proxy_cache = (img, small)
        return small

    def _render_soon(self):
        """Coalesce a burst of slider moves into one render of the latest value (stale renders are skipped)."""
        from PySide6.QtCore import QTimer
        t = getattr(self, "_render_timer", None)
        if t is None:
            t = self._render_timer = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._render)
        self._fast_preview = True
        t.start(0)
        self._arm_settle()

    def _arm_settle(self):
        """After the last interactive render, redraw once at full proxy size."""
        from PySide6.QtCore import QTimer
        t = getattr(self, "_settle_timer", None)
        if t is None:
            t = self._settle_timer = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._settle_render)
        t.start(260)

    def _settle_render(self):
        if getattr(self, "_fast_preview", False):
            self._fast_preview = False
            self._render()

    def _render_interactive(self):
        """Preset click: quick render at reduced size now, full proxy when idle."""
        self._fast_preview = True
        self._render()
        self._arm_settle()

    # ---- Shadows (r275) -----------------------------------------------------
    def _shadow_fill_thumbs(self):
        """Thumbnails for the shadow list, rendered once (deferred so opening the window stays fast)."""
        if getattr(self, "_shadow_thumbs_done", True):
            return
        self._shadow_thumbs_done = True
        from .. import shadows as _shd
        for i, sid in enumerate(self._shadow_ids):
            if sid:
                try:
                    self.shadow_list.item(i).setIcon(QIcon(to_qpixmap(_shd.thumbnail(sid))))
                except Exception:
                    pass

    def _shadow_state(self) -> dict:
        from .. import shadows as _shd
        return _shd.sanitize(getattr(self, "shadow", None))

    def _shadow_read_ui(self):
        sl = self.shadow_sliders
        row = self.shadow_list.currentRow()
        sid = self._shadow_ids[row] if 0 <= row < len(self._shadow_ids) else ""
        self.shadow = {"id": sid, "opacity": sl["opacity"].value() / 100.0, "scale": sl["scale"].value() / 100.0, "x": float(sl["x"].value()), "y": float(sl["y"].value())}

    def _shadow_slider_changed(self, _v=None):
        if getattr(self, "_shadow_syncing", False):
            return
        self._shadow_read_ui()
        if self.shadow.get("id") and self.source is not None:
            self._render_soon(); self._autosave_soon()

    def _shadow_list_changed(self, _row=None):
        if getattr(self, "_shadow_syncing", False):
            return
        self._shadow_read_ui()
        if self.source is not None:
            self._render_soon(); self._autosave_soon()
        self.statusBar().showMessage(("Shadow " + self.shadow["id"]) if self.shadow.get("id") else ui_tr("shadow_none", self.lang))

    def _shadow_sync_ui(self):
        """Widgets from self.shadow (after a sidecar load or a new photo)."""
        if not hasattr(self, "shadow_list"):
            return
        st = self._shadow_state(); self._shadow_syncing = True
        try:
            self.shadow = st
            self.shadow_list.setCurrentRow(self._shadow_ids.index(st["id"]) if st["id"] in self._shadow_ids else 0)
            sl = self.shadow_sliders
            sl["opacity"].setValue(int(round(st["opacity"] * 100))); sl["scale"].setValue(int(round(st["scale"] * 100)))
            sl["x"].setValue(int(round(st["x"]))); sl["y"].setValue(int(round(st["y"])))
        finally:
            self._shadow_syncing = False

    def _apply_shadow(self, img, state=None):
        from .. import shadows as _shd
        st = self._shadow_state() if state is None else state
        return _shd.apply(img, st) if (st or {}).get("id") else img

    @staticmethod
    def _apply_local_extras(img: Image.Image, brushes: list, spots: list) -> Image.Image:
        """Post-render local extras (brush strokes + spot removal), the same
        path for preview and export so exported pixels match the canvas."""
        if not brushes and not spots:
            return img
        import numpy as np
        arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
        for b in brushes:
            if b.get("masks"):      # r272 mask layer (maskops): same opacity / luma fields as brush layers
                _specs = list(b["masks"])
                if b.get("luma"):
                    _specs.append({"kind": "luminosity", "lo": float(b["luma"][0]), "hi": float(b["luma"][1]), "op": "intersect"})
                arr = maskops.apply_masked(arr, _specs, b["subset"], lrrender.apply_array_local, opacity=float(b.get("opacity", 1.0)))
                continue
            arr = localmask.apply_brush_correction(arr, b["strokes"], b["subset"],
                                                   lrrender.apply_array_local,
                                                   opacity=float(b.get("opacity", 1.0)),
                                                   luma=tuple(b["luma"]) if b.get("luma") else None)
        if spots:
            arr = spotheal.apply_spots(arr, spots)
        return Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8))

    def _render(self):
        if hasattr(self, "layers_list"):
            self._layers_sync()
        if self.source is None:
            return
        import time as _time
        _t0 = _time.perf_counter()
        orig = self._preview_source_fast() if getattr(self, "_fast_preview", False) else self._preview_source()
        settings = self.effective_settings()
        out = lrrender.render(orig, settings) if settings else orig
        if getattr(self, "local_brushes", None) or getattr(self, "local_spots", None):
            out = self._apply_local_extras(out, self._visible(self.local_brushes), self._visible(self.local_spots))
        out = self._apply_shadow(out)
        if hasattr(self, "mask_show_cb") and self.mask_show_cb.isChecked():
            out = self._mask_overlay(out)
        _shown = out
        if hasattr(self, "clip_cb") and self.clip_cb.isChecked():
            from .. import wbpick as _wbp
            import numpy as _np
            _arr, _bl, _cr = _wbp.clipping_overlay(_np.asarray(out.convert("RGB"), dtype=_np.float32) / 255.0)
            _shown = Image.fromarray((_arr * 255 + 0.5).astype(_np.uint8))
            self.statusBar().showMessage(ui_tr("view_clip_status", self.lang).format(_bl * 100, _cr * 100))
        self.canvas.set_images(orig, _shown)
        self.histogram.set_image(out)
        nav = out.copy(); nav.thumbnail((220, 104), Image.BILINEAR)  # fits navigator label (max 110px) without clipping
        self.navigator.setPixmap(to_qpixmap(nav))
        _perf("render", (_time.perf_counter() - _t0) * 1000, fast=bool(getattr(self, "_fast_preview", False)), w=orig.width, h=orig.height)
        if self.canvas.zoom100 and not getattr(self, "_fast_preview", False):
            from PySide6.QtCore import QTimer as _QT
            _QT.singleShot(250, self._zoom100_refresh)

    ZOOM100_MAX_PIXELS = 60_000_000

    def _zoom100_render(self):
        """Full-resolution render of the current edit (same settings, same extras as the preview), cached until something changes."""
        import json as _json
        settings = self.effective_settings()
        key = (id(self.source), _json.dumps(settings, sort_keys=True, default=str),
               len(self.local_brushes or []), len(self.local_spots or []), _json.dumps(self.crop_settings, sort_keys=True, default=str), _json.dumps(self._shadow_state(), sort_keys=True))
        c = getattr(self, "_zoom_cache", None)
        if c is not None and c[0] == key:
            return c[1]
        out = lrrender.render(self.source, settings) if settings else self.source
        if getattr(self, "local_brushes", None) or getattr(self, "local_spots", None):
            out = self._apply_local_extras(out, self._visible(self.local_brushes), self._visible(self.local_spots))
        out = self._apply_shadow(out)
        pm = to_qpixmap(out)
        pm.setDevicePixelRatio(self.canvas.devicePixelRatioF())     # one source pixel per physical screen pixel
        self._zoom_cache = (key, pm)
        return pm

    def _toggle_zoom100(self, force: bool | None = None):
        if self.source is None:
            return
        want = (not self.canvas.zoom100) if force is None else force
        if not want:
            self.canvas.set_zoom100(False)
            self.statusBar().showMessage(ui_tr("status_zoom_fit", self.lang))
            return
        if self.source.width * self.source.height > self.ZOOM100_MAX_PIXELS:
            self.statusBar().showMessage(ui_tr("status_zoom_toobig", self.lang).format(self.ZOOM100_MAX_PIXELS // 1_000_000))
            return
        if self.crop_btn.isChecked():
            self.crop_btn.setChecked(False)
        self.statusBar().showMessage(ui_tr("status_zoom_rendering", self.lang))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            import time as _time
            _t = _time.perf_counter()
            pm = self._zoom100_render()
            _perf("zoom100_render", (_time.perf_counter() - _t) * 1000, w=self.source.width, h=self.source.height)
        finally:
            QApplication.restoreOverrideCursor()
        self.canvas.set_zoom100(True, pm)
        self.statusBar().showMessage(ui_tr("status_zoom_on", self.lang))

    def _zoom100_refresh(self):
        """After an edit settles while at 100%: re-render the full-resolution view."""
        if self.canvas.zoom100 and self.source is not None:
            self._toggle_zoom100(True)

    def _toggle_split(self, on: bool):
        self.canvas.split_enabled = on
        self.canvas.update()

    def _before_on(self):
        if self.source is not None:
            self.canvas.set_images(self._preview_source(), self._preview_source())

    def _before_off(self):
        if self.source is not None:
            self._render()

    # ---- crop ----------------------------------------------------------
    def _crop_toggled(self, on: bool):
        if self.source is None:
            return
        if on and self.canvas.zoom100:
            self.canvas.set_zoom100(False)
        if on:
            self.crop_group.setChecked(True)
            from PySide6.QtCore import QTimer as _QT
            _QT.singleShot(0, lambda: self._right_scroll.ensureWidgetVisible(self.crop_cancel_btn))
            self._pre_crop = dict(self.crop_settings)
            rect = self._rect_from_settings() or (0.1, 0.1, 0.9, 0.9)
            self.canvas.on_crop_changed = self._crop_overlay_changed
            self.canvas.set_crop_mode(True, rect)
            self.angle_slider.blockSignals(True)
            self.angle_slider.setValue(int(round(float(self.crop_settings.get("CropAngle", 0)) * 10)))
            self.angle_slider.blockSignals(False)
            self.angle_value.setText(f"{float(self.crop_settings.get('CropAngle', 0)):.1f}")
        else:
            self.canvas.set_crop_mode(False)
        self._render()

    def _rect_from_settings(self):
        cs = self.crop_settings
        if any(k in cs for k in ("CropTop", "CropBottom", "CropLeft", "CropRight")):
            return (float(cs.get("CropLeft", 0)), float(cs.get("CropTop", 0)),
                    float(cs.get("CropRight", 1)), float(cs.get("CropBottom", 1)))
        return None

    def _aspect_ratio(self):
        key = self.aspect_combo.currentData()
        if key == "free":
            return None
        if key == "original":
            return self.source.width / self.source.height if self.source else None
        a, b = self.aspect_combo.currentText().split(":")
        return float(a) / float(b)

    def _crop_overlay_changed(self, rect):
        ratio = self._aspect_ratio()
        l, t, r, b = rect
        if ratio:
            wdt, hgt = r - l, b - t
            # image aspect vs widget aspect: crop fractions are of image dims
            img_ar = self.source.width / self.source.height
            target_h = wdt * img_ar / ratio
            if target_h <= 1.0:
                cy = (t + b) / 2
                t = min(max(cy - target_h / 2, 0.0), 1.0 - target_h)
                b = t + target_h
            else:
                target_w = hgt * ratio / img_ar
                cx = (l + r) / 2
                l = min(max(cx - target_w / 2, 0.0), 1.0 - target_w)
                r = l + target_w
            self.canvas.crop_rect = [l, t, r, b]
            self.canvas.update()
        self._write_crop(l, t, r, b)

    def _write_crop(self, l, t, r, b):
        for k, v in (("CropLeft", l), ("CropTop", t), ("CropRight", r), ("CropBottom", b)):
            self.crop_settings[k] = round(v, 4)
        self._render()

    def _crop_live(self):
        angle = self.angle_slider.value() / 10.0
        if angle:
            self.crop_settings["CropAngle"] = angle
        else:
            self.crop_settings.pop("CropAngle", None)
        self._render()

    def _crop_apply(self):
        # undo must return to the state BEFORE the crop tool was opened,
        # not to the already-cropped live state
        self._undo.append((dict(self.base_settings), dict(self._pre_crop)))
        self.undo_btn.setEnabled(True)
        self._push_history(ui_tr("hist_crop", self.lang), key="hist_crop")
        self.crop_btn.setChecked(False)
        self.statusBar().showMessage(ui_tr("status_crop", self.lang))

    def _crop_cancel(self):
        self.crop_settings = dict(self._pre_crop)
        self.crop_btn.setChecked(False)
        self._render()

    # ---- auto ----------------------------------------------------------
    def _auto_suggest(self):
        if self.source is None:
            return
        stats = auto.analyze(self._preview_source())
        self._pending_auto = auto.suggest_base(stats)
        self.auto_note.setText(auto.summarize(self._pending_auto))
        self.auto_apply_btn.setEnabled(bool(self._pending_auto[0]))

    def _auto_apply(self):
        if self.source is None or not self._pending_auto:
            return
        settings, _reasons = self._pending_auto
        self._push_undo()
        merged = dict(self.base_settings)
        merged.update(settings)
        self.base_settings = merged
        self._sync_sliders_from(self.base_settings)
        self._push_history(ui_tr("hist_auto", self.lang), key="hist_auto")
        self.auto_note.setText(ui_tr("auto_applied", self.lang).format(auto.summarize(self._pending_auto)))
        self.auto_apply_btn.setEnabled(False)
        self._render()

    # ---- auto look (pick or invent for this photo) ----------------------
    def _auto_look(self, invent: bool):
        """Measures the open photo and ranks the current library view's presets on it
        (darkroom.lookpick), or invents new looks measured on it. Review first:
        nothing is applied until Apply is clicked in the result dialog."""
        if self.source is None or getattr(self, "_al_thread", None) is not None:
            return
        rows = []
        for r in range(self.preset_list.count()):
            idx = self.preset_list.item(r).data(Qt.UserRole)
            if idx is None or idx in getattr(self, "_library_rows", ()):
                continue
            rows.append(idx)
        capped = len(rows) > 300
        nrows = len(rows)
        if capped:
            rows = rows[:300]
        if not rows and not invent:
            self.statusBar().showMessage(ui_tr("autolook_none", self.lang)); return
        img = self._preview_source().copy()
        presets = [(self._presets[i][0], self._presets[i][1]) for i in rows]
        taken = {n for n, _st in self._presets}
        from PySide6.QtWidgets import QProgressDialog
        busy = QProgressDialog(ui_tr("autolook_invent_busy" if invent else "autolook_busy", self.lang), None, 0, 0, self)
        busy.setWindowTitle(ui_tr("autolook_title_invent" if invent else "autolook_title", self.lang))
        busy.setMinimumDuration(0); busy.setWindowModality(Qt.WindowModal)
        busy.show(); self._al_busy = busy

        class _T(QThread):
            done = Signal(object, str)
            def run(t):
                try:
                    from .. import lookpick, taste
                    out = lookpick.invent_for_photo(img, count=24, taken_names=taken, top=3) if invent else lookpick.pick_for_photo(img, presets, top=3, taste=taste.load())
                    t.done.emit(out, "")
                except Exception as e:
                    t.done.emit([], repr(e)[:200])
        th = _T(self); self._al_thread = th; self._al_rows = rows; self._al_capped = (capped, nrows)
        th.done.connect(lambda out, err, inv=invent: self._auto_look_done(out, err, inv)); th.start()

    def _auto_look_done(self, out, err, invent):
        try: self._al_busy.close()
        except Exception: pass
        self._al_thread = None
        if err or not out:
            self.statusBar().showMessage(("Auto look failed: " + err) if err else ui_tr("gen_none", self.lang)); return
        from PySide6.QtWidgets import QDialog
        dlg = QDialog(self); dlg.setWindowTitle(ui_tr("autolook_title_invent" if invent else "autolook_title", self.lang))
        v = QVBoxLayout(dlg)
        self._al_last = out; self._al_dlg = dlg; self._al_apply_btns = []
        capped, nrows = getattr(self, "_al_capped", (False, 0))
        if capped and not invent:
            cap = QLabel(ui_tr("autolook_capped", self.lang).format(300, nrows)); cap.setObjectName("hint"); v.addWidget(cap)
        base = getattr(self, "_thumb_base", None)
        for cand in out:
            row = QHBoxLayout()
            if base is not None:
                try:
                    th = lrrender.render(base, cand["settings"]) if cand["settings"] else base
                    pic = QLabel(); pic.setPixmap(to_qpixmap(_letterbox(th, PRESET_THUMB_W, PRESET_THUMB_H))); row.addWidget(pic)
                except Exception:
                    pass
            col = QVBoxLayout()
            col.addWidget(QLabel(cand["name"] + "  -  " + ui_tr("autolook_score", self.lang).format("%.2f" % cand["score"])))
            rs = QLabel("; ".join(cand["reasons"])); rs.setObjectName("hint"); rs.setWordWrap(True); col.addWidget(rs)
            btn = QPushButton(ui_tr("autolook_apply", self.lang)); btn.setObjectName("accent")
            btn.clicked.connect(lambda _c=False, c=cand, d=dlg, inv=invent: self._auto_look_apply(c, inv, d))
            self._al_apply_btns.append(btn); col.addWidget(btn)
            row.addLayout(col, 1); v.addLayout(row)
        dlg.setLayout(v); dlg.show()

    def _auto_look_apply(self, cand, invent, dlg):
        try: dlg.accept()
        except Exception: pass
        if not invent and cand.get("index", -1) >= 0:
            self._apply_preset_row(self._al_rows[cand["index"]])
            self._taste_accept(cand["settings"])
            return
        # invented look: save it as a preset in its own user library, then apply through the preset path (undoable, in History)
        import time as _time
        seed = int(_time.time()) % 1_000_000_000
        d = projects.store_dir() / "presets_user"; d.mkdir(parents=True, exist_ok=True)
        data = {"series": ui_tr("autolook_title_invent", self.lang), "library": "user-invented-%d" % seed,
                "sources": ["invented in the app, measured on the open photo (darkroom.lookpick)"],
                "presets": [{"name": cand["name"], "settings": cand["settings"]}]}
        (d / ("library-user-invented-%d.json" % seed)).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        lid = self._register_user_library(data, combo=False)
        self.library_combo.setCurrentIndex(self.library_combo.findData(lid))
        names = [p[0] for p in self._presets]
        if cand["name"] in names:
            self._apply_preset_row(names.index(cand["name"]))
            self._taste_accept(cand["settings"])

    # ---- match look from a reference photo (darkroom.matchlook) ---------------
    def _match_look(self):
        if self.source is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, ui_tr("match_pick", self.lang), str(Path(self.source_path).parent),
                                              "Photos (*.jpg *.jpeg *.png *.tif *.tiff *.webp *.dng *.cr2 *.cr3 *.nef *.arw *.raf *.orf *.rw2)")
        if path:
            self._match_look_from(path)

    def _match_look_from(self, ref_path):
        if self.source is None or getattr(self, "_al_thread", None) is not None:
            return
        img = self._preview_source().copy()
        from PySide6.QtWidgets import QProgressDialog
        busy = QProgressDialog(ui_tr("match_busy", self.lang), None, 0, 0, self)
        busy.setWindowTitle(ui_tr("match_btn", self.lang)); busy.setMinimumDuration(0)
        busy.setWindowModality(Qt.WindowModal); busy.show(); self._al_busy = busy

        class _T(QThread):
            done = Signal(object, str)
            def run(t):
                try:
                    from .. import matchlook, formats
                    ref = formats.load_any(ref_path).convert("RGB")
                    import time as _t
                    t.done.emit(matchlook.match_look(img, ref, Path(ref_path).stem[:20] + "-" + str(int(_t.time()) % 1000)), "")
                except Exception as e:
                    t.done.emit([], repr(e)[:200])
        th = _T(self); self._al_thread = th; self._al_capped = (False, 0)
        th.done.connect(lambda out, err: self._auto_look_done(out, err, True)); th.start()

    # ---- learned taste (local file, see darkroom.taste) --------------------
    def _taste_refresh(self):
        try:
            from .. import taste
            self.taste_note.setText(ui_tr("taste_line", self.lang).format(taste.describe(taste.load())))
        except Exception:
            pass

    def _taste_forget(self):
        from .. import taste
        taste.reset(); self._taste_refresh()
        self.statusBar().showMessage(ui_tr("taste_cleared", self.lang))

    def _taste_vec(self, settings):
        from .. import taste, lookpick, lrrender as _lr
        from ..auto_v2 import analyze
        probe = lookpick._probe(self._preview_source())
        before = analyze(probe)
        return before, taste.vec(before, analyze(_lr.render(probe, settings or {})))

    def _taste_accept(self, settings):
        """An accepted Auto look teaches the profile (weight 1); the later slider-nudged result teaches it again (weight 2)."""
        try:
            from .. import taste
            _b, v = self._taste_vec(settings)
            taste.save(taste.learn(taste.load(), v, 1.0))
            self._taste_track = {"path": self.source_path, "applied": dict(self.effective_settings())}
            self._taste_refresh()
        except Exception as e:
            print("taste accept failed:", repr(e)[:160], flush=True)

    def _taste_nudge_check(self):
        tr = getattr(self, "_taste_track", None)
        if not tr:
            return
        if tr["path"] != self.source_path:
            self._taste_track = None; return
        cur = dict(self.effective_settings())
        if cur == tr["applied"]:
            return
        try:
            from .. import taste
            _b, v = self._taste_vec(cur)
            taste.save(taste.learn(taste.load(), v, 2.0))
            self._taste_refresh()
        except Exception as e:
            print("taste nudge failed:", repr(e)[:160], flush=True)
        self._taste_track = None

    # ---- batch auto look (one coherent look for a set) -------------------
    def _auto_look_batch(self):
        """Ranks the current library view's presets on every selected filmstrip photo (all if none selected) and
        picks one coherent set look (darkroom.lookbatch). Review first; nothing is applied until Apply to all."""
        if getattr(self, "_ab_thread", None) is not None:
            return
        its = self.filmstrip.selectedItems()
        if len(its) < 2:      # one (or none) selected: the whole filmstrip is the set
            its = [self.filmstrip.item(j) for j in range(self.filmstrip.count())]
        paths = [it.data(Qt.UserRole) for it in its if it.data(Qt.UserRole)]
        if len(paths) < 2:
            self.statusBar().showMessage(ui_tr("abatch_few", self.lang)); return
        rows = []
        for r in range(self.preset_list.count()):
            idx = self.preset_list.item(r).data(Qt.UserRole)
            if idx is None or idx in getattr(self, "_library_rows", ()):
                continue
            rows.append(idx)
        rows = rows[:120]
        if not rows:
            self.statusBar().showMessage(ui_tr("autolook_none", self.lang)); return
        presets = [(self._presets[i][0], self._presets[i][1]) for i in rows]
        from PySide6.QtWidgets import QProgressDialog
        busy = QProgressDialog(ui_tr("abatch_busy", self.lang).format(len(paths)), None, 0, 0, self)
        busy.setWindowTitle(ui_tr("abatch_title", self.lang)); busy.setMinimumDuration(0)
        busy.setWindowModality(Qt.WindowModal); busy.show(); self._ab_busy = busy

        class _T(QThread):
            done = Signal(object, str)
            def run(t):
                try:
                    from .. import lookbatch, formats
                    photos = []
                    for pth in paths:
                        try:
                            im = formats.load_any(pth).convert("RGB"); im.thumbnail((512, 512)); photos.append((pth, im))
                        except Exception:
                            continue
                    t.done.emit(lookbatch.batch_pick(photos, presets), "")
                except Exception as e:
                    t.done.emit(None, repr(e)[:200])
        th = _T(self); self._ab_thread = th; self._ab_rows = rows; self._ab_total = len(paths)
        th.done.connect(self._auto_look_batch_done); th.start()

    def _auto_look_batch_done(self, res, err):
        try: self._ab_busy.close()
        except Exception: pass
        self._ab_thread = None
        if err or not res or not res.get("picks"):
            self.statusBar().showMessage(("Auto look failed: " + err) if err else ui_tr("gen_none", self.lang)); return
        from PySide6.QtWidgets import QDialog
        dlg = QDialog(self); dlg.setWindowTitle(ui_tr("abatch_title", self.lang)); v = QVBoxLayout(dlg)
        self._ab_last = res; self._ab_dlg = dlg
        kept = sum(1 for p in res["picks"] if p["kept_set_look"])
        head = QLabel(ui_tr("abatch_head", self.lang).format(res["set_look"], kept, len(res["picks"]), res["distinct_looks"]))
        v.addWidget(head)
        for p in res["picks"]:
            tag = "" if p["kept_set_look"] else "  (own pick)"
            v.addWidget(QLabel("%s  -  %s  %.2f%s" % (Path(p["key"]).name, p["name"], p["score"], tag)))
        btn = QPushButton(ui_tr("abatch_apply", self.lang)); btn.setObjectName("accent")
        btn.clicked.connect(lambda _c=False, r=res, d=dlg: self._auto_look_batch_apply(r, d))
        self._ab_apply_btn = btn; v.addWidget(btn)
        dlg.setLayout(v); dlg.show()

    def _auto_look_batch_apply(self, res, dlg):
        try: dlg.accept()
        except Exception: pass
        done = skipped = 0
        for p in res["picks"]:
            path = p["key"]
            if self.source_path and str(path) == str(self.source_path):
                self._apply_preset_row(self._ab_rows[p["index"]]); done += 1; continue
            if persist.load(path) is not None or persist.probe(path)[0] != "absent":
                skipped += 1; continue     # already edited (or unreadable sidecar): never overwritten
            try:
                from .. import formats
                im = formats.load_any(path)
                persist.save(path, dict(p["settings"]), None, [], p["name"], (im.width, im.height))
                done += 1
            except Exception:
                skipped += 1
        self.statusBar().showMessage(ui_tr("abatch_done", self.lang).format(done, skipped))

    # ---- export --------------------------------------------------------
    def _export(self):
        if self.source is None:
            return
        from .export_dialog import ExportDialog
        default_folder = str(Path(self.source_path).parent)
        dlg = ExportDialog(self, default_folder, self.source_path)
        if dlg.exec() != ExportDialog.Accepted:
            return
        plan = dlg.plan()
        receipts = self.export_with_plan(plan, batch=False)
        r = receipts[0]
        extra = f" (long edge {plan.resize_long_edge}px)" if r["resized"] else ""
        self.statusBar().showMessage(
            f"Exported {Path(r['path']).name} {r['size'][0]}x{r['size'][1]}{extra} q{r['quality'] or '-'}")

    def export_with_plan(self, plan, batch: bool = False) -> list[dict]:
        """Render + write per plan. batch=True exports every opened photo with
        ITS OWN saved edits (sidecar state; the currently open photo uses live
        state). Returns one receipt per photo. Raises nothing per-photo:
        failures land in the receipt as {'error': ...}."""
        receipts = []
        targets = self._photos if (batch and self._photos) else [self.source_path]
        seq = 1
        for path in targets:
            try:
                if path == self.source_path:
                    img, settings = self.source, self.effective_settings()
                    loc_brushes = self._visible(getattr(self, "local_brushes", []))
                    loc_spots = self._visible(getattr(self, "local_spots", []))
                    shadow_state = self._shadow_state()
                else:
                    raw = self._load_image(path)
                    img, icc_info = exporter.normalize_input(raw)
                    status, state = persist.probe(path)
                    if status in ("corrupt", "newer"):
                        receipts.append({"path": path, "error": f"sidecar {status}; not exported (never silently export plain over unreadable edits)"})
                        seq += 1
                        continue
                    settings = dict(state.get("base_settings") or {}) if state else {}
                    if state and state.get("crop_settings"):
                        settings.update(state["crop_settings"])
                    loc = (state or {}).get("local") or {}
                    loc_brushes = self._visible(loc.get("brushes") or [])
                    loc_spots = self._visible(loc.get("spots") or [])
                    from .. import shadows as _shd
                    shadow_state = _shd.sanitize(loc.get("shadow"))
                out = lrrender.render(img, settings) if settings else img
                out = self._apply_local_extras(out, loc_brushes, loc_spots)
                out = self._apply_shadow(out, shadow_state)
                receipts.append(exporter.export_one(out, plan, path, seq=seq,
                                                    source_path=path))
            except Exception as e:
                receipts.append({"path": path, "error": str(e)})
            seq += 1
        return receipts


def main(argv=None):
    import sys, time as _time
    _t_start = _time.perf_counter()
    app = QApplication(argv or sys.argv)
    app.setStyleSheet(QSS)
    desktop.set_app_id()
    _ico = PROJECT / "darkroom" / "assets" / "darkroom.ico"
    if _ico.is_file():
        app.setWindowIcon(QIcon(str(_ico)))
    w = MainWindow()
    # fit the work area: on a screen smaller than the 1500x950 design size the OS-clamped window overhangs the taskbar and right edge, so open maximized there
    _ag = app.primaryScreen().availableGeometry()
    if _ag.width() < 1500 or _ag.height() < 950: w.showMaximized()
    else: w.show()
    _perf("startup_to_shown", (_time.perf_counter() - _t_start) * 1000)
    _bulk = os.environ.get("DARKROOM_BULK_CSV"); _bimg = os.environ.get("DARKROOM_BULK_IMAGE")
    if _bulk and _bimg:        # QA only: headless apply-every-preset check, then exit
        import json as _json
        from . import bulkcheck
        _res = bulkcheck.run(w, _bimg, _bulk, float(os.environ.get("DARKROOM_BULK_BUDGET", "0") or 0))
        with open(_bulk + ".summary.json", "w") as _fh: _json.dump(_res, _fh)
        sys.stdout.flush()
        os._exit(0 if (_res["counts"]["FAIL"] == 0 and _res["counts"]["NOOP"] == 0 and _res["applied"] > 0) else 3)
    desktop.first_run_shortcut()
    if not os.environ.get("DARKROOM_NO_RESTORE"):
        w.restore_session()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

