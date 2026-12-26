import io, unittest, zipfile
from free_agent import filetype

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
ELF = b"\x7fELF\x02\x01\x01" + b"\x00" * 32
PE = b"MZ\x90\x00" + b"\x00" * 32

class FileTypeTest(unittest.TestCase):
    def test_png_verified(self):
        v = filetype.classify("photo.png", PNG)
        self.assertEqual(v["type"], "png"); self.assertFalse(v["quarantine"])
    def test_executable_disguised_as_image_quarantined(self):
        v = filetype.classify("holiday.jpg", ELF)
        self.assertTrue(v["quarantine"]); self.assertEqual(v["family"], "executable")
    def test_pe_disguised_as_pdf_quarantined(self):
        v = filetype.classify("invoice.pdf", PE)
        self.assertTrue(v["quarantine"])
    def test_zip_disguised_as_png_mismatch(self):
        v = filetype.classify("cat.png", b"PK\x03\x04" + b"\x00" * 20)
        self.assertTrue(v["mismatch"]); self.assertTrue(v["quarantine"])
    def test_apk_is_zip_family_ok(self):
        v = filetype.classify("app.apk", b"PK\x03\x04" + b"\x00" * 20)
        self.assertFalse(v["quarantine"])
    def test_text_and_binary(self):
        self.assertEqual(filetype.sniff("héllo\n".encode())[0], "text")
        self.assertEqual(filetype.sniff(b"\x00\x01\x02\xff")[0], "unknown")
        self.assertEqual(filetype.sniff(b"")[0], "empty")
    def test_mp4_ftyp_and_webp(self):
        self.assertEqual(filetype.sniff(b"\x00\x00\x00\x18ftypmp42")[0], "mp4-family")
        self.assertEqual(filetype.sniff(b"RIFF\x00\x00\x00\x00WEBP")[0], "webp")
        self.assertEqual(filetype.sniff(b"RIFF\x00\x00\x00\x00WAVE")[0], "wav")
    def test_archive_traversal_refused(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("ok.txt", "x"); z.writestr("../evil.sh", "x")
            z.writestr("/abs/path", "x")
        r = filetype.scan_archive(buf.getvalue())
        self.assertFalse(r["ok"])
        self.assertIn("../evil.sh", r["refused"]); self.assertIn("/abs/path", r["refused"])
    def test_archive_clean_ok(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("a/b.txt", "x")
        self.assertTrue(filetype.scan_archive(buf.getvalue())["ok"])
    def test_not_zip(self):
        self.assertFalse(filetype.scan_archive(b"nope")["ok"])

if __name__ == "__main__":
    unittest.main()
