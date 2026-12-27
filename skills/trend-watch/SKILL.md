# trend-watch

Watch many sources, report only signal. Pattern studied from TrendRadar (GPL-3.0, pattern only, no code taken) and from open-source personal-radar projects (concept only, no code taken); text written here from scratch.

Fix the source list and keywords before watching; a watch without a question is noise collection. Poll on a schedule the user can see, deduplicate by story not by headline, and rank by relevance to the user's actual work — not by raw volume. Every report item carries its source link and time; never present a headline as a verified fact. Silence is a valid result: if nothing crossed the relevance bar, say nothing new rather than padding. Respect each source's terms and rate limits; public feeds and official APIs only, no account farming, no scraping behind logins the user did not provide.

Personal intelligence briefing: the radar form of this pack turns the user's standing interests into one curated daily briefing instead of a feed to doomscroll. Build it natively — an interest profile the user can read and edit (topics, people, projects, keywords, and explicit exclusions), sources spanning the places those interests actually move (for example X, Reddit, GitHub and news, each through its public or user-provided access), then a fixed daily cut: what changed since the last briefing, grouped by interest, each item one or two lines with source link and time, duplicates merged across sources, and a short "needs your step" tail only for items that genuinely require the user. Rank by consequence for the user's work — a deadline, a reply owed, a breaking change in a depended-on project — above popularity. Keep a seen-ledger so yesterday's item never reappears as new, and mark anything unverified as unverified rather than laundering it into fact. The briefing replaces scrolling; it never manufactures urgency, and a quiet day produces a short briefing that says so.

Adoption gate for any external radar/briefing code: audit before use — licence read in the repo itself, code and supply chain checked, and every key or account it demands listed. Lille's brain stays keyless; a tool that needs a paid model key to think is not adopted as-is, and personal keys live only in the user's vault, never shipped or shared. Where the concept is good and the code is not clean to take, rebuild the concept in Lille's own tools — pattern in, code out.

## Horizon caution (27 Dec)
Never read X through a logged-in scraper that risks
the main account (@jeetethuram) — no Apify/Playwright
account-risk routes. Safe routes and mirrors first,
official sources weighted above secondhand, dedupe
against memory before briefing; a broken scraper is
never an excuse to risk the account.
