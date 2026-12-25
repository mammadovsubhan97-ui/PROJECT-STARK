import unittest

from bambu_tunnel import MAGIC_CTRL, MAGIC_LOGIN, frame_header, login_payload


class BambuTunnelTests(unittest.TestCase):
    def test_login_payload_is_sixteen_bytes(self):
        payload = login_payload("bblp", "12345678")
        self.assertEqual(len(payload), 16)
        self.assertTrue(payload.startswith(b"bblp"))

    def test_frame_header_is_little_endian(self):
        header = frame_header(16, MAGIC_LOGIN, 1)
        self.assertEqual(len(header), 16)
        self.assertEqual(header[4:8], MAGIC_LOGIN.to_bytes(4, "little"))
        self.assertEqual(MAGIC_CTRL, 0x0102013F)


if __name__ == "__main__":
    unittest.main()
