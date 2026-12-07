import unittest

from app.agents.analysis_schema import AnalysisValidationError, validate_analysis_payload

ALLOWED = frozenset({"a.md#abc#1", "a.md#abc#2"})
TEXT = "# Kurulum\n\nDevDesk 2.4.0 sürümünde `devdesk serve` komutunu kullanın.\n"


class ValidateAnalysisPayloadTests(unittest.TestCase):
    def payload(self, **overrides):
        data = {
            "doc_type": "kurulum",
            "headings": ["Kurulum"],
            "version": "2.4.0",
            "key_facts": [
                {
                    "fact": "Sunucu devdesk serve ile başlatılır.",
                    "chunk_ids": ["a.md#abc#1"],
                }
            ],
        }
        data.update(overrides)
        return data

    def test_valid_payload(self):
        result = validate_analysis_payload(self.payload(), ALLOWED, TEXT)
        self.assertEqual(result.doc_type, "kurulum")
        self.assertEqual(result.headings, ("Kurulum",))
        self.assertEqual(result.version, "2.4.0")
        self.assertEqual(result.key_facts[0].chunk_ids, ("a.md#abc#1",))

    def test_null_version_is_allowed(self):
        result = validate_analysis_payload(self.payload(version=None), ALLOWED, TEXT)
        self.assertIsNone(result.version)

    def test_empty_headings_and_facts_are_allowed(self):
        result = validate_analysis_payload(
            self.payload(headings=[], key_facts=[]), ALLOWED, TEXT
        )
        self.assertEqual(result.headings, ())
        self.assertEqual(result.key_facts, ())

    def test_required_fields(self):
        for field in ("doc_type", "headings", "version", "key_facts"):
            data = self.payload()
            data.pop(field)
            with self.assertRaises(AnalysisValidationError) as context:
                validate_analysis_payload(data, ALLOWED, TEXT)
            self.assertIn(field, str(context.exception))

    def test_invalid_doc_type(self):
        with self.assertRaises(AnalysisValidationError):
            validate_analysis_payload(self.payload(doc_type="bilinmeyen"), ALLOWED, TEXT)

    def test_wrong_types(self):
        cases = [
            self.payload(doc_type=5),
            self.payload(headings="Kurulum"),
            self.payload(headings=[""]),
            self.payload(version=2.4),
            self.payload(key_facts={}),
            self.payload(key_facts=[{"fact": "", "chunk_ids": ["a.md#abc#1"]}]),
            self.payload(key_facts=[{"fact": "x", "chunk_ids": "a.md#abc#1"}]),
            self.payload(key_facts=[{"fact": "x", "chunk_ids": []}]),
        ]
        for data in cases:
            with self.assertRaises(AnalysisValidationError):
                validate_analysis_payload(data, ALLOWED, TEXT)

    def test_unknown_chunk_id_is_rejected(self):
        with self.assertRaises(AnalysisValidationError) as context:
            validate_analysis_payload(
                self.payload(key_facts=[{"fact": "x", "chunk_ids": ["uydurma#1"]}]),
                ALLOWED,
                TEXT,
            )
        self.assertIn("uydurma#1", str(context.exception))

    def test_version_must_appear_in_document(self):
        with self.assertRaises(AnalysisValidationError):
            validate_analysis_payload(self.payload(version="9.9.9"), ALLOWED, TEXT)

    def test_multiple_problems_are_reported(self):
        with self.assertRaises(AnalysisValidationError) as context:
            validate_analysis_payload(
                self.payload(
                    doc_type="yok",
                    version="9.9.9",
                    key_facts=[{"fact": "x", "chunk_ids": ["yok"]}],
                ),
                ALLOWED,
                TEXT,
            )
        self.assertGreaterEqual(len(context.exception.problems), 3)

    def test_non_object_payload(self):
        with self.assertRaises(AnalysisValidationError):
            validate_analysis_payload([], ALLOWED, TEXT)


if __name__ == "__main__":
    unittest.main()
