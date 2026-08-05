import copy
import json
import tempfile
import unittest
from pathlib import Path

from validate_outputs import validate_file


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "valid_output.json"


class ValidateOutputsTests(unittest.TestCase):
    def valid(self):
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    def check(self, data, name="EC_001.json"):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / name
            path.write_text(json.dumps(data), encoding="utf-8")
            return validate_file(path)

    def test_valid_json(self):
        self.assertEqual([], self.check(self.valid()))

    def test_missing_field(self):
        data = self.valid(); del data["financial_resolution"]["currency"]
        self.assertTrue(self.check(data))

    def test_extra_field(self):
        data = self.valid(); data["unexpected"] = True
        self.assertTrue(self.check(data))

    def test_wrong_type(self):
        data = self.valid(); data["case_assessment"]["confidence"] = "0.92"
        self.assertTrue(self.check(data))

    def test_invalid_enum(self):
        data = self.valid(); data["case_assessment"]["case_status"] = "pending"
        self.assertTrue(self.check(data))

    def test_array_limit(self):
        data = self.valid(); data["affected_entities"]["order_ids"] = [str(i) for i in range(6)]
        self.assertTrue(self.check(data))

    def test_invalid_evidence(self):
        data = self.valid(); data["evidence_ids"] = ["refund:made-up"]
        self.assertTrue(self.check(data))

    def test_nan(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "EC_001.json"
            path.write_text(FIXTURE.read_text(encoding="utf-8").replace("0.92", "NaN", 1), encoding="utf-8")
            self.assertTrue(validate_file(path))

    def test_wrong_filename(self):
        self.assertTrue(self.check(self.valid(), "wrong.json"))

    def test_secondary_order(self):
        data = self.valid(); data["case_assessment"]["secondary_issues"] = ["split_payment", "multi_item_order"]
        self.assertTrue(self.check(data))

    def test_action_order(self):
        data = self.valid(); data["resolution_actions"] = ["refund_freight", "verify_payment_allocation", "review_seller_handoff"]
        self.assertTrue(self.check(data))


if __name__ == "__main__":
    unittest.main()
