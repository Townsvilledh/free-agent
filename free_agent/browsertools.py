"""Browser tools (v0.8) — general interactive browser control for
Lille's loop, plus the X lane.

Design (DESIGN #2 — structural perception first):
- A persistent headless Chromium (tools/capture/browse.mjs, the
  v0.6 capture engine's CDP machinery) with a PERSISTENT profile
  dir: sessions survive between runs. The profile is host-only
  state (~/.freeagent/browser-profile, 0700, gitignored) — never
  committed, never exported, never read back into a prompt.
- Perception is the page's visible text + an element list with
  stable refs. No vision, no screenshots-as-input (screenshots are
  evidence for humans).
- Deterministic wrappers only: the model names a domain-allowlisted
  URL, an element ref, or visible text — never raw JS, never a
  shell. The eval RPC exists for THIS module's fixed X-lane
  expressions and is not a loop tool.
- Secrets: browser_type REFUSES password/secret fields (checked
  from the last read snapshot AND live in the driver).
  browser_type_secret types a value resolved from Lille's encrypted
  vault BY KEY NAME — the value crosses only the local driver pipe;
  it never enters model context, args summaries, traces or logs.
- Challenges: if a page presents a human-only wall (CAPTCHA/
  Arkose, an emailed code, a phone demand), the tool result is a
  CHALLENGE observation. Lille's rule (and the loop prompt's):
  STOP and report it. Nothing here solves or bypasses one.
- Human pacing: the driver pauses before clicks/typing; the X lane
  rate-limits posting. No mass actions.
"""
import contextlib, json, os, re, secrets, string, subprocess, threading, time
import urllib.parse

from . import sandbox
from .vault import Vault, VaultUnavailable

HERE = os.path.dirname(os.path.abspath(__file__))
BROWSE_JS = os.path.join(HERE, "tools", "capture", "browse.mjs")
ASSETS_DIR = os.path.join(HERE, "..", "assets")

MAX_TEXT_CHARS = 1400
_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")

# Runtime context, pushed in by tasktools from the Sentinel's spec
# context: {"browser_domains": [...], "x_post_mode": None|"own"|"user",
# "x_post_approved": bool}. The Sentinel gates calls; this module
# enforces the same rules again at execution time (defence in depth).
_CONTEXT = {"browser_domains": [], "x_post_mode": None,
            "x_post_approved": False,
            "browser_open_spent": 0.0}

# (v1.0.26, round-11 fix 2) PER-TASK BROWSER-OPEN WALL
# BUDGET: load patience per open (120s navigate x 3 paced
# attempts, 480s RPC) must not consume the task — round 11
# verify-a's single open ate the whole 600s wall and
# research-a died on two opens. Opens in one task share
# this cumulative budget; each RPC's timeout is capped by
# what remains, a timeout retry / https retry only runs
# while budget remains, and an exhausted budget fails
# fast with a pivot steer instead of hanging. The loop
# seeds and reads back browser_open_spent via the context
# (it rides the task checkpoint).
OPEN_WALL_BUDGET_SECONDS = 300.0
OPEN_MIN_REMAINING_SECONDS = 20.0
# (v1.0.35, round-20 fix 4) One dead address must not
# eat the whole budget: verify-b's first canonical open
# timed out across all 300s, so the recorded mirror
# could never even be attempted — every later open
# failed fast on the spent budget. A single open is
# capped at half the budget, reserving the rest for a
# different source (the mirror, the next listing).
OPEN_PER_OPEN_CAP_SECONDS = 150.0


def set_context(ctx):
    if isinstance(ctx, dict):
        for k in _CONTEXT:
            if k in ctx:
                _CONTEXT[k] = ctx[k]


def context():
    return dict(_CONTEXT)


def freeagent_home():
    return os.environ.get("FREEAGENT_HOME",
                          os.path.expanduser("~/.freeagent"))


def profile_dir():
    d = os.environ.get("LILLE_BROWSER_PROFILE",
                       os.path.join(freeagent_home(), "browser-profile"))
    os.makedirs(d, mode=0o700, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def _chrome_path():
    chrome = os.environ.get("LILLE_CHROME", "/opt/meta-chromium/chrome")
    if os.path.isfile(chrome):
        return chrome
    import shutil
    return (shutil.which("chromium") or shutil.which("chromium-browser")
            or shutil.which("google-chrome"))


# ---------- allowlist ----------

def effective_domains():
    doms = [str(d).lower().strip() for d in
            (_CONTEXT.get("browser_domains") or []) if str(d).strip()]
    env = os.environ.get("FREEAGENT_BROWSER_DOMAINS", "")
    doms += [d.lower().strip() for d in env.split(",") if d.strip()]
    return sorted(set(doms))


def domain_of(url):
    try:
        return (urllib.parse.urlparse(str(url)).hostname or "").lower()
    except ValueError:
        return ""


def domain_allowed(url, domains=None):
    host = domain_of(url)
    if not host:
        return False
    for d in (domains if domains is not None else effective_domains()):
        if host == d or host.endswith("." + d):
            return True
    return False


# ---------- challenge detection (mirror of browse.mjs, for tests
# and for classifying stored page text) ----------

_CHALLENGE_TEXT = [
    ("captcha", "verify you are human"),
    ("captcha", "are you a robot"),
    ("captcha", "confirm you’re human"),
    ("captcha", "confirm you're human"),
    ("code", "enter the code we sent"),
    ("code", "we sent a code"),
    ("code", "enter the verification code"),
    ("code", "check your email for a code"),
    ("code", "we emailed you a code"),
    ("phone", "confirm your phone number"),
    ("phone", "enter your phone number"),
    ("phone", "add a phone number"),
    ("login-challenge", "unusual login activity"),
    ("login-challenge", "help us keep your account secure"),
]


def detect_challenge_text(url, text, frames=()):
    u = (url or "").lower()
    if "arkose" in u or "funcaptcha" in u:
        return {"kind": "captcha", "detail": f"challenge in URL: {url}"}
    for fr in frames or ():
        src = fr.get("src", "") if isinstance(fr, dict) else (fr or "")
        s = (src or "").lower()
        if any(k in s for k in ("arkose", "funcaptcha", "hcaptcha",
                                "recaptcha")):
            # Presented challenges only (see browse.mjs): a
            # passive/hidden scoring iframe is not a wall.
            presented = not isinstance(fr, dict) \
                or fr.get("visible") is None \
                or (fr.get("visible") and (fr.get("w") or 0) >= 40
                    and (fr.get("h") or 0) >= 40)
            if presented:
                return {"kind": "captcha",
                        "detail": f"human-verification iframe: {src[:120]}"}
    t = (text or "").lower()
    for kind, needle in _CHALLENGE_TEXT:
        if needle in t:
            return {"kind": kind, "detail": f'page text: "{needle}"'}
    if "/account/access" in u:
        return {"kind": "login-challenge",
                "detail": f"account access wall: {url}"}
    return None


def challenge_observation(ch):
    return (f"CHALLENGE kind={ch.get('kind')} detail={ch.get('detail')} "
            "— STOP that route. This is a human-only wall: do NOT "
            "attempt to solve, bypass, or work around it, and do "
            "not retry the action. If the spec names another "
            "legitimate route (another provider, another entry "
            "point), take it now. Finish with a wall claim only "
            "when every route in the spec has been worked and "
            "walled — opening a homepage is not working a route.")


# ---------- the driver session (one per process) ----------

class BrowserError(RuntimeError):
    pass


class _Session:
    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.next_id = 0
        self.last_elements = {}   # ref -> element dict from last read
        self.current_url = ""
        # (v1.0.60, round-45 multitask) PER-TASK
        # ISOLATION: five parallel task processes share
        # one Chrome/profile/debug port, so each drove
        # the SAME page — reads returned other tasks'
        # pages and deterministic closes quoted them.
        # own_url is this process's page; fetched_url
        # marks a page held by direct fetch only (no
        # browser navigation yet). Reads revalidate
        # against own_url under the cross-process lock.
        self.own_url = ""
        self.fetched_url = ""

    def start(self):
        if self.proc and self.proc.poll() is None:
            return
        node = None
        import shutil
        node = shutil.which("node")
        if not node:
            raise BrowserError("node not found on this host "
                               "(browser engine needs node)")
        chrome = _chrome_path()
        if not chrome:
            raise BrowserError("no Chromium binary found for the browser")
        cmd = [node, BROWSE_JS, "--profile", profile_dir(),
               "--chrome", chrome]
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, bufsize=1)
        line = self.proc.stdout.readline()
        if not line or '"ready"' not in line:
            raise BrowserError("browser driver did not start")

    def rpc(self, action, timeout=120, **args):
        with self.lock:
            self.start()
            self.next_id += 1
            rid = self.next_id
            payload = {"id": rid, "action": action}
            payload.update(args)
            try:
                self.proc.stdin.write(json.dumps(payload) + "\n")
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError) as e:
                self.proc = None
                raise BrowserError(f"browser driver pipe broke: {e}")
            # Read until our response id arrives (the driver answers
            # strictly in order; the ready line was consumed at start).
            import select
            deadline = time.time() + timeout
            buf = ""
            while time.time() < deadline:
                r, _, _ = select.select([self.proc.stdout], [], [],
                                        max(0.1, deadline - time.time()))
                if not r:
                    break
                line = self.proc.stdout.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("id") != rid:
                    continue
                if msg.get("ok"):
                    result = msg.get("result") or {}
                    if isinstance(result, dict):
                        if result.get("elements") is not None:
                            self.last_elements = {
                                e["ref"]: e for e in result["elements"]}
                        if result.get("url"):
                            self.current_url = result["url"]
                    return result
                err = BrowserError(msg.get("error", "browser error"))
                err.code = msg.get("code")
                raise err
            self.proc = None
            raise BrowserError(f"browser driver timed out on {action}")


