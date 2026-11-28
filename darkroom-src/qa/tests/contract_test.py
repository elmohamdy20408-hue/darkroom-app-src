"""Contract test: lrrender's implemented fields must match darkroom.contract."""
import unittest

from darkroom import contract, lrrender


class TestSettingsContract(unittest.TestCase):
    def test_every_contract_field_is_implemented(self):
        missing = [f for f in contract.CONTRACT if f not in lrrender.IMPLEMENTED_FIELDS]
        self.assertEqual(missing, [], f"contract fields not implemented: {missing}")

    def test_every_hsl_gray_field_is_in_contract(self):
        want = {f"{p}Adjustment{b}" for p in contract.BAND_FIELDS for b in contract.BANDS}
        want |= {f"GrayMixer{b}" for b in contract.BANDS} | {"ConvertToGrayscale"}
        missing = want - set(contract.CONTRACT)
        self.assertEqual(missing, set(), f"implemented HSL/Gray fields missing from contract: {missing}")

    def test_every_contract_entry_is_numeric(self):
        """CONTRACT is strictly numeric: every entry must survive a numeric
        consumer's iteration (lo <= neutral <= hi) without TypeError."""
        for name, entry in contract.CONTRACT.items():
            with self.subTest(field=name):
                self.assertEqual(len(entry), 5, name)
                typ, lo, hi, neutral, ver = entry
                self.assertIn(typ, (float, bool), name)
                self.assertTrue(ver, name)
                if typ is bool:
                    self.assertIn(neutral, (0, 1), name)
                    self.assertEqual((lo, hi), (0, 1), name)
                else:
                    self.assertIsInstance(lo, float)
                    self.assertIsInstance(hi, float)
                    self.assertIsInstance(neutral, float)
                    self.assertTrue(lo <= neutral <= hi, f"{name}: {lo} <= {neutral} <= {hi}")
                    self.assertLess(lo, hi, name)

    def test_point_fields_are_outside_contract(self):
        from darkroom import lrrender as _lr  # noqa: F401  (import purity parity)
        self.assertEqual(contract.CONTRACT.keys() & contract.POINT_FIELDS.keys(), set(),
                         "point-list fields must not sit in the numeric CONTRACT")
        self.assertEqual(set(contract.POINT_FIELDS),
                         {"ToneCurvePV2012", "ToneCurvePV2012Red",
                          "ToneCurvePV2012Green", "ToneCurvePV2012Blue"})
        for f in contract.POINT_FIELDS:
            self.assertIn(f, lrrender.IMPLEMENTED_FIELDS, f)

    def test_validate_accepts_good_point_lists(self):
        for f in contract.POINT_FIELDS:
            self.assertIsNone(contract.validate_settings(
                {f: [[0, 0], [128, 160], [255, 255]]}), f)
        self.assertIsNone(contract.validate_settings({}))  # point fields optional

    def test_validate_rejects_bad_point_lists(self):
        good = [[0, 0], [128, 160], [255, 255]]
        bad = {
            "not a list": "ToneCurvePV2012",
            "<2 points": [[0, 0]],
            "wrong shape": [[0, 0], [128], [255, 255]],
            "3-tuple point": [[0, 0], [128, 160, 5], [255, 255]],
            "out of range x": [[0, 0], [256, 160]],
            "out of range y": [[0, 0], [128, -1]],
            "non int": [[0, 0], [128.5, 160]],
            "bool coord": [[0, 0], [True, 160]],
            "unsorted x": [[128, 160], [0, 0], [255, 255]],
            "duplicate x": [[0, 0], [128, 160], [128, 200]],
        }
        for label, pts in bad.items():
            err = contract.validate_settings({"ToneCurvePV2012": pts})
            self.assertIsNotNone(err, label)
            self.assertIn("ToneCurvePV2012", err["error"]["details"], label)
        # bad lists in every channel, good lists elsewhere untouched
        for f in contract.POINT_FIELDS:
            err = contract.validate_settings({f: [[0, 0]]})
            self.assertIn(f, err["error"]["details"], f)
        self.assertIsNone(contract.validate_settings(
            {"ToneCurvePV2012": good, "ToneCurvePV2012Red": [[0, 0], [255, 255]]}))

    def test_validate_rejects_out_of_range(self):
        err = contract.validate_settings({"SaturationAdjustmentRed": 101})
        self.assertEqual(err["error"]["code"], "INVALID_SETTINGS")
        self.assertIn("SaturationAdjustmentRed", err["error"]["details"])
        self.assertIsNone(contract.validate_settings({"SaturationAdjustmentRed": 100.0, "Exposure2012": -300}))

    def test_validate_rejects_unknown_field(self):
        self.assertIsNotNone(contract.validate_settings({"SaturationAdjustmentCrimson": 5}))

    def test_neutral_settings_render_identity(self):
        import numpy as np
        from PIL import Image
        img = Image.fromarray((np.random.RandomState(3).rand(24, 24, 3) * 255).astype("uint8"))
        neutral = {k: n for k, (_t, _lo, _hi, n, _v) in contract.CONTRACT.items() if n}
        out = lrrender.render(img, neutral)
        self.assertEqual(int(np.abs(np.asarray(out, int) - np.asarray(img, int)).max()), 0)


if __name__ == "__main__":
    unittest.main()
