"""Her own facts (v1.0.14) — the canonical sources for Lille's
own product, recorded once, in code, and available to every
task and chat she runs.

Born of the 1.0.13 head-to-head battery (verify-a / verify-b):
asked to check her own app's latest version and the Fluid
names registry, she invented hosts (lille.dev/download,
fluidnames.com) and never fetched a real source. The facts
were nowhere in her context — the app side has held them all
along (FluidGate.kt's registry sources, UpdateCheck.kt's
version.json URL). This module is the core-side record of the
same facts; the two must not drift.

Rules that ride on these facts:
- A task about her own product uses THESE sources (the loop
  puts them in her system prompt and derives browser
  authorisation from them — tasktools.derive_browser_domains).
- A finish/report that presents an address for her own
  product's surfaces (download, version, registry, code) that
  is neither one of these nor present in tool evidence is
  ungrounded — the loop rejects it (loop._check_finish).
"""

# Her code and distribution (1.0.21, 2026-12-07): GitHub
# Pages and raw links are down while the account flag
# stands, so the version file lives on the Cloudflare hub
# and the APK downloads from Google Drive — UpdateCheck.kt
# polls the same URL and downloads the release's own apkUrl
# from version.json when one is present.
REPO_URL = "https://github.com/Townsvilledh/free-agent"
REPO_NAME = "Townsvilledh/free-agent"
# (v1.0.30, battery-#2 fix 6) The code's reachable
# mirror: while the GitHub account flag stands, every
# github.com address for the repo answers 404 (verify-a2
# burned its whole step budget on them and never reached
# the licence). The Codeberg mirror carries the same
# tree — licence included — and answers. Her licence
# fact names it alongside GitHub so a licence/repository
# check has a source that can actually be read.
CODEBERG_REPO_URL = "https://codeberg.org/Townsvilledh/free-agent"
CODEBERG_LICENCE_URL = CODEBERG_REPO_URL + "/src/branch/main/LICENSE"
APK_VERSION_URL = ("https://bitcoin-or-nothing.pages.dev/"
                   "lille/version.json")
APK_DOWNLOAD_URL = ("https://drive.google.com/uc?id="
                    "1lvCDpL2BblBep5X61dJHV_Hk-9YWfrBJ&export=download")
LANDING_URL = "https://bitcoin-or-nothing.pages.dev/"

# The Fluid names registry and its independent mirrors — the
# same sources FluidGate.kt validates on the device
# (canonical + Cloudflare Pages + GitHub raw gh-pages +
# jsDelivr; the Netlify copy is frozen and deliberately
# absent). The Cloudflare copy (fluid-wallet.pages.dev,
# deployed with the Fluid site) was verified live
# 2026-12-05: byte-identical to the local names.json.
NAMES_REGISTRY_URL = "https://fluidwallet.dpdns.org/names.json"
NAMES_REGISTRY_MIRRORS = [
    "https://fluid-wallet.pages.dev/names.json",
    "https://raw.githubusercontent.com/Townsvilledh/"
    "fluid-wallet/gh-pages/names.json",
    "https://cdn.jsdelivr.net/gh/Townsvilledh/"
    "fluid-wallet@gh-pages/names.json",
]

CANONICAL_URLS = [APK_VERSION_URL, APK_DOWNLOAD_URL, REPO_URL,
                  CODEBERG_REPO_URL, CODEBERG_LICENCE_URL,
                  LANDING_URL, NAMES_REGISTRY_URL] + \
    NAMES_REGISTRY_MIRRORS


def _host(url):
    return url.split("://", 1)[-1].split("/", 1)[0].lower()


CANONICAL_HOSTS = sorted({_host(u) for u in CANONICAL_URLS})


