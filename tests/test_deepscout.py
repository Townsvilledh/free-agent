"""Deep scout (Horizon pattern) held-out tests.
Scenarios not used while writing the module: talking-
drum cueing for a dance scene, low-fire glaze chemistry
for a cover-art texture, a blog-only shallow scan, an
account-risking X route, campaign-link duplicates."""
import unittest

from free_agent import deepscout, skills


def drum_need():
    return {"craft": "music",
            "question": "how talking-drum pitch bends cue "
                        "dancers to change step",
            "feeds": "the market-scene groove"}


def drum_findings():
    sources = [
        {"tier": "primary", "dated": "2026-12-27",
         "title": "Live recording, drummer and dancers",
         "url": "https://archive.example.org/drum-live"},
        {"tier": "official", "dated": "2026-12-27",
         "title": "Museum catalogue entry on the drum",
         "url": "https://museum.example.org/catalogue/42"},
        {"tier": "secondhand", "dated": "2026-12-20",
         "title": "Ethnomusicology write-up",
         "url": "https://journal.example.org/cueing"},
    ]
    return {
        "sources": sources,
        "claims": [{"text": "a rising bend precedes the "
                            "step change by one beat",
                    "source_key": deepscout.dedupe_key(
                        sources[0])}],
        "mechanism": "tension on the cords raises pitch "
                     "while the stroke pattern thins, so "
                     "dancers hear a clear one-beat "
                     "warning before the new step lands",
        "application": "thin the groove and bend the "
                       "lead line up one beat before "
                       "each scene cut",
        "contradictions": [],
        "sense_work": "listened three times; bends at "
                      "0:41 and 1:17, tempo held near "
                      "112, step change one beat after "
                      "each bend",
    }


class NeedAndPlanTest(unittest.TestCase):
    def test_need_needs_work_attached(self):
        ok, reasons = deepscout.validate_need(
            {"craft": "art", "question": "glaze chemistry",
             "feeds": ""})
        self.assertFalse(ok)
        self.assertTrue(any("feeds" in r or "work" in r
                            for r in reasons))
        self.assertTrue(any("thin" in r for r in reasons))

    def test_plan_orders_authority_and_is_keyless(self):
        planned = deepscout.source_plan(drum_need())
        self.assertTrue(planned["ok"])
        tiers = [p["tier"] for p in planned["plan"]]
        self.assertEqual(tiers[0], "official")
        self.assertEqual(tiers[-1], "snippet")
        self.assertIn("primary", tiers)
        self.assertTrue(all(p["keyless"]
                            for p in planned["plan"]))
        self.assertEqual(planned["curriculum"],
                         "music-producer")
        x_routes = " ".join(p["route"]
                            for p in planned["plan"])
        self.assertIn("oEmbed", x_routes)

    def test_account_risking_routes_refused(self):
        for route in ("Apify actor with my login",
                      "logged-in scraping of the timeline",
                      "reuse the session cookie"):
            ok, reason = deepscout.route_allowed(route)
            self.assertFalse(ok, route)
            self.assertIn("refused", reason)
        ok, _ = deepscout.route_allowed(
            deepscout.X_SAFE_ROUTES[0])
        self.assertTrue(ok)


class DedupeAndWeightTest(unittest.TestCase):
    def test_campaign_links_are_one_source(self):
        a = {"url": "https://www.example.org/glaze"
                    "?utm_source=feed&id=7#top"}
        b = {"url": "http://example.org/glaze/?id=7"
                    "&fbclid=xyz"}
        self.assertEqual(deepscout.dedupe_key(a),
                         deepscout.dedupe_key(b))
        new, dupes = deepscout.dedupe([a, b])
        self.assertEqual((len(new), len(dupes)), (1, 1))

    def test_seen_memory_keys_dedupe(self):
        src = {"title": "Low-fire ash glaze notes"}
        key = deepscout.dedupe_key(src)
        new, dupes = deepscout.dedupe([src], seen_keys=[key])
        self.assertEqual((len(new), len(dupes)), (0, 1))

    def test_official_outranks_secondhand(self):
        ranked = deepscout.rank_sources([
            {"tier": "snippet"}, {"tier": "secondhand"},
            {"tier": "official"}, {"tier": "primary"}])
        self.assertEqual([s["tier"] for s in ranked],
                         ["official", "primary",
                          "secondhand", "snippet"])


class DepthGateTest(unittest.TestCase):
    def test_deep_music_scan_passes_and_queues(self):
        out = deepscout.intake(drum_need(), drum_findings())
        self.assertEqual(out["stage"], "study-queued")
        self.assertEqual(out["curriculum"], "music-producer")
        self.assertEqual(out["queue"][0]["tier"], "official")
        self.assertTrue(all(
            len(q["study"]) == 3 for q in out["queue"]))

    def test_blog_only_scan_is_shallow(self):
        findings = drum_findings()
        findings["sources"] = [
            {"tier": "secondhand", "dated": "2026-12-01",
             "url": f"https://blog{i}.example.org/post"}
            for i in range(4)]
        findings["claims"] = [{
            "text": "x",
            "source_key": deepscout.dedupe_key(
                findings["sources"][0])}]
        ok, reasons = deepscout.depth_gate(drum_need(),
                                           findings)
        self.assertFalse(ok)
        self.assertTrue(any("hearsay" in r for r in reasons))
        out = deepscout.study_queue(drum_need(), findings)
        self.assertEqual(out["queue"], [])

    def test_music_without_listening_is_shallow(self):
        findings = drum_findings()
        findings["sense_work"] = ""
        ok, reasons = deepscout.depth_gate(drum_need(),
                                           findings)
        self.assertFalse(ok)
        self.assertTrue(any("listening" in r
                            for r in reasons))

    def test_snippets_and_untraced_claims_rejected(self):
        findings = drum_findings()
        findings["sources"] = findings["sources"][:2] + [
            {"tier": "snippet", "dated": "2026-12-27",
             "url": "https://search.example.org/q"}]
        findings["claims"] = [{"text": "unsourced",
                               "source_key": "url:nope"}]
        ok, reasons = deepscout.depth_gate(drum_need(),
                                           findings)
        self.assertFalse(ok)
        self.assertTrue(any("evidence sources" in r
                            for r in reasons))
        self.assertTrue(any("no evidence source" in r
                            for r in reasons))

    def test_already_known_sources_not_requeued(self):
        findings = drum_findings()
        seen = [deepscout.dedupe_key(findings["sources"][1])]
        out = deepscout.study_queue(drum_need(), findings,
                                    seen_keys=seen)
        self.assertTrue(out["ok"])
        self.assertEqual(len(out["queue"]), 2)
        self.assertEqual(out["already_known"], seen)


class PackTest(unittest.TestCase):
    def test_pack_loads_and_selects(self):
        pack = skills.load_pack("skills/deep-scout")
        self.assertIsNotNone(pack)
        self.assertEqual(pack["name"], "deep-scout")
        chosen = skills.select_skills(
            "deep scout how glaze chemistry works so I "
            "can study this properly")
        self.assertIn("deep-scout",
                      [p["name"] for p in chosen])


if __name__ == "__main__":
    unittest.main()
