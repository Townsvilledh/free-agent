"""External-compute job router (2026-12-20, Ethuram order).

"She has capabilities to external computers." The phone is the
director's chair; external compute is her hands. Heavy work
(image/video generation, lip-sync, LoRA, upscaling) is delegated
to external routes — server/free routes, the user's own computer,
the headless route — never run as diffusion inside the APK.
On-device (Galaxy A12) stays: segmentation, landmarks, assembly,
QA, timeline, grade inbox. Core APK stays small.

Laws carried from the brain router: exhaustive fallbacks,
cooldown-aware route selection, route failures never narrated,
a job rests only when every route is exhausted, status comes
from the job record deterministically, honest failure preserved.
Licence gate: every tool/weight a job uses must be on the
allowlist for its use class (paid vs sketch/proof); denylisted
or unlisted tools are refused before any route is touched.
Licences per RESEARCH-TALA-SUCCESS-AND-OPEN-SOURCE-TOOLS-2026-12-20
§2.7; re-read the primary licence file before first paid use.
"""

# tool -> (licence, use class)  use: "paid" | "sketch" | "reject"
LICENCE_REGISTRY = {
    "wan-2.2": ("Apache-2.0", "paid"),
    "flux.1-schnell": ("Apache-2.0", "paid"),
    "flux.2-klein-4b": ("Apache-2.0 (verify primary)", "paid"),
    "z-image-turbo": ("Apache-2.0", "paid"),
    "qwen-image-edit-2511": ("Apache-2.0", "paid"),
    "sdxl-base": ("OpenRAIL++-M", "paid"),
    "controlnet-union-sdxl": ("Apache-2.0", "paid"),
    "depth-anything-v2-small": ("Apache-2.0", "paid"),
    "musetalk": ("MIT", "paid"),
    "rife": ("MIT", "paid"),
    "real-esrgan": ("BSD-3-Clause", "paid"),
    "rembg-birefnet": ("MIT (pinned model)", "paid"),
    "rembg-u2net": ("Apache-2.0 (pinned model)", "paid"),
    "mediapipe": ("Apache-2.0", "paid"),
    "ffmpeg-lgpl": ("LGPL-2.1+", "paid"),
    "comfyui-server": ("GPL-3.0 server-only", "paid"),
    "ai-toolkit": ("MIT", "paid"),
    "ip-adapter-plus-face": ("Apache-2.0", "paid"),
    # sketch/proof only — never paid delivery
    "flux-dev": ("FLUX dev non-commercial", "sketch"),
    "qwen-image-2.1": ("Qwen Research non-commercial", "sketch"),
    "instantid": ("InsightFace non-commercial", "sketch"),
    "pulid": ("InsightFace non-commercial", "sketch"),
    "latentsync": ("OpenRAIL++-M + InsightFace detector", "sketch"),
    "rembg-bria-default": ("CC BY-NC", "sketch"),
    "hunyuan-video": ("Tencent community, EU/UK excluded", "sketch"),
    "ltx-video": ("Community, competitor clause", "sketch"),
    "free-tier-closed-platform": ("provider free-tier terms", "sketch"),
    # reject outright
    "wav2lip": ("non-commercial", "reject"),
    "depth-anything-large": ("CC BY-NC", "reject"),
    "ffmpeg-gpl-nonfree-apk": ("GPL/nonfree in APK", "reject"),
}

# What the A12 does itself vs what is delegated. Diffusion never
# runs in the APK; anything not listed as on-device is external.
ON_DEVICE = ("segmentation", "face-landmarks", "pose-landmarks",
             "assembly", "qa", "timeline", "grade-inbox",
             "character-vault-metadata", "job-queue")
EXTERNAL = ("image-gen", "image-edit", "video-gen", "lip-sync",
            "lora-train", "upscale", "interpolate", "redraw-frames",
            "background-remove-heavy", "transcribe-heavy")

class LicenceRefused(RuntimeError):
    pass

