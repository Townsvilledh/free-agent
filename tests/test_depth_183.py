"""1.0.84: inventory R9/R10/R15 — curriculum map,
design-reference spec gate, Solana/auth/key-authority/
reference-index packs + machinery, magic-byte classifier
extension (wasm/dex/class/zstd/tar/avif/heic/polyglot).
Held-out phrasings: night-market stall, harbour clinic,
seed-vault program — none used while writing the module."""
import unittest

from free_agent import domainpacks, filetype, skills


class DomainPacksTest(unittest.TestCase):
    def test_curriculum_order_and_gate(self):
        m = domainpacks.curriculum()
        self.assertEqual(
            [s["source"] for s in m["stages"]],
            ["PortSwigger Academy",
             "OWASP Testing Guide / API Top 10",
             "Lakera Gandalf"])
        self.assertEqual(m["next"], "PortSwigger Academy")
        self.assertIn("never copy", m["rule"])
        m2 = domainpacks.curriculum(done_stages=[1, 2, 3])
        self.assertIsNone(m2["next"])

    def test_design_spec_licence_gate(self):
        spec = {f: "x" for f in
                domainpacks.DESIGN_SPEC_FIELDS}
        spec["licence"] = "own-work"
        v = domainpacks.design_spec_check(spec)
        self.assertTrue(v["ok"] and v["may_ship_assets"])
        spec["licence"] = "paid pro library"
        v = domainpacks.design_spec_check(spec)
        self.assertTrue(v["reference_only"])
        self.assertFalse(v["may_ship_assets"])
        del spec["licence"]
        v = domainpacks.design_spec_check(spec)
        self.assertFalse(v["ok"])
        self.assertIn("licence", v["missing"])

    def test_solana_and_auth_unchecked_never_pass(self):
        v = domainpacks.solana_audit(
            {"signer_verified": True,
             "owner_checked": False})
        self.assertFalse(v["ok"])
        self.assertEqual(v["failed"], ["owner_checked"])
        self.assertIn("pda_canonical", v["unchecked"])
        full = {c: True for c in domainpacks.AUTH_CHECKS}
        self.assertTrue(
            domainpacks.auth_checklist(full)["ok"])
        full["kid_opaque_lookup"] = False
        full["path_normalised_before_authz"] = False
        v = domainpacks.auth_checklist(full)
        self.assertEqual(
            set(v["critical"]),
            {"kid_opaque_lookup",
             "path_normalised_before_authz"})

    def test_key_authority_concentration(self):
        v = domainpacks.key_authority([
            {"power": "upgrade", "holder": "ops-key",
             "threshold": 1, "hot": True},
            {"power": "treasury", "holder": "ops-key",
             "threshold": 1, "hot": True}])
        self.assertFalse(v["ok"])
        self.assertIn("critical", v["findings"][0])
        v = domainpacks.key_authority([
            {"power": "upgrade", "holder": "council",
             "threshold": 3},
            {"power": "treasury", "holder": "vault",
             "threshold": 2}])
        self.assertTrue(v["ok"])
        self.assertFalse(domainpacks.key_authority([])["ok"])

    def test_reference_citation_gate(self):
        v = domainpacks.cite_reference(
            {"topic": "harbour clinic token format"})
        self.assertFalse(v["ok"])
        self.assertIn("publisher", v["missing"])
        v = domainpacks.cite_reference({
            "topic": "seed-vault program accounts",
            "source": "program documentation",
            "publisher": "protocol team",
            "version_or_date": "2026-12",
            "licence": "Apache-2.0",
            "settles": "account layout"})
        self.assertTrue(v["ok"])
        self.assertIn("protocol team", v["citation"])


class FileTypeExtensionTest(unittest.TestCase):
    def test_new_magic_types(self):
        cases = [
            ("stall.avif",
             b"\x00\x00\x00\x18ftypavif" + b"\x00" * 8,
             "avif", False),
            ("clinic.heic",
             b"\x00\x00\x00\x18ftypheic" + b"\x00" * 8,
             "heic", False),
            ("bundle.zst", b"\x28\xb5\x2f\xfd" + b"\x00" * 8,
             "zstd", False),
            ("ledger.tar",
             b"\x00" * 257 + b"ustar" + b"\x00" * 8,
             "tar", False),
            ("notes.txt", b"\x00asm\x01\x00\x00\x00",
             "wasm", True),
            ("photo.png", b"dex\n035\x00" + b"\x00" * 8,
             "dex", True),
            ("report.pdf",
             b"\xca\xfe\xba\xbe" + b"\x00" * 8,
             "java-class", True),
        ]
        for name, data, typ, quarantine in cases:
            v = filetype.classify(name, data)
            self.assertEqual(v["type"], typ, name)
            self.assertEqual(v["quarantine"], quarantine, name)

    def test_polyglot_quarantined(self):
        v = filetype.classify(
            "market.png",
            b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
            + b"PK\x03\x04" + b"\x00" * 8)
        self.assertTrue(v["polyglot"])
        self.assertTrue(v["quarantine"])
        clean = filetype.classify(
            "market.png",
            b"\x89PNG\r\n\x1a\n" + b"\x00" * 24)
        self.assertFalse(clean["quarantine"])


class PackSelectionTest(unittest.TestCase):
    def test_new_packs_selected_and_clean(self):
        packs, refused = skills.discover(
            skills.default_roots())
        self.assertEqual(len(packs), 46)
        self.assertEqual(refused, [])
        expect = {
            "build my security curriculum, owasp first":
                "security-curriculum",
            "write a design.md design spec for the stall":
                "design-reference",
            "solana audit: pda and signer check":
                "solana-audit-patterns",
            "jwt kid header and path encoding review":
                "auth-checklist",
            "key authority map for the upgrade authority":
                "key-authority-audit",
            "reference index of primary docs":
                "reference-index",
        }
        for query, name in expect.items():
            chosen = [p["name"] for p in
                      skills.select_skills(query)]
            self.assertIn(name, chosen, query)


if __name__ == "__main__":
    unittest.main()
