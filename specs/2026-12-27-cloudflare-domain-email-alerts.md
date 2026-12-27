# Cloudflare domain email sending — alerts/briefings route (design only, 2026-12-27)

Source lead: X batch2 2026-12-27 (@nmyx888), verified against Cloudflare's
24 Nov 2026 changelog in the research note. **This is a spec. Nothing here
authorises touching DNS.** Implementation is a separate, explicitly approved
step after the DNS check below.

## What it is

Cloudflare Email Sending is free on the Workers Free plan for sends to the
account's own **verified destination addresses only**; those sends are free
and uncounted. Arbitrary recipients require Workers Paid — out of scope.
Routes: REST API, SMTP submission (`smtp.mx.cloudflare.net:465`, username
literally `api_token`, password = an API token scoped Account → Email
Sending → Edit), or a Worker. Domain must use Cloudflare DNS.

## Lille use (only this)

- Send **from** a Fluid-domain address (e.g. `notice@…`) **to** the user's
  own verified Gmail address(es): Lille alerts, daily briefings, ops
  notifications (stuck task, route failure, pot threshold).
- Never customer/user email, never marketing, never arbitrary recipients —
  the free tier cannot do it and Lille must not pretend otherwise.
- Fallback stays the existing surfaces (in-app, Telegram); email is an
  additional lane, and a failed send is reported, never silently dropped.
- The API token, if the user creates one, lives only in Lille's encrypted
  vault (optional personal key, never shipped in the app/repo, never in
  chat/logs). No token = route absent, not degraded.

## Hard caution — receiving mail must not break

Current domain mail **receives** via ImprovMX forwarding to Gmail
(kanu@/ethuram@/townsville@fluidwallet.dpdns.org, verified 2026-12-24).
Onboarding a sending domain adds DNS records (SPF/DKIM, cf-bounce MX,
DMARC). Rules before any implementation:

1. Read the live DNS zone first and record the existing MX/SPF exactly.
2. **Never delete, replace or "switch" the ImprovMX MX/SPF receiving
   setup.** Sending records are additive only; if Cloudflare's onboarding
   wants to overwrite the receiving MX or SPF, stop and escalate — a
   broken inbox costs more than free alerts earn.
3. Confirm the domain is actually a zone in the user's Cloudflare account
   before assuming it can onboard at all (a dpdns.org subdomain may not be).
4. After any approved change, prove both directions live: a test alert
   arrives at the verified Gmail, and an inbound mail to the domain alias
   still forwards. One direction working proves nothing about the other.

## Rejected

- Paid arbitrary-recipient sending, user-facing transactional mail, and any
  DNS change bundled into a routine release.
