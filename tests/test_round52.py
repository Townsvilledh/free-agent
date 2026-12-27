"""1.0.78 tranche: media/voice retry+dedupe, scout
evidence staleness + video gap, red-team downloads-as-
users / stale-figure. Held-out phrasings."""
import pathlib
import unittest

from free_agent import media_send, redteam, scout, voice

ROOT = pathlib.Path(__file__).resolve().parent.parent


class MediaVoiceRetry(unittest.TestCase):
    def test_dedupe_keeps_once_and_names(self):
        kept, notes = media_send.dedupe_batch([
            {"name": "cat.jpg", "content_hash": "h1"},
            {"name": "cat-copy.jpg", "content_hash": "h1"},
            {"name": "dog.jpg", "content_hash": "h2"}],
            seen_hashes={"h2"})
        self.assertEqual([k["name"] for k in kept], ["cat.jpg"])
        self.assertEqual(len(notes), 2)

    def test_retry_bounded_and_item_kept(self):
        item = {"state": "failed", "retries": 0, "kind": "image"}
        ok, delay, _ = media_send.apply_retry(item)
        self.assertTrue(ok)
        self.assertEqual(item["state"], "queued")
        self.assertGreater(delay, 0)
        spent = {"state": "failed", "retries": 5, "kind": "image"}
        ok, _, label = media_send.retry_plan(spent)
        self.assertFalse(ok)
        self.assertIn("stays in the chat", label)
        ready = {"state": "ready", "retries": 0, "kind": "image"}
        self.assertFalse(media_send.retry_plan(ready)[0])

    def test_voice_retry_and_act_gate(self):
        ok, delay, label = voice.transcribe_retry_plan(
            {"state": "failed", "retries": 1, "seconds": 42})
        self.assertTrue(ok)
        self.assertEqual(delay, 20)
        self.assertIn("stays sent", label)
        self.assertFalse(voice.may_act_on(
            {"state": "failed", "transcript": "send it"}))
        self.assertFalse(voice.may_act_on(
            {"state": "transcribed", "transcript": "  "}))
        self.assertTrue(voice.may_act_on(
            {"state": "transcribed", "transcript": "send it"}))
        spent = voice.transcribe_retry_plan(
            {"state": "failed", "retries": 9, "seconds": 5})
        self.assertFalse(spent[0])


class ScoutStaleness(unittest.TestCase):
    def test_stale_demoted_fresh_kept(self):
        routes = scout.bundled_floor()["routes"]
        fresh, demoted = scout.demote_stale(routes, "2026-12-27")
        self.assertEqual(len(fresh), len(routes))
        fresh, demoted = scout.demote_stale(routes, "2027-02-01")
        self.assertEqual(fresh, [])
        self.assertIn("re-verify", demoted[0][1])

    def test_undated_and_future_demoted(self):
        base = dict(scout.bundled_floor()["routes"][0])
        undated = {**base, "evidence": {"terms_url": "https://x"}}
        future = {**base, "evidence": {
            "terms_url": "https://x",
            "last_verified_at": "2027-01-01"}}
        fresh, demoted = scout.demote_stale(
            [undated, future], "2026-12-27")
        self.assertEqual(fresh, [])
        self.assertEqual(len(demoted), 2)

    def test_video_gap_own_diffusion_only(self):
        self.assertIn("video", scout.CAPABILITIES)
        self.assertEqual(scout.ADAPTERS["video"], ())
        self.assertIn("own diffusion",
                      scout.bundled_floor()["gaps"]["video"])


class RedteamConflation(unittest.TestCase):
    def test_downloads_as_users_bounces(self):
        r = redteam.check("Great news: 62 users downloaded her.")
        shapes = [f["shape"] for f in r["findings"]]
        self.assertIn("downloads-as-users", shapes)
        self.assertEqual(r["verdict"], "bounce")

    def test_honest_counts_deliver(self):
        r = redteam.check(
            "62 downloads since 12 Dec including our own "
            "tests; unique installs still 0.")
        self.assertEqual(r["verdict"], "deliver")

    def test_stale_figure_labelled(self):
        r = redteam.check(
            "Currently the pot holds $5, as of 3 Dec.")
        shapes = [f["shape"] for f in r["findings"]]
        self.assertIn("stale-figure-as-current", shapes)


class MirrorsAndVersion(unittest.TestCase):
    def test_android_mirrors_present(self):
        kt = ROOT / "android/app/src/main/java/org/freeagent/app"
        self.assertIn("MAX_RETRIES",
                      (kt / "MediaSend.kt").read_text())
        self.assertIn("mayActOn",
                      (kt / "VoiceNotes.kt").read_text())
        self.assertIn("STALE_AFTER_DAYS",
                      (kt / "ScoutRegistry.kt").read_text())

    def test_version_pin(self):
        gradle = (ROOT / "android/app/build.gradle").read_text()
        self.assertIn('versionName "1.0.82"', gradle)
        self.assertIn("versionCode 105", gradle)


if __name__ == "__main__":
    unittest.main()
