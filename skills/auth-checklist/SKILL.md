# auth-checklist

Defensive verification checklist for authentication you own or are authorised to test; authorised targets only, written permission or published scope before any active check. Work it as configuration review first, live checks last.

Tokens: the algorithm is pinned server-side and never read from the token header; none-alg and key-confusion shapes are refused. The kid header is treated as an opaque lookup key into a fixed key store — never a file path, never a URL, never a query fragment; unknown kid values fail closed. Issuer, audience, expiry and not-before are all verified, clock skew is bounded and stated. Keys rotate with overlap, old keys retire on a date, and verification failures return one generic error.

Paths: authorisation runs on the fully normalised path — percent-decoding applied once, repeatedly until stable, then dot-segments resolved — so an encoded spelling of a protected route cannot slip past a check written for the plain spelling. Compare the normalised path against the allowlist, not the raw request line. Sessions: identifiers rotate on privilege change, cookies carry Secure/HttpOnly/SameSite, and logout invalidates server-side. Each item ends pass, fail, or not-applicable with evidence; an unchecked item is never reported as passed.