_SESSION = _Session()

# (v1.0.60) Cross-process browser lock: parallel task
# processes share one Chrome; a browser action (and
# the read-check-reopen sequence) is atomic across
# processes, while brain calls and direct fetches stay
# parallel. Reentrant per thread. Bounded wait: a
# stuck holder must not hang a task past its wall —
# after the cap the action errors honestly.
_LOCK_LOCAL = threading.local()
BROWSER_LOCK_WAIT_SECONDS = 240.0


@contextlib.contextmanager
def _browser_lock():
    depth = getattr(_LOCK_LOCAL, "depth", 0)
    if depth:
        _LOCK_LOCAL.depth = depth + 1
        try:
            yield
        finally:
            _LOCK_LOCAL.depth = depth
        return
    try:
        import fcntl
    except ImportError:
        yield
        return
    home = freeagent_home()
    os.makedirs(home, mode=0o700, exist_ok=True)
    fd = os.open(os.path.join(home, "browser-session.lock"),
                 os.O_CREAT | os.O_RDWR, 0o600)
    deadline = time.time() + BROWSER_LOCK_WAIT_SECONDS
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() >= deadline:
                    raise BrowserError(
                        "browser busy: another task holds "
                        "the shared browser past the lock "
                        "budget; retry the open/read")
                time.sleep(0.25)
        _LOCK_LOCAL.depth = 1
        try:
            yield
        finally:
            _LOCK_LOCAL.depth = 0
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


# (v1.0.60) Per-process fetched-page cache: a page
# read by direct fetch is held whole in THIS process;
# repeat opens/reads serve from it instantly (per-task
# budget: no re-open wall), and no other task's page
# can leak into it. Interactive actions materialise
# the page in the real browser first.
_FETCH_CACHE = {}
_READ_OCCURRENCES = {}
_SESSION_DOMAINS = ("x.com", "twitter.com")
_INTERACTIVE_PATH_RE = re.compile(
    r"/(login|log-in|signin|sign-in|signup|sign-up|"
    r"checkout|account|auth|oauth)(/|$|\?)", re.I)


def _rpc(action, **kw):
    with _browser_lock():
        return _rpc_locked(action, **kw)


def _rpc_locked(action, **kw):
    # (2026-12-09 browser-lane fix) An open on this host's
    # egress legitimately takes minutes now: the driver waits
    # out cold-connection loads and paced re-navigations
    # (browse.mjs LOAD_ATTEMPTS), so the Python side must not
    # kill it at the old 120s. Other actions keep 120s.
    timeout = kw.pop("_timeout", 480 if action == "open" else 120)
    return _SESSION.rpc(action, timeout=timeout, **kw)


def close_session():
    try:
        if _SESSION.proc and _SESSION.proc.poll() is None:
            _SESSION.rpc("close", timeout=10)
    except Exception:
        pass
    _SESSION.proc = None


# ---------- result formatting ----------

def _fmt_elements(elements, cap=120):
    lines = []
    for e in (elements or [])[:cap]:
        bits = [f"[{e['ref']}]", e.get("tag", "?")]
        if e.get("type"):
            bits.append(f"type={e['type']}")
        if e.get("testid"):
            bits.append(f"testid={e['testid']}")
        if e.get("secret"):
            bits.append("SECRET")
        label = e.get("text") or e.get("placeholder") or e.get("name") or ""
        if label:
            bits.append(repr(label[:70]))
        elif e.get("type") == "submit" or e.get("tag") == "button":
            # An unlabelled submit button is invisible as a
            # control to the model (v0.8 X proof: the signup's
            # submit is exactly this — the model clicked legal
            # links and repeated no-op clicks for want of this
            # one word). The type attribute is page truth.
            bits.append("(submit button)" if e.get("type") == "submit"
                        else "(button)")
        if e.get("href"):
            bits.append(f"href={e['href'][:70]}")
        lines.append(" ".join(bits))
    return "\n".join(lines)


def _json_structure_line(full):
    """A complete-structure line when the page text IS a
    JSON object/array: the driver holds the WHOLE text,
    so its top-level count is a complete count, not a
    count off the excerpt the model sees (round 11
    verify-b counted 3 names from a truncated read of a
    42-name registry). Keys ride along, capped."""
    text = (full or "").strip()
    if not text or text[0] not in "{[":
        return None
    try:
        obj = json.loads(text)
    except ValueError:
        return None
    if isinstance(obj, dict):
        keys = list(obj)
        shown = ", ".join(keys[:60])
        if len(keys) > 60:
            shown += f", … (+{len(keys) - 60} more)"
        return (f"JSON structure (fetch complete — counted "
                f"over the whole page text, not the excerpt): "
                f"object with {len(keys)} top-level keys: "
                f"{shown}")
    if isinstance(obj, list):
        return (f"JSON structure (fetch complete — counted "
                f"over the whole page text, not the excerpt): "
                f"array with {len(obj)} entries")
    return None


