import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from cryptography import x509
from langcodes import Language

from ocppuzz.exceptions.uncreatable_value_exception import UncreatableValueException
from ocppuzz.generation.formats.html import HTML
from ocppuzz.generation.formats.rfc_2986 import RFC2986
from ocppuzz.generation.formats.rfc_3339 import RFC3339
from ocppuzz.generation.formats.rfc_5646 import RFC5646


class FormatTests(unittest.TestCase):
    def test_html_never_splits_tags_or_entities(self):
        for token in ("tag", "entity"):
            with self.subTest(token=token), patch("random.choice", side_effect=[token, "b" if token == "tag" else "&gt;"]):
                html = HTML.generate_fixed_length_html(HTML.MIN_LENGTH_LIMIT)
                self.assertEqual(len(html), HTML.MIN_LENGTH_LIMIT)
                self.assertRegex(html, r"<body>[a-zA-Z]</body>")

    def test_language_tag_bounds_are_inclusive(self):
        for length in (2, 3, 5, 6, 7, 8):
            with self.subTest(length=length):
                tag = RFC5646.generate_random_language_tag_value(length, length)
                self.assertEqual(len(tag), length)
                self.assertTrue(Language.get(tag).is_valid())
        with self.assertRaises(UncreatableValueException):
            RFC5646.generate_random_language_tag_value(0, 1)

    def test_timestamp_offset_preserves_the_instant(self):
        now = datetime(2025, 3, 1, 1, 2, 3, 456000, tzinfo=timezone.utc)
        with patch("ocppuzz.generation.formats.rfc_3339.datetime") as clock, \
                patch("random.choice", return_value=False), patch("random.randrange", return_value=0), \
                patch("random.randint", side_effect=[0, -15]):
            clock.now.return_value = now
            timestamp = RFC3339.random_generate(3)
        self.assertTrue(timestamp.endswith(".456-03:45"))
        self.assertEqual(datetime.fromisoformat(timestamp), now)

    def test_csr_is_a_complete_signed_document(self):
        pem = RFC2986.generate_random_value(512)
        request = x509.load_pem_x509_csr(pem.encode("ascii"))
        self.assertTrue(request.is_signature_valid)
        self.assertLessEqual(len(pem), 5500)
