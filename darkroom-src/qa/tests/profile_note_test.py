"""profile_note_test.py - a profile the renderer cannot apply must be said out loud.

51 of the 300 presets in the imported packs ask for a camera profile: 30 say
"Embedded", 8 "Default Color", 7 "Adobe Standard", 5 a legacy "ACR 2.4-4.6" and
1 "Camera Standard v4". The engine has no camera-profile stage, so all of them
rendered as sRGB and nothing in the app said so. unapplied_profile_notes() is
the report; this test holds it to three promises:

  1. it names the exact value the preset asked for, for every name we cannot apply
  2. it stays quiet when the profile really is applied, or when there is none
  3. it changes no pixels - calling it is observation, not rendering
"""
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from darkroom import lrrender


UNAPPLIED = ["Embedded", "Default Color", "Adobe Standard", "ACR 2.4", "ACR 3.3",
             "ACR 4.4", "ACR 4.6", "Camera Standard v4"]


class ProfileNote(unittest.TestCase):
    def test_every_unappliable_name_is_reported_with_its_value(self):
        for name in UNAPPLIED:
            for settings in ({"CameraProfile": name},
                             {"CameraProfile": name, "ColorEngine": "v2"},
                             {"CameraProfile": name, "ColorEngine": "v1"}):
                notes = lrrender.unapplied_profile_notes(settings)
                self.assertEqual(len(notes), 1, f"{settings} gave {notes}")
                self.assertIn(name, notes[0])
                self.assertIn("sRGB", notes[0])

    def test_a_profile_we_do_apply_is_not_reported(self):
        for name in ("Standard", "Vivid", "Portrait", "Landscape", "Flat", "Neutral"):
            self.assertEqual(
                lrrender.unapplied_profile_notes({"CameraProfile": name, "ColorEngine": "v2"}), [],
                f"{name} is in colorlab.PROFILES and must not be reported")

    def test_v1_never_applies_a_profile_so_it_always_reports(self):
        # the v2 colour engine owns the profile stage; under v1 even a name we ship is dropped
        self.assertEqual(len(lrrender.unapplied_profile_notes(
            {"CameraProfile": "Standard", "ColorEngine": "v1"})), 1)

    def test_no_profile_no_note(self):
        for settings in ({}, None, {"CameraProfile": ""}, {"Temperature": 6500}):
            self.assertEqual(lrrender.unapplied_profile_notes(settings), [])

    def test_look_and_profile_name_are_reported_too(self):
        notes = lrrender.unapplied_profile_notes({"Look": "Kodak 2393", "ProfileName": "Adobe Standard"})
        self.assertEqual(len(notes), 2)
        self.assertIn("Kodak 2393", notes[0] + notes[1])
        self.assertIn("Adobe Standard", notes[0] + notes[1])

    def test_the_shipped_library_is_silent(self):
        # the Darkroom Originals ask for no camera profile; if one ever does, the
        # render has to say it cannot apply it
        import json
        lib = Path(__file__).resolve().parents[2] / "presets_lib"
        for path in sorted(lib.glob("*.json")):
            for preset in json.loads(path.read_text()).get("presets", []):
                notes = lrrender.unapplied_profile_notes(preset.get("settings") or {})
                self.assertEqual(notes, [], f"{path.name} / {preset.get('name')}: {notes}")

    def test_reporting_changes_no_pixels(self):
        y, x = np.mgrid[0:64, 0:96]
        arr = np.stack([(x / 95.0), (y / 63.0), ((x + y) % 32) / 31.0], axis=-1)
        img = Image.fromarray((arr * 255).round().astype(np.uint8), "RGB")
        settings = {"CameraProfile": "Embedded", "Temperature": 5200, "Tint": 12,
                    "Contrast2012": 15, "VignetteAmount": -20}
        before = lrrender.render(img, settings).tobytes()
        lrrender.unapplied_profile_notes(settings)
        after = lrrender.render(img, settings).tobytes()
        self.assertEqual(before, after, "asking for the note must not move a pixel")


if __name__ == "__main__":
    unittest.main()