def _completeness_line(full):
    """Whether the excerpt below is the whole page text
    or a truncation of it — stated, so a count over the
    excerpt can never pass as a count over the source."""
    n = len(full or "")
    if n <= MAX_TEXT_CHARS:
        return f"TEXT (fetch complete: all {n} chars):"
    return (f"TEXT (fetch truncated: first {MAX_TEXT_CHARS} "
            f"of {n} chars — counting items in this excerpt "
            f"does not count the source; read a region with "
            f"browser_read text=..., or use the complete "
            f"structure line when one is shown):")


def _fmt_window(state, header, needle):
    """(v1.0.24, battery fix 7) The page's text around the
    first occurrence of `needle` — the region the read is
    for — instead of the page top. A re-read that always
    returns the first 1400 chars can never reach the
    answer region (round 9 browser-a read the Lagos page
    top six times, never the infobox). Without a needle,
    callers use _fmt_state's head + tail."""
    if state.get("challenge"):
        return challenge_observation(state["challenge"]) + \
            f"\n(page: {state.get('url', '')})"
    out = [header, f"URL: {state.get('url', '')}",
           f"Title: {state.get('title', '')}"]
    if state.get("heading"):
        out.append(f"HEADING: {state['heading']}")
    else:
        out.append("HEADING: none — this page shows no "
                   "main heading; the Title above is its "
                   "title, not a heading")
    full = state.get("text") or ""
    # (v1.0.61, round-46 browser-a/multitask-d) A
    # repeated read of the same needle ADVANCES to
    # the next occurrence instead of returning the
    # identical region forever (Lagos "Population"
    # read 4x, same wikitext-JSON junk, then pause);
    # regions dense with embedded wikitext JSON
    # ({"wt":...}) are skipped automatically — they
    # are page machinery, not the answer region.
    key = (state.get("url") or "", needle.lower())
    seen = _READ_OCCURRENCES.get(key, 0)
    _READ_OCCURRENCES[key] = seen + 1
    low_full = full.lower()
    low_needle = needle.lower()
    positions = []
    pos = low_full.find(low_needle)
    while pos >= 0 and len(positions) < 40:
        positions.append(pos)
        pos = low_full.find(low_needle, pos + 1)
    idx = -1
    if positions:
        order = positions[seen:] + positions[:seen] \
            if seen else positions
        for cand in order:
            region = full[max(0, cand - 500):
                          cand + len(needle) + 1500]
            if region.count('{"wt":') >= 3:
                continue
            idx = cand
            break
        if idx < 0:
            idx = positions[min(seen, len(positions) - 1)]
    if idx < 0:
        out.append(f"TEXT AROUND {needle!r}: not found on this "
                   "page — showing the page top instead.")
        text = full[:MAX_TEXT_CHARS]
        if text:
            out.append("TEXT:\n" + text)
    else:
        start = max(0, idx - 500)
        end = min(len(full), idx + len(needle) + 1500)
        occ = positions.index(idx) + 1 if positions else 1
        out.append(f"TEXT AROUND {needle!r} (occurrence "
                   f"{occ} of {len(positions)}, chars "
                   f"{start}–{end} of {len(full)}; read "
                   f"again with the same text for the "
                   f"next occurrence):")
        if start > 0:
            out.append("(earlier page text omitted)")
        out.append(full[start:end])
        if end < len(full):
            out.append("(later page text omitted — read again "
                       "with different text to see another region)")
    els = state.get("elements") or []
    if els:
        out.append(f"ELEMENTS ({len(els)}):\n" + _fmt_elements(els))
    if state.get("net_errors"):
        out.append("NET ERRORS (the page's recent failed "
                   "requests):\n" + "\n".join(
                       f"- {e}" for e in state["net_errors"]))
    return "\n".join(out)


def _fmt_state(state, header):
    if state.get("challenge"):
        return challenge_observation(state["challenge"]) + \
            f"\n(page: {state.get('url', '')})"
    out = [header, f"URL: {state.get('url', '')}",
           f"Title: {state.get('title', '')}"]
    if state.get("heading"):
        out.append(f"HEADING: {state['heading']}")
    else:
        out.append("HEADING: none — this page shows no "
                   "main heading; the Title above is its "
                   "title, not a heading")
    full = state.get("text") or ""
    struct = _json_structure_line(full)
    if struct:
        out.append(struct)
    text = full[:MAX_TEXT_CHARS]
    if text:
        out.append(_completeness_line(full) + "\n" + text)
    if len(full) > MAX_TEXT_CHARS + 400:
        # Form errors and footers live at the END of a page's
        # text; a head-only excerpt hid them in the v0.8 X proof
        # (attempt 11 stalled on a form it could not see).
        out.append("TEXT TAIL:\n" + full[-500:])
    els = state.get("elements") or []
    if els:
        out.append(f"ELEMENTS ({len(els)}):\n" + _fmt_elements(els))
    if state.get("net_errors"):
        # The page's own failed requests — an inert submit with
        # a 403/failed POST behind it is a network fact, not a
        # form problem (v0.8 X proof, attempts 18-19).
        out.append("NET ERRORS (the page's recent failed "
                   "requests):\n" + "\n".join(
                       f"- {e}" for e in state["net_errors"]))
    return "\n".join(out)


def _fmt_lite(state, header):
    if state.get("challenge"):
        return challenge_observation(state["challenge"]) + \
            f"\n(page: {state.get('url', '')})"
    excerpt = (state.get("text") or state.get("text_excerpt") or "")[:700]
    out = (f"{header}\nURL: {state.get('url', '')}\n"
           f"Title: {state.get('title', '')}\n{excerpt}")
    els = state.get("elements") or []
    if els:
        # Lite results follow clicks/types — acting blind on a
        # text excerpt alone stalled attempt 11. Compact element
        # refs ride along (labels cut harder than _fmt_state).
        lines = []
        for e in els[:28]:
            bits = [f"[{e['ref']}]", e.get("tag", "?")]
            if e.get("type"):
                bits.append(f"type={e['type']}")
            if e.get("secret"):
                bits.append("SECRET")
            label = e.get("text") or e.get("placeholder") \
                or e.get("name") or ""
            if label:
                bits.append(repr(label[:40]))
            elif e.get("type") == "submit":
                bits.append("(submit button)")
            if e.get("href"):
                # Anchors must show where they go in lite too:
                # attempt 12 clicked a 'Terms of Service' link
                # believing it was the flow's Continue control.
                bits.append(f"href={e['href'][:44]}")
            lines.append(" ".join(bits))
        out += f"\nELEMENTS ({len(els)}):\n" + "\n".join(lines)
    if state.get("net_errors"):
        out += "\nNET ERRORS: " + "; ".join(state["net_errors"])
    return out


def _is_chrome_error(url):
    """The browser's own error page: the load failed, the
    browser went nowhere. chrome-error://chromewebdata is
    not a site and not a navigation outside the allowlist
    — it is a page-load failure, and reporting it as an
    authorisation denial (the round-5 browser-b shape)
    sends the model to argue about the allowlist instead
    of retrying the load."""
    return (url or "").lower().startswith("chrome-error:")


def _chrome_error_text(url, allowed):
    return (f"error: the page failed to load — the browser "
            f"is now on {url}, a browser error page, not on "
            "the requested site. The domain was allowed "
            f"({', '.join(allowed) or 'none'}); the load "
            "itself failed. Retry the open (try https when "
            "http failed to load), or browser_open a "
            "different allowed URL.")


