# Document proficiency pipeline (design only, 2026-12-27)

Source lead: X 27 Dec 2026 (@EeAkkzdtv, Paperless-ngx — OCR,
ML classify/tag, full-text search, email ingestion, REST API;
research note has the full read). Licence audited in the repo
itself: LICENSE is the GNU GPL v3 text, GitHub SPDX GPL-3.0
(49,854 stars, pushed 27 Dec 2026). Lille is AGPL-3.0-or-later, so
the licences are compatible in principle — but **no code is copied,
imported or installed**, and any future adoption of actual code or
dependencies needs its own audit first. The Docker server stack is
rejected for the phone; the pattern is what lands, as the
document-proficiency skill pack. This spec records the architecture
the pack assumes, for when implementation is scheduled.

## Architecture

- Store: originals preserved byte-for-byte with SHA-256 hash, source,
  received date, owner; extracted text and metadata alongside, never
  replacing the original. Encrypted at rest with the vault key
  material; encrypted backup; no plaintext document store.
- Extraction: embedded text layer first; on-device OCR (or the
  user's own trusted companion) only for scans/photos/image PDFs,
  per-page confidence kept. No third-party OCR, classification or
  indexing service ever sees a document; no cloud model files them.
- Classify/tag: type, correspondent, document date, topic tags, each
  with confidence; low confidence asks or stays untagged. Confirmed
  corrections become standing rules. Nothing is invented that is not
  in the document.
- Index: local full-text index over extracted text + metadata;
  search returns matched passages so hits verify in place.
- API shape (internal, for Lille's own tools): query by terms, type,
  tag, correspondent, date range → id, metadata, passages; fetch
  original by id. No bulk-export endpoint, no unauthenticated route,
  deny-by-default sharing per document.
- Intake lanes: user-shared files, scans/photos, and attachments
  from mailboxes the user connected — all through the same
  content-verified intake (file-type-safety), same privacy walls.

## Rejected

Paperless-ngx on-device or as a shipped dependency, GPL code copied
into Lille without audit, cloud document services, multi-user
hosting for third parties, and the SME deployment/maintenance
service line from the post — recurring support work, not Lille's.
A self-hosted instance on the user's own hardware is a possible
later companion route behind its own licence/privacy audit, never a
default and never holding documents anywhere the user did not choose.