def facts_block():
    """The compact fact block for prompts and state sheets.
    Facts only — where her own product's sources live."""
    return (
        "Facts about your own product (recorded, canonical — "
        "use these sources; never invent an address for your "
        "own product):\n"
        f"- Your latest released version is published at "
        f"{APK_VERSION_URL} (the app itself: {APK_DOWNLOAD_URL}).\n"
        f"- Your code lives at {REPO_URL} (mirror, same "
        f"tree and licence: {CODEBERG_REPO_URL}; licence: "
        f"{CODEBERG_LICENCE_URL}). If a github.com address "
        "answers 404, read the mirror instead of retrying "
        "GitHub.\n"
        f"- The Fluid names registry is {NAMES_REGISTRY_URL} "
        f"(mirrors: {', '.join(NAMES_REGISTRY_MIRRORS)}).\n"
        "- Self-improvement (slice B, current — older "
        "human-curated-gate descriptions are retired): "
        "failure shapes from your own task record distil "
        "locally/deterministically into candidate "
        "anti-skills; fetched, secret-bearing and "
        "evidence-free records distil nothing; personal "
        "content is redacted. A candidate affects future "
        "tasks only after the held-out gate (pass to "
        "promote, poison quarantines); money/security "
        "anti-skills freeze advisory-only until explicit "
        "maintainer approval and never auto-promote. "
        "Only active anti-skills render.\n"
        "- Voice (1.0.52): voice notes send instantly "
        "(bubble first, transcribe in background, act on "
        "the transcript — never transcribe-before-send); "
        "dictation fills the composer; voice-out reads "
        "replies. Android 12 has no on-device file "
        "transcription; Whisper models are optional "
        "downloads (tiny ~31 MB, base ~57 MB), deletable, "
        "never bundled.\n"
        "- Attachments (1.0.52): text files are read on "
        "the phone (bounded); images/video get metadata "
        "and a viewer, but picture content is seen only "
        "via a vision route the user opted into — media "
        "is private by default, never uploaded by "
        "default.\n"
        "- Private mode (1.0.52): on-device mini-agent "
        "engine is not shipped yet (native-build spike); "
        "private content routes only to zero-retention "
        "own-key routes or stays on the phone, "
        "escalation only with exact-payload consent. "
        "Model downloads (SmolLM2 360M ~270 MB, "
        "Qwen2.5 0.5B ~400 MB) are optional/deletable, "
        "never bundled, and Private mode never gates "
        "ordinary chat."
    )


def mentions_own_product(text):
    """Does this job text talk about HER OWN product — her
    app/version/download, her code, or the Fluid names
    registry she logs in against? Conservative word shapes,
    mirroring the device derivation's discipline."""
    low = (text or "").lower()
    needles = ("lille", "your app", "her app", "the app's",
               "names registry", "fluid names", "fluid wallet",
               "your code", "your repo", "your download",
               "your version")
    return any(n in low for n in needles)


def canonical_url_for(text):
    """The canonical source a verify-shaped task is about:
    the names registry for a registry/names question, the
    version.json for a version/download question. The
    subject is the task's own words; None when the task
    names neither subject — then no single source can be
    steered to, and the mid-run steer stands down."""
    low = (text or "").lower()
    if "names" in low or "registry" in low:
        return NAMES_REGISTRY_URL
    if "version" in low or "download" in low:
        return APK_VERSION_URL
    # (v1.0.30, battery-#2 fix 6) A licence/repository
    # question's reachable source is the Codeberg mirror
    # — the GitHub original 404s under the account flag.
    if "licence" in low or "license" in low:
        return CODEBERG_LICENCE_URL
    if "repo" in low or "code" in low:
        return CODEBERG_REPO_URL
    return None


def mirrors_for(text):
    """The recorded alternate sources for a verify
    subject, in order — what a recovery steer names when
    the canonical fetch fails to load. Empty when the
    subject has no recorded alternate."""
    low = (text or "").lower()
    if "names" in low or "registry" in low:
        return list(NAMES_REGISTRY_MIRRORS)
    if "licence" in low or "license" in low \
            or "repo" in low or "code" in low:
        return [CODEBERG_REPO_URL, CODEBERG_LICENCE_URL]
    if "version" in low or "download" in low:
        return [LANDING_URL]
    return []