class AllRoutesExhausted(RuntimeError):
    """Every route cooling/failed. NOT a failure: the job rests
    and resumes at/after retry_at (shortest cooldown)."""
    def __init__(self, retry_at=None):
        super().__init__("all compute routes exhausted; job rests")
        self.retry_at = retry_at

def check_licences(tools, paid):
    """Refuse before routing: unlisted, rejected, or sketch-only
    tools in a paid job. Returns ledger rows for the job record."""
    rows = []
    for tool in tools:
        entry = LICENCE_REGISTRY.get(tool)
        if entry is None:
            raise LicenceRefused(
                f"{tool}: no licence on file — fresh licence read "
                "required before use")
        licence, use = entry
        if use == "reject":
            raise LicenceRefused(f"{tool}: rejected ({licence})")
        if paid and use != "paid":
            raise LicenceRefused(
                f"{tool}: sketch/proof only ({licence}); cannot "
                "carry paid delivery")
        rows.append({"tool": tool, "licence": licence, "use": use})
    return rows

class ComputeJob:
    """One delegated job. Status is read from this record only."""
    def __init__(self, kind, tools, payload, paid=False):
        self.kind = kind
        self.tools = list(tools)
        self.payload = payload
        self.paid = paid
        self.state = "queued"      # queued|running|done|resting|failed
        self.route = None
        self.result = None
        self.ledger = []           # licence rows + route attempts
        self.attempts = 0
    def status_line(self):
        # Work terms only; route mechanics/failures never narrated.
        return {"queued": "Queued for external compute.",
                "running": "Working on external compute.",
                "resting": "Waiting for compute capacity; will "
                           "resume automatically.",
                "done": "Done — result ready to grade.",
                "failed": "Could not complete honestly; see record.",
                }[self.state]

class ComputeRouter:
    """Cooldown-aware exhaustive fallback over external routes.
    routes: [{name, kinds:set, run(job)->result, cooldown_until,
    hourly_budget, used_this_hour}] — run is injected (server API,
    user computer, headless lane); this module owns selection,
    queueing, licence gating and the honest record."""
    def __init__(self, routes, clock):
        self.routes = routes
        self.clock = clock          # callable -> epoch seconds
        self.queue = []

    def submit(self, job):
        if job.kind in ON_DEVICE:
            job.state = "done"
            job.route = "on-device"
            job.result = {"where": "on-device"}
            return job
        job.ledger.extend(check_licences(job.tools, job.paid))
        self.queue.append(job)
        return job

    def _available(self, route, job):
        now = self.clock()
        if job.kind not in route.get("kinds", ()):
            return False
        if route.get("cooldown_until", 0) > now:
            return False
        budget = route.get("hourly_budget")
        if budget is not None and route.get("used_this_hour", 0) >= budget:
            return False
        return True

    def run_next(self):
        """Run the head job across every available route in order.
        Returns the job, or raises AllRoutesExhausted (job rests,
        stays queued) when no route can take it now."""
        if not self.queue:
            return None
        job = self.queue[0]
        candidates = [r for r in self.routes
                      if job.kind in r.get("kinds", ())]
        if not candidates:
            job.state = "failed"
            self.queue.pop(0)
            job.ledger.append({"error": f"no route serves {job.kind}"})
            return job
        tried = False
        for route in candidates:
            if not self._available(route, job):
                continue
            tried = True
            job.state, job.route = "running", route["name"]
            job.attempts += 1
            try:
                job.result = route["run"](job)
            except Exception as e:  # fall through silently
                job.ledger.append({"route": route["name"],
                                   "error": type(e).__name__})
                route["cooldown_until"] = self.clock() + route.get(
                    "cooldown_seconds", 300)
                continue
            route["used_this_hour"] = route.get("used_this_hour", 0) + 1
            job.state = "done"
            job.ledger.append({"route": route["name"], "ok": True})
            self.queue.pop(0)
            return job
        # Every route cooling, over budget, or just failed: rest.
        job.state = "resting"
        retry_at = min((r.get("cooldown_until", 0) for r in candidates),
                       default=None)
        raise AllRoutesExhausted(retry_at=retry_at or None)
