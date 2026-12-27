"""Portable binary framing checks for the Gen-10 offline image driver."""
import hashlib
import json
import unittest

from emit_full_image import decode_image


class Transport(unittest.TestCase):
    def test_raw_and_json_match(self):
        payload = bytes(range(256)) + b"\r\n\x1a\0"
        image = b"MNCSVM01" + hashlib.sha256(payload).digest() + payload
        self.assertEqual(decode_image(image), image)
        self.assertEqual(decode_image(json.dumps(dict(status="ok", value=list(image))).encode()), image)

    def test_refuse_corruption_and_empty(self):
        for data in (b"", b"MNCSVM01", b"MNCSVM01" + bytes(44), b'{"status":"ok","value":[]}'):
            with self.assertRaises(ValueError):
                decode_image(data)

    def test_refuse_even_sealed_oversize(self):
        data = bytes(4097 - 40)
        with self.assertRaises(ValueError):
            decode_image(b"MNCSVM01" + hashlib.sha256(data).digest() + data)


if __name__ == "__main__":
    unittest.main()