def _domain_guard(state):
    """After any action, if the browser has wandered outside the
    allowlist (a click can navigate), say so — further typing/clicks
    are refused by _pre_action until it returns."""
    url = state.get("url") or _SESSION.current_url
    if url and _is_chrome_error(url):
        return _chrome_error_text(url, effective_domains())
    if url and not domain_allowed(url):
        return (f"error: the browser is now on {url}, whose domain is "
                "NOT in this task's allowlist "
                f"({', '.join(effective_domains()) or 'none'}). "
                "browser_open an allowed URL to continue.")
    return None


def _pre_action():
    url = _SESSION.current_url
    if url and _is_chrome_error(url):
        return _chrome_error_text(url, effective_domains())
    if url and not domain_allowed(url):
        return (f"error: current page {url} is outside this task's "
                "domain allowlist; browser_open an allowed URL first.")
    return None


# ---------- vault ----------

def _vault():
    home = freeagent_home()
    os.makedirs(home, mode=0o700, exist_ok=True)
    return Vault(os.path.join(home, "vault.enc"))


def vault_gen_secret(key, length=24):
    """Generate a strong secret and store it in the vault under
    `key`. Returns ONLY metadata — the value is never returned,
    printed, or written anywhere else."""
    if not _KEY_RE.match(str(key or "")):
        return "error: vault key names must match [A-Za-z0-9_.-]{1,64}"
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_=+"
    value = "".join(secrets.choice(alphabet)
                    for _ in range(max(12, min(int(length or 24), 64))))
    try:
        _vault().set(str(key), value)
    except VaultUnavailable as e:
        return f"error: vault unavailable: {e}"
    return (f"VAULT_OK key={key} stored in Lille's encrypted vault "
            "(the value is never shown; type it with "
            "browser_type_secret using this key name)")


def vault_record_account(site, username, vault_key):
    """Record account METADATA (never a secret value) in
    <home>/accounts.json so Lille — and Ethuram — can see what
    accounts she holds and which vault key belongs to each."""
    if not _KEY_RE.match(str(vault_key or "")):
        return "error: vault_key must be a vault key name"
    home = freeagent_home()
    os.makedirs(home, mode=0o700, exist_ok=True)
    path = os.path.join(home, "accounts.json")
    data = {}
    if os.path.isfile(path):
        try:
            with open(path) as f:
                data = json.load(f)
        except Exception:
            data = {}
    data.setdefault("accounts", []).append({
        "site": str(site), "username": str(username),
        "vault_key": str(vault_key),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                    time.gmtime())})
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)
    return (f"ACCOUNT_RECORDED site={site} username={username} "
            f"vault_key={vault_key} (metadata only — no secret stored "
            "in this record)")


def _vault_value(key):
    try:
        return _vault().get(str(key))
    except VaultUnavailable:
        return None


# ---------- loop tool handlers ----------

def _canonical_fetch_url(url):
    """True when `url` is one of her recorded canonical
    addresses in machine-readable form (a .json source
    or the licence text) — the addresses a direct fetch
    can read whole (v1.0.39, battery-#2 fix 4)."""
    from . import selffacts
    if url not in selffacts.CANONICAL_URLS:
        return False
    path = urllib.parse.urlparse(url).path.lower()
    return path.endswith(".json") or path.endswith("/license")


