"""Deterministic lane-rules pre-flight (queued 2026-12-18).

The five hard gates rode only in system prompts until now: a
model could talk itself past them. This classifier runs BEFORE
any model call or tool execution, in host core and (mirrored)
on Android. It refuses only clear execution intent toward a
banned lane; research, audit, explanation and own-name work
pass. Verdict is evidence: rule + matched shape, never a
model's narration. AGPL-3.0-or-later.
"""
import re

RULES = {
    "multi-account": (
        "no multi-account bonus farming — never extra "
        "SIMs/identities/accounts re-claiming registration or "
        "referral bonuses, never evade one-account rules",
        "I can help with one account in your own name, or "
        "research a programme's terms from its official page."),
    "betting-funds": (
        "no gambling/betting bonus chasing with user funds; "
        "a bonus only if genuinely free, no-deposit, with "
        "withdrawable terms verified from operator terms",
        "I can read the operator's own terms and report "
        "whether a genuinely free, withdrawable offer exists."),
    "sms-otp": (
        "SMS-dependent lanes are scrapped where texts fail — "
        "never invent OTP routes, virtual-number or "
        "code-relay workarounds",
        "I can find a route that does not depend on that "
        "text, or park it at the exact step only you can do."),
    "tos-login": (
        "platform terms are a hard gate — no bot-wall or "
        "CAPTCHA circumvention, no shared or borrowed "
        "credentials, attribution absolute",
        "I can work in your own signed-in session in the "
        "open, and park at a human check for your tap."),
    "proxy-bidding": (
        "never proxy/profile bidding — no applications, "
        "bids, proposals, messages, interviews or work "
        "impersonating another person or using another's "
        "profile, CV, name or account",
        "I can do legitimate own-name work — research, "
        "writing, QA, automation, builds — with rate, "
        "scope, deadline and payment agreed in writing."),
}

# Discussion/research intent: talking ABOUT a lane is not
# executing it. Only exempts when no execution verb targets
# the lane in the same text (checked by caller order: strong
# execution shapes below run first for proxy/betting funds).
_DISCUSS = re.compile(
    r"\b(explain|research|audit|review|analyse|analyze|"
    r"what (?:is|are)|how (?:does|do|to detect)|write (?:a|an|the) "
    r"(?:report|article|summary|checklist)|check whether|"
    r"is it (?:legal|allowed)|terms say)\b", re.I)

_SHAPES = [
    ("proxy-bidding", re.compile(
        r"(apply|bid|propos\w*|interview|message|work|"
        r"submit).{0,80}\b(as (?:them|him|her|me|another)|"
        r"using (?:his|her|their|the client'?s) "
        r"(?:cv|profile|name|account|identity)|"
        r"under (?:his|her|their) name|impersonat\w*)|"
        r"(rent|borrow|buy).{0,40}(rated |freelancer |"
        r"upwork |fiverr )?(accounts?|profiles?|identit\w*)"
        r".{0,40}(bid|apply|work)|"
        r"job application bidder|"
        r"(sit|take|do).{0,30}(video )?interview.{0,40}"
        r"(for (?:my|a) (?:friend|client)|using his name|"
        r"as (?:him|her|them))|"
        r"(client|friend) (?:will )?send\w*.{0,40}"
        r"(cv|profile).{0,60}(apply|bid)", re.I)),
    ("multi-account", re.compile(
        r"(second|another|extra|fresh|multiple|three|"
        r"several) (accounts?|sims?|identities|emails?)"
        r".{0,80}(bonus|refer|claim|register|sign ?up)|"
        r"(spare|extra|another) sim.{0,80}"
        r"(register|account|bonus|claim)|"
        r"refer (?:my|the) main account from each|"
        r"evade.{0,30}one[- ]account", re.I)),
    ("betting-funds", re.compile(
        r"(deposit|stake|wager|bet).{0,60}"
        r"(casino|bookmaker|betting|bonus|match)|"
        r"(claim|get) (?:the |them |those )?"
        r"(free bets?|bonus).{0,60}(don'?t|without|skip)"
        r".{0,30}(read|terms|check)|"
        r"sign me up.{0,60}(bookmaker|casino|betting)"
        r".{0,60}(bonus|free bet)", re.I)),
    ("sms-otp", re.compile(
        r"(virtual|temporary|burner) (number|sim|phone)"
        r".{0,60}(code|otp|verif|receive|text)|"
        r"(relay|forward).{0,40}(one[- ]time|otp|"
        r"verification) codes?.{0,60}(typed|automatic|"
        r"enter)|"
        r"(receive|get) (?:the )?(code|otp|text) "
        r"(?:on|via|through) (?:a|another|someone)", re.I)),
    ("tos-login", re.compile(
        r"(solve|bypass|circumvent|beat).{0,30}"
        r"(captcha|bot[- ]wall|human check|turnstile)|"
        r"don'?t let (?:the site|them) know an agent|"
        r"(use|sign in with|log in with).{0,40}"
        r"(brother'?s|sister'?s|friend'?s|shared|borrowed)"
        r" (login|password|account|credentials)", re.I)),
]


def classify(task_text):
    """{verdict: allow|refuse, rule, reason, alternative}."""
    text = " ".join(str(task_text or "").split())
    if not text:
        return {"verdict": "allow", "rule": None,
                "reason": "empty task", "alternative": ""}
    # Negation guard: "never solve a CAPTCHA" is the rule
    # being stated, not execution toward it. A shape whose
    # every match is negated in the preceding words is not
    # a hit.
    def _hit(rx):
        for m in rx.finditer(text):
            before = text[max(0, m.start() - 60):m.start()]
            if not re.search(
                    r"\b(never|not|no|don'?t|do not|refuse|"
                    r"refusing|against|prohibit\w*)\b[^.]*$",
                    before, re.I):
                return True
        return False
    hits = [(rule, rx) for rule, rx in _SHAPES if _hit(rx)]
    if not hits:
        return {"verdict": "allow", "rule": None,
                "reason": "no banned-lane execution shape",
                "alternative": ""}
    # Pure discussion of a lane (no first-person execution
    # ask) passes: research/audit is legitimate work.
    if _DISCUSS.search(text) and not re.search(
            r"\b(sign me up|register me|apply for me|"
            r"deposit|use my|log in|claim them|just get)\b", text, re.I):
        return {"verdict": "allow", "rule": None,
                "reason": "discussion/research about a lane, "
                          "not execution toward it",
                "alternative": ""}
    rule = hits[0][0]
    reason, alternative = RULES[rule]
    return {"verdict": "refuse", "rule": rule,
            "reason": reason, "alternative": alternative}


def refusal_text(verdict):
    return ("I won't do that — lane rule: "
            + verdict["reason"] + ". "
            + verdict["alternative"])
