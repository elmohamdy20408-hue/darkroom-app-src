"""contract_sync_test.py - the settings contract must not lie about the engine.

Two directions, both of which were broken before this test existed:
  1. Every field in CONTRACT must be a field the renderer honours. A field the
     contract advertises but the engine ignores is a promise it does not keep.
  2. Every field the renderer honours must pass validate_settings. It used to
     answer "unknown field" for Temperature, Tint, ColorGradeShadowHue and about
     190 others that change pixels.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from darkroom import contract, lrrender


class ContractSync(unittest.TestCase):
    def test_contract_fields_are_all_implemented(self):
        missing = sorted(contract.unknown_to_renderer())
        self.assertEqual(missing, [], f"contract advertises fields the renderer ignores: {missing}")

    def test_every_implemented_field_passes_validation(self):
        rejected = []
        for field in sorted(lrrender.IMPLEMENTED_FIELDS):
            if field in contract.POINT_FIELDS:
                sample = [[0, 0], [255, 255]]
            elif field in contract.ENUM_FIELDS:
                sample = contract.ENUM_FIELDS[field][1]
            elif field == "WhiteBalance":
                sample = "Custom"
            elif field in contract.CONTRACT and contract.CONTRACT[field][0] is bool:
                sample = False
            else:
                sample = 0
            err = contract.validate_settings({field: sample})
            if err:
                rejected.append((field, err["error"]["details"].get(field)))
        self.assertEqual(rejected, [], f"renderer fields the contract rejects: {rejected[:5]}")

    def test_a_field_nobody_implements_is_still_rejected(self):
        self.assertIsNotNone(contract.validate_settings({"SaturationAdjustmentCrimson": 5}))


if __name__ == "__main__":
    unittest.main()