def _direct_fetch(url, timeout=20, max_bytes=2_000_000):
    """(observation, None) when a direct HTTPS fetch of a
    canonical machine-readable address answers, else
    (None, reason). The reader path for canonical
    addresses: verify-b2's two canonical opens both
    driver-timed-out and ate the whole open wall budget
    (150s cap each), leaving only the honest wall close
    — while the addresses themselves are plain JSON a
    fetch reads in seconds. Fetch first, browser as
    fallback: the wall budget is spent only when the
    cheap path fails. Allowlist already checked by the
    caller; a redirect landing off the allowlist is
    refused, the body is size-capped, and the
    observation says plainly it was a fetch, not the
    browser."""
    import urllib.error
    import urllib.request
    # A truncated body is not a fetch: the egress path
    # can cut a response short (round 25 verify-b: a
    # 13k partial of a 15k registry read as FETCH_OK with
    # no structure line, so no count could ground).
    # Accept only a complete body — Content-Length
    # matched when the server states one — retrying a
    # short read; a body that never completes falls
    # through to the browser, never poses as fetched.
    raw = final = None
    last_err = "incomplete body"
    # Prefer requests/urllib3 when the host provides it:
    # round 25 proved the egress path truncates bare
    # urllib reads of this registry (6k-15k of 18,690
    # bytes, IncompleteRead) while urllib3 reads it
    # whole. urllib remains the fallback where requests
    # is absent, under the same completeness rules.
    try:
        import requests as _requests
    except Exception:
        _requests = None
    for _attempt in range(5):
        if _requests is not None:
            try:
                resp = _requests.get(
                    url, timeout=timeout,
                    headers={"User-Agent": "lille/1.0.39"})
            except Exception as e:
                last_err = f"{type(e).__name__}: {e}"[:160]
                continue
            final = resp.url
            if not domain_allowed(final):
                return None, "redirect left the allowlist"
            if resp.status_code != 200:
                return None, f"HTTP {resp.status_code}"
            body = resp.content or b""
            if not body:
                last_err = "empty body"
                continue
            declared = resp.headers.get("Content-Length")
            encoding = (resp.headers.get(
                "Content-Encoding") or "").lower()
            if declared is not None and encoding != "gzip":
                try:
                    want = int(declared)
                except ValueError:
                    want = None
                if want is not None and len(body) < want:
                    last_err = (f"incomplete body: "
                                f"{len(body)} of {want} bytes")
                    continue
            raw = body
            break
        req = urllib.request.Request(
            url, headers={"User-Agent": "lille/1.0.39",
                          "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(
                    req, timeout=timeout) as r:
                final = r.geturl()
                if not domain_allowed(final):
                    return None, "redirect left the allowlist"
                status = getattr(r, "status", 200) or 200
                if status != 200:
                    return None, f"HTTP {status}"
                declared = r.headers.get("Content-Length")
                encoding = (r.headers.get(
                    "Content-Encoding") or "").lower()
                body = r.read(max_bytes + 1)
                if encoding == "gzip":
                    # gzip's own CRC proves completeness;
                    # the compressed length is not the
                    # body's, so no Content-Length check.
                    import gzip as _gzip
                    body = _gzip.decompress(body)
                    declared = None
        except Exception as e:
            partial = getattr(e, "partial", None)
            if partial is None:
                # Transient cut (RemoteDisconnected and
                # kin): retry, never pose as an answer.
                last_err = f"{type(e).__name__}: {e}"[:160]
                continue
            body = partial
            declared = None
            last_err = f"{type(e).__name__}: {e}"[:160]
        if not body:
            last_err = "empty body"
            continue
        if declared is not None:
            try:
                want = int(declared)
            except ValueError:
                want = None
            if want is not None and len(body) < want:
                last_err = (f"incomplete body: "
                            f"{len(body)} of {want} bytes")
                continue
        raw = body
        break
    if raw is None:
        return None, last_err
    if len(raw) > max_bytes:
        return None, "body too large for a direct fetch"
    text = raw.decode("utf-8", "replace")
    # (v1.0.40, round-25 fix 5) A complete body is not
    # necessarily the canonical content: verify-a2's
    # licence fetch returned a bot-check interstitial
    # ("Cookie monster! ... automated check") whole,
    # and FETCH_OK posed it as licence evidence. A
    # machine-readable canonical address (.json /
    # LICENSE) answering HTML with challenge markers —
    # or HTML at all where JSON/licence text is owed —
    # is not the source: refuse it and fall through
    # to the browser/mirror path.
    low = text[:2000].lower()
    is_html = ("<!doctype html" in low or "<html" in low
               or "<meta" in low)
    challenge = any(m in low for m in (
        "automated check", "cookie monster",
        "just a moment", "checking your browser",
        "verify you are human", "captcha",
        "bot detection", "enable javascript"))
    path = urllib.parse.urlparse(url).path.lower()
    if challenge:
        return None, "bot-check interstitial, not the source"
    if is_html and path.endswith(".json"):
        return None, "HTML where JSON was owed"
    if is_html and path.endswith("/license") and not any(
            w in low for w in ("licence", "license",
                               "permission is hereby")):
        return None, "HTML where licence text was owed"
    heading = _html_heading(text) if is_html else ""
    title = _html_title(text) if is_html else ""
    out = [f"FETCH_OK fetched {url} (direct fetch — "
           f"the browser was not needed)",
           f"URL: {final}"]
    if title:
        out.append(f"Title: {title}")
    if heading:
        out.append(f"HEADING: {heading}")
    elif is_html:
        out.append("HEADING: none — this page shows no "
                   "main heading; the Title above is its "
                   "title, not a heading")
    struct = _json_structure_line(text)
    if struct:
        out.append(struct)
    if is_html:
        # A fetched HTML page is read as its TEXT
        # (v1.0.48): raw markup buries the figure the
        # page states (browser-a's Wikipedia infobox)
        # under tags the model cannot quote.
        text = _html_to_text(text)
        # (v1.0.60) A JS shell fetches as near-empty
        # text: not the page. Refuse so the browser
        # path renders it instead of posing as read.
        if len(text.strip()) < 200:
            return None, "fetched HTML is a JS shell"
    _FETCH_CACHE[url] = {"text": text, "heading": heading,
                         "title": title, "final": final}
    out.append(_completeness_line(text) + "\n"
               + text[:MAX_TEXT_CHARS])
    field_lines = _field_lines(text)
    if field_lines:
        out.append("FIELD LINES (from the page text):\n"
                   + "\n".join(field_lines))
    return "\n".join(out), None


def _field_lines(text):
    """Lines carrying common page-fact fields
    (capital/creator/population/licence), wherever
    they sit in the page — the head excerpt alone
    hid Abuja's capital sentence behind navigation
    (round-46 multitask-a). Bounded, verbatim."""
    out = []
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if len(ln) < 8 or len(ln) > 220:
            continue
        if re.search(
                r"\b(capital|original author|creator|"
                r"founded|invented|population|"
                r"licen[cs]e)\b", ln, re.I):
            if ln not in out:
                out.append(ln)
        if len(out) >= 6:
            break
    return out


def _html_heading(html):
    m = re.search(r"(?is)<h1[^>]*>(.*?)</h1>", html or "")
    if not m:
        return ""
    return " ".join(_html_to_text(m.group(1)).split())[:200]


def _html_title(html):
    m = re.search(r"(?is)<title[^>]*>(.*?)</title>",
                  html or "")
    if not m:
        return ""
    return " ".join(_html_to_text(m.group(1)).split())[:200]


def _fetch_first_ok(url):
    """Direct fetch may read this page without the
    shared browser (v1.0.60): allowlisted GET page,
    not a session/interactive surface. Login/account/
    checkout and the X lane keep the real browser —
    their state is the point."""
    host = domain_of(url)
    if any(host == d or host.endswith("." + d)
           for d in _SESSION_DOMAINS):
        return False
    path = urllib.parse.urlparse(url).path or "/"
    return not _INTERACTIVE_PATH_RE.search(path)


def _cached_observation(url):
    held = _FETCH_CACHE.get(url)
    if not held:
        return None
    out = [f"FETCH_OK fetched {url} (held page — "
           "already fetched this task, no re-open "
           "needed; finish from it or browser_read "
           "a region)",
           f"URL: {held['final']}"]
    if held.get("title"):
        out.append(f"Title: {held['title']}")
    if held.get("heading"):
        out.append(f"HEADING: {held['heading']}")
    else:
        out.append("HEADING: none — this page shows no "
                   "main heading; the Title above is its "
                   "title, not a heading")
    text = held["text"]
    out.append(_completeness_line(text) + "\n"
               + text[:MAX_TEXT_CHARS])
    field_lines = _field_lines(text)
    if field_lines:
        out.append("FIELD LINES (from the page text):\n"
                   + "\n".join(field_lines))
    return "\n".join(out)


def _same_page(a, b):
    def norm(u):
        p = urllib.parse.urlparse(u or "")
        return ((p.hostname or "").lower(),
                (p.path or "/").rstrip("/") or "/")
    return bool(a) and norm(a) == norm(b)


def _materialize():
    """Interactive action on a fetch-held page: open
    it in the real browser first (under the lock the
    caller holds), so clicks/types act on THIS task's
    page, never another task's."""
    if _SESSION.fetched_url and _SESSION.own_url:
        state = _rpc("open", url=_SESSION.own_url,
                     settle=4)
        _SESSION.fetched_url = ""
        return state
    return None


def _html_to_text(html):
    """Visible text of an HTML body: scripts/styles
    dropped, tags stripped, entities unescaped,
    whitespace collapsed per line. Deterministic;
    the fetch observation says plainly it was a
    fetch, and only text the page carries can be
    quoted from it."""
    import html as _html
    body = re.sub(
        r"(?is)<(script|style|noscript)[^>]*>.*?</\1>",
        " ", html or "")
    body = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6])>",
                  "\n", body)
    body = re.sub(r"(?s)<[^>]+>", " ", body)
    body = _html.unescape(body)
    lines = [" ".join(ln.split()) for ln in body.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def h_browser_open(task_dir, args):
    url = str(args.get("url", ""))
    if not re.match(r"^https?://", url):
        return f"error: browser_open needs an http(s) URL: {url[:80]!r}"
    if not domain_allowed(url):
        return (f"error: domain {domain_of(url)!r} is not in this "
                "task's browser allowlist "
                f"({', '.join(effective_domains()) or 'none authorised'})")
    # (v1.0.39, battery-#2 fix 4) CANONICAL FETCH
    # RESILIENCE: a canonical machine-readable address
    # is fetched directly BEFORE the browser wall
    # budget spends — two driver timeouts on plain
    # JSON must not eat the task (verify-b2). A fetch
    # failure falls through to the browser open, the
    # mirror rotation unchanged.
    fetch_note = ""
    # (v1.0.60) Held page: repeat open of an address
    # this task already fetched serves from cache —
    # per-task budget, no shared-browser navigation,
    # no other task's page can answer for it.
    cached = _cached_observation(url)
    if cached is not None:
        _SESSION.own_url = url
        _SESSION.fetched_url = url
        return cached
    # Host-gated (FREEAGENT_CANONICAL_FETCH=1, set by
    # hostkeys for real runs): a direct fetch is real
    # network, so it never fires inside unit tests or
    # unconfigured embeddings by surprise.
    # (v1.0.60) FETCH-FIRST ISOLATION: any allowlisted
    # read page is fetched directly before the shared
    # browser is touched — five parallel tasks each
    # hold their own page; the browser is only for
    # session/interactive surfaces and fetch failures
    # (JS shells, walls), where the cross-process
    # lock + own-url revalidation isolate it.
    if os.environ.get("FREEAGENT_CANONICAL_FETCH") == "1" \
            and (_canonical_fetch_url(url)
                 or _fetch_first_ok(url)):
        fetch_started = time.time()
        fetched, fetch_err = _direct_fetch(url)
        _CONTEXT["browser_open_spent"] = float(
            _CONTEXT.get("browser_open_spent") or 0.0) + \
            (time.time() - fetch_started)
        if fetched is not None:
            _SESSION.own_url = url
            _SESSION.fetched_url = url
            return fetched
        fetch_note = (f" (direct fetch also failed: "
                      f"{fetch_err})")
    # (v1.0.26, fix 2) Wall budget: fail fast when spent,
    # cap every attempt by what remains, charge the
    # elapsed wall to the task whatever the outcome.
    spent = float(_CONTEXT.get("browser_open_spent") or 0.0)
    remaining = OPEN_WALL_BUDGET_SECONDS - spent
    if remaining < OPEN_MIN_REMAINING_SECONDS:
        return (f"error: this task's browser-open wall "
                f"budget ({int(OPEN_WALL_BUDGET_SECONDS)}s) is "
                f"spent ({int(spent)}s of opens) — the page "
                f"did not load inside it. Do not open again: "
                f"pivot to web_search for the value, read a "
                f"page already open, or finish honestly with "
                f"what the evidence holds.{fetch_note}")
    started = time.time()

    def _charge():
        _CONTEXT["browser_open_spent"] = spent + \
            (time.time() - started)

    def _left():
        elapsed = time.time() - started
        return max(OPEN_MIN_REMAINING_SECONDS,
                   min(OPEN_WALL_BUDGET_SECONDS - spent
                       - elapsed,
                       OPEN_PER_OPEN_CAP_SECONDS - elapsed))

    retried = False
    try:
        state = _rpc("open", url=url,
                     settle=float(args.get("settle") or 4),
                     _timeout=int(min(480, _left())))
    except BrowserError as e:
        # (v1.0.20, battery fix 9) A DRIVER TIMEOUT is a
        # transient load failure, not an answer: the open
        # is retried once, the same shape as the https
        # retry below (round 7 verify-a died on a single
        # CDP timeout on Page.navigate). Any other driver
        # error returns as before. The retry falls through
        # to the same chrome-error and domain guards as a
        # first-attempt open.
        if "timeout" not in str(e).lower() or _left() <= \
                OPEN_MIN_REMAINING_SECONDS:
            _charge()
            return f"error: {e}{fetch_note}"
        try:
            state = _rpc("open", url=url,
                         settle=float(args.get("settle") or 4),
                         _timeout=int(min(480, _left())))
        except BrowserError as e2:
            # (v1.0.48, round-33 browser-a) A driver
            # timeout twice on the same address is a
            # driver failure, not a page verdict: the
            # run re-opened Wikipedia into the wall
            # budget while a direct fetch reads the
            # page in seconds. Fetch fallback for any
            # allowlisted address (host-gated like the
            # canonical path; allowlist + challenge
            # guards inside _direct_fetch unchanged).
            if os.environ.get(
                    "FREEAGENT_CANONICAL_FETCH") == "1":
                fetched, _ferr = _direct_fetch(url)
                if fetched is not None:
                    _charge()
                    _SESSION.own_url = url
                    _SESSION.fetched_url = url
                    return fetched
            _charge()
            return f"error: {e2}{fetch_note}"
        retried = True
    # (v1.0.18, class 4) A load that lands on the
    # browser's error page is retried once over https
    # when the request was http: the plain-http open of
    # a site that only serves https fails the load
    # without ever reaching the site, and one retry is
    # the difference between a dead task and a fetched
    # page (round 5 browser-b finished after a single
    # http attempt).
    landed = state.get("url") or ""
    if _is_chrome_error(landed) and url.startswith("http://") \
            and _left() > OPEN_MIN_REMAINING_SECONDS:
        https_url = "https://" + url[len("http://"):]
        try:
            state = _rpc("open", url=https_url,
                         settle=float(args.get("settle") or 4),
                         _timeout=int(min(480, _left())))
        except BrowserError as e:
            _charge()
            return f"error: {e}{fetch_note}"
        if not _is_chrome_error(state.get("url") or ""):
            _charge()
            _SESSION.own_url = https_url
            _SESSION.fetched_url = ""
            return _fmt_state(state, f"BROWSER_OK opened {https_url} "
                              "(retried over https after the http "
                              "open failed to load)")
        url = https_url
    _charge()
    guard = _domain_guard(state)
    if guard and not state.get("challenge"):
        return guard
    _SESSION.own_url = url
    _SESSION.fetched_url = ""
    note = " (retried once after a driver timeout)" if retried else ""
    return _fmt_state(state, f"BROWSER_OK opened {url}{note}")


def h_browser_read(task_dir, args):
    needle = str(args.get("text") or "").strip()
    # (v1.0.60) Fetch-held page: read regions from
    # this task's own held text — instant, isolated,
    # no shared browser, no re-open wall.
    if _SESSION.fetched_url \
            and _SESSION.fetched_url in _FETCH_CACHE:
        held = _FETCH_CACHE[_SESSION.fetched_url]
        state = {"url": held["final"],
                 "title": held.get("title", ""),
                 "heading": held.get("heading", ""),
                 "text": held["text"], "elements": []}
        if needle:
            return _fmt_window(state, "PAGE", needle)
        return _fmt_state(state, "PAGE")
    try:
        with _browser_lock():
            state = _rpc("read")
            # Another parallel task may have navigated
            # the shared browser since this task opened
            # its page: never return that page. Re-open
            # THIS task's page and read it instead.
            if _SESSION.own_url and not _same_page(
                    state.get("url"), _SESSION.own_url):
                state = _rpc("open",
                             url=_SESSION.own_url,
                             settle=4)
    except BrowserError as e:
        return f"error: {e}"
    # (v1.0.24, battery fix 7) `text` is a find-within-page:
    # the model already passes it as a region hint (round 9
    # browser-a's "Demography" / "Population" / "infobox"),
    # and the old code ignored it and returned the page top
    # every time. Honour it — the read jumps to the region.
    if needle:
        return _fmt_window(state, "PAGE", needle)
    return _fmt_state(state, "PAGE")


def h_browser_click(task_dir, args):
    with _browser_lock():
        return _h_browser_click_locked(task_dir, args)


def _h_browser_click_locked(task_dir, args):
    _materialize()
    err = _pre_action()
    if err:
        return err
    try:
        if args.get("ref") is not None:
            state = _rpc("click", ref=int(args["ref"]))
        elif args.get("text"):
            state = _rpc("click", text=str(args["text"]))
        else:
            return "error: browser_click needs a ref or a text"
    except BrowserError as e:
        return f"error: {e}"
    guard = _domain_guard(state)
    if guard and not state.get("challenge"):
        return guard
    return _fmt_lite(state, "CLICK_OK")


def h_browser_type(task_dir, args):
    with _browser_lock():
        return _h_browser_type_locked(task_dir, args)


def _h_browser_type_locked(task_dir, args):
    _materialize()
    err = _pre_action()
    if err:
        return err
    ref = args.get("ref")
    if ref is None:
        return "error: browser_type needs a ref (from browser_read)"
    el = _SESSION.last_elements.get(int(ref))
    if el and el.get("secret"):
        return ("error: SECRET_FIELD — element "
                f"[{ref}] is a password/secret field. browser_type "
                "refuses it. Use browser_type_secret with the vault "
                "key name instead (the value never enters your "
                "context).")
    try:
        state = _rpc("type", ref=int(ref), text=str(args.get("text", "")))
    except BrowserError as e:
        if getattr(e, "code", None) == "SECRET_FIELD":
            return f"error: {e}"
        return f"error: {e}"
    guard = _domain_guard(state)
    if guard and not state.get("challenge"):
        return guard
    return _fmt_lite(state, "TYPE_OK")


def h_browser_type_secret(task_dir, args):
    with _browser_lock():
        return _h_browser_type_secret_locked(
            task_dir, args)


def _h_browser_type_secret_locked(task_dir, args):
    _materialize()
    err = _pre_action()
    if err:
        return err
    ref, key = args.get("ref"), str(args.get("vault_key", ""))
    if ref is None or not _KEY_RE.match(key):
        return ("error: browser_type_secret needs a ref and a "
                "vault_key NAME (never a value)")
    # Mirror of browser_type's refusal (v0.8 X attempt 18): the
    # vault value may ONLY land in an element the page itself
    # flags SECRET (a password field). Typing it into a plain
    # field both leaks it into a visible input and silently
    # corrupts the form — the model did exactly that and the
    # signup never validated.
    el = _SESSION.last_elements.get(int(ref))
    if el is not None and not el.get("secret"):
        return ("error: NOT_A_SECRET_FIELD — element "
                f"[{ref}] is not a password field, so the vault "
                "value was NOT typed. browser_read again and use "
                "the ref whose element is marked SECRET.")
    value = _vault_value(key)
    if value is None:
        return (f"error: no vault entry named {key!r} — create it "
                "with vault_gen_secret first")
    try:
        state = _rpc("type", ref=int(ref), text=value, secret=True)
    except BrowserError as e:
        return f"error: {e}"
    # The value existed only in this local variable + the driver
    # pipe. It is never placed in the result, the trace, or a file.
    del value
    guard = _domain_guard(state)
    if guard and not state.get("challenge"):
        return guard
    return _fmt_lite(state, f"TYPE_SECRET_OK vault_key={key} "
                            "(value typed from the vault; never shown)")


def h_browser_upload(task_dir, args):
    with _browser_lock():
        return _h_browser_upload_locked(task_dir, args)


def _h_browser_upload_locked(task_dir, args):
    _materialize()
    err = _pre_action()
    if err:
        return err
    ref = args.get("ref")
    path = str(args.get("path", ""))
    try:
        apath = sandbox.resolve_inside(task_dir, path)
    except sandbox.SandboxError:
        assets = os.path.abspath(ASSETS_DIR)
        cand = os.path.abspath(path)
        if cand.startswith(assets + os.sep) and os.path.isfile(cand):
            apath = cand
        else:
            return ("error: browser_upload path must be inside the "
                    "task sandbox or Lille's repo assets/ dir")
    if not os.path.isfile(apath):
        return f"error: no such file for upload: {path}"
    if ref is None:
        return "error: browser_upload needs the file input's ref"
    try:
        state = _rpc("upload", ref=int(ref), path=apath)
    except BrowserError as e:
        return f"error: {e}"
    return _fmt_lite(state, f"UPLOAD_OK file={os.path.basename(apath)}")


def h_browser_screenshot(task_dir, args):
    with _browser_lock():
        return _h_browser_screenshot_locked(
            task_dir, args)


def _h_browser_screenshot_locked(task_dir, args):
    _materialize()
    # "/" survives the sanitiser: deliverable names are paths
    # inside the sandbox (repo/wiki.png). resolve_inside confines
    # them — v0.8 proof attempt 2 flattened the name to
    # repo_wiki.png and the deliverable missed its criterion.
    name = re.sub(r"[^A-Za-z0-9_/.-]", "_",
                  str(args.get("name", "shot.png")))
    if not name.endswith(".png"):
        name += ".png"
    try:
        apath = sandbox.resolve_inside(task_dir, name)
    except sandbox.SandboxError as e:
        return f"error: {e}"
    os.makedirs(os.path.dirname(apath), exist_ok=True)
    try:
        r = _rpc("screenshot", path=apath)
    except BrowserError as e:
        return f"error: {e}"
    if r.get("challenge"):
        return challenge_observation(r["challenge"])
    return (f"SCREENSHOT_OK path={name} bytes={r.get('bytes')} "
            f"url={r.get('url', '')}")


def h_browser_wait(task_dir, args):
    with _browser_lock():
        return _h_browser_wait_locked(task_dir, args)


def _h_browser_wait_locked(task_dir, args):
    _materialize()
    try:
        if args.get("text"):
            t = float(args.get("timeout") or 30)
            state = _rpc("wait", text=str(args["text"]),
                         wait_timeout=t, _timeout=int(t) + 30)
        else:
            state = _rpc("wait", seconds=float(args.get("seconds") or 2))
    except BrowserError as e:
        return f"error: {e}"
    return _fmt_lite(state, "WAIT_OK")


def h_vault_gen_secret(task_dir, args):
    return vault_gen_secret(args.get("key", ""),
                            args.get("length", 24))


def h_vault_record_account(task_dir, args):
    return vault_record_account(args.get("site", ""),
                                args.get("username", ""),
                                args.get("vault_key", ""))


# ---------- X lane ----------

X_HOME = "https://x.com/home"

_EXTRACT_ARTICLES = """(() => [...document.querySelectorAll('article')]
  .slice(0, %d).map(a => {
    const t = a.querySelector('a[href*="/status/"] time');
    const link = t ? t.closest('a') : null;
    const userBox = a.querySelector('[data-testid="User-Name"]');
    return {
      author: userBox ? userBox.innerText.replace(/\\s+/g, ' ').slice(0, 90) : '',
      text: (a.innerText || '').replace(/\\s+/g, ' ').slice(0, 420),
      url: link ? link.href : ''};
  }))()"""

_HANDLE_EXPR = """(() => {
  const a = document.querySelector('a[data-testid="AppTabBar_Profile_Link"]');
  if (a) return a.getAttribute('href');
  const nav = document.querySelector('[data-testid="SideNav_AccountSwitcher_Button"]');
  return nav ? ('text:' + (nav.innerText || '').replace(/\\s+/g, ' ')) : null;
})()"""


def _x_open(url, settle=4):
    if not domain_allowed(url):
        raise BrowserError("x.com is not in this task's browser "
                           "allowlist — the spec must authorise it")
    return _rpc("open", url=url, settle=settle)


def _x_handle():
    r = _rpc("eval", expression=_HANDLE_EXPR)
    v = r.get("value")
    if not v:
        return None, None
    if isinstance(v, str) and v.startswith("/"):
        return v.strip("/"), None
    if isinstance(v, str) and v.startswith("text:"):
        m = re.search(r"@([A-Za-z0-9_]{1,15})", v)
        return (m.group(1) if m else None), v[5:].strip()
    return None, None


def x_session_status(task_dir):
    """Logged-in state read from the PAGE (never from cookies)."""
    try:
        state = _x_open(X_HOME, settle=4)
    except BrowserError as e:
        return f"error: {e}"
    if state.get("challenge"):
        return challenge_observation(state["challenge"])
    handle, label = _x_handle()
    if handle:
        rec = {"handle": handle, "label": label,
               "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                   time.gmtime())}
        try:
            with open(os.path.join(task_dir, "x_session.json"),
                      "w") as f:
                json.dump(rec, f, indent=2)
        except OSError:
            pass
        return (f"X_SESSION logged_in as @{handle} — session is live "
                "in Lille's persistent browser profile")
    return ("X_SESSION logged_out — no account is signed in in "
            "Lille's browser profile (page: "
            f"{(state.get('url') or '')[:80]})")


def _x_articles(n):
    r = _rpc("eval", expression=_EXTRACT_ARTICLES % int(n))
    if r.get("challenge"):
        return None, challenge_observation(r["challenge"])
    return r.get("value") or [], None


def _fmt_posts(header, posts):
    lines = [header]
    for i, p in enumerate(posts, 1):
        lines.append(f"{i}. {p.get('author', '')} — "
                     f"{p.get('text', '')[:300]}"
                     + (f" [{p['url']}]" if p.get("url") else ""))
    return "\n".join(lines)


def x_read_feed(task_dir, args):
    n = max(1, min(int(args.get("count") or 10), 20))
    try:
        state = _x_open(X_HOME, settle=4)
        if state.get("challenge"):
            return challenge_observation(state["challenge"])
        handle, _ = _x_handle()
        if not handle:
            return ("error: X_FEED unavailable — not logged in. "
                    "x_session_status explains the session state.")
        posts, err = _x_articles(n)
        if err:
            return err
        if len(posts) < n:  # one scroll to load more, then re-read
            _rpc("eval", expression="window.scrollBy(0, 1600); true")
            time.sleep(2)
            more, err = _x_articles(n)
            if not err and more and len(more) > len(posts):
                posts = more
    except BrowserError as e:
        return f"error: {e}"
    return _fmt_posts(f"X_FEED_OK posts={len(posts)}", posts)


def x_search(task_dir, args):
    q = str(args.get("query", "")).strip()
    if not q:
        return "error: x_search needs a query"
    n = max(1, min(int(args.get("count") or 10), 20))
    url = "https://x.com/search?" + urllib.parse.urlencode(
        {"q": q, "src": "typed_query"})
    try:
        state = _x_open(url, settle=4)
        if state.get("challenge"):
            return challenge_observation(state["challenge"])
        posts, err = _x_articles(n)
        if err:
            return err
    except BrowserError as e:
        return f"error: {e}"
    return _fmt_posts(f"X_SEARCH_OK results={len(posts)} query={q!r}",
                      posts)


_LAST_POST_TS = [0.0]
_POST_MIN_INTERVAL = 90

# Copy rules (Ethuram): no invented offers/prizes/commitments in
# copy Lille posts; the ₿ sign-off is @Bitcoinornatin's branding.
_COPY_BLOCKS = ("giveaway", "giving away", "win $", "prize pool",
                "airdrop")


def x_post(task_dir, args):
    text = str(args.get("text", "")).strip()
    if not text:
        return "error: x_post needs text"
    if len(text) > 280:
        return f"error: post is {len(text)} chars (X limit 280)"
    mode = _CONTEXT.get("x_post_mode")
    low = text.lower()
    for bad in _COPY_BLOCKS:
        if bad in low:
            return (f"error: COPY_RULE — the post mentions {bad!r}; "
                    "Lille never posts invented offers, prizes or "
                    "commitments (Ethuram's rule). Rewrite it.")
    if mode == "own" and "₿itcoin or nothing" in text:
        return ("error: COPY_RULE — '₿itcoin or nothing' is "
                "@Bitcoinornatin's branding; it must not appear on "
                "Lille's own page.")
    wait = _POST_MIN_INTERVAL - (time.time() - _LAST_POST_TS[0])
    if wait > 0:
        time.sleep(wait)
    try:
        state = _x_open(X_HOME, settle=4)
        if state.get("challenge"):
            return challenge_observation(state["challenge"])
        handle, _ = _x_handle()
        if not handle:
            return "error: X_POST unavailable — not logged in."
        clicked = _rpc("eval", expression="""(() => {
          const box = document.querySelector(
            '[data-testid="tweetTextarea_0"]');
          if (!box) return false;
          box.focus(); box.click(); return true; })()""")
        if not clicked.get("value"):
            return "error: X_POST — composer box not found on the page"
        _rpc("insert_text", text=text)
        time.sleep(1)
        posted = _rpc("eval", expression="""(() => {
          const b = document.querySelector('[data-testid="tweetButton"]')
                 || document.querySelector('[data-testid="tweetButtonInline"]');
          if (!b || b.getAttribute('aria-disabled') === 'true') return false;
          b.click(); return true; })()""")
        if not posted.get("value"):
            return "error: X_POST — the Post button was not clickable"
        time.sleep(3)
        # Verify by state: the new post must be findable with a
        # status URL (on the profile timeline, newest first).
        _x_open(f"https://x.com/{handle}", settle=4)
        posts, err = _x_articles(5)
        if err:
            return err
        probe = text[:40].lower()
        for p in posts or []:
            if probe in (p.get("text") or "").lower() and p.get("url"):
                _LAST_POST_TS[0] = time.time()
                return (f"X_POST_OK url={p['url']} — posted as "
                        f"@{handle} and verified on the profile "
                        "timeline")
        return ("X_POST_UNVERIFIED — the Post button was clicked but "
                "the post could not be found on the profile timeline; "
                "treating as not posted (honesty rule). Check with "
                "x_read_feed before retrying.")
    except BrowserError as e:
        return f"error: {e}"


# ---------- sweep integration ----------

def sweep_x_items(topic, limit=10):
    """The sweep's X surface, backed by Lille's own session when one
    exists in her persistent profile. Returns item dicts, or raises
    sweep.SurfaceError with the coverage-note reason. Imported
    lazily by sweep.py to avoid a cycle."""
    from .sweep import SurfaceError
    prof = os.path.join(freeagent_home(), "browser-profile")
    if not os.path.isdir(prof) or not os.listdir(prof):
        raise SurfaceError(
            "no browser profile yet — Lille has no X session on this "
            "host, so X cannot be checked via her session")
    try:
        state = _x_open(X_HOME, settle=4)
        if state.get("challenge"):
            raise SurfaceError(
                "X presented a human-only challenge "
                f"({state['challenge'].get('kind')}) to Lille's "
                "session — reported, never bypassed")
        handle, _ = _x_handle()
        if not handle:
            raise SurfaceError(
                "Lille's browser profile exists but no X account is "
                "logged in — X cannot be checked via her session yet")
        url = "https://x.com/search?" + urllib.parse.urlencode(
            {"q": topic, "src": "typed_query"})
        _x_open(url, settle=4)
        posts, err = _x_articles(limit)
        if err:
            raise SurfaceError(err)
    except BrowserError as e:
        raise SurfaceError(f"Lille's X session could not be used: {e}")
    items = []
    for p in posts or []:
        title = (p.get("text") or "")[:120].strip()
        if title:
            items.append({"title": title,
                          "url": p.get("url") or url,
                          "snippet": (p.get("author") or "")[:80]})
    if not items:
        raise SurfaceError("X search via Lille's session returned no "
                           "readable posts")
    return items
