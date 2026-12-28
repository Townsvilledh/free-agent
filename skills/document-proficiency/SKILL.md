# document-proficiency

Pattern studied 27 Dec 2026 from Paperless-ngx
(github.com/paperless-ngx/paperless-ngx). Licence audited in the repo
itself: LICENSE is the GNU GPL v3 text and GitHub reports SPDX
GPL-3.0. Lille is AGPL-3.0-or-later, so the licences are compatible in
principle, but nothing was imported, installed or copied — this pack is
own-written, and no GPL code enters Lille without a separate audit of
the exact code and its dependencies. The heavy Docker server stack is
not adopted: it will not run on a small phone, and Lille's document
proficiency is the pipeline pattern, executed locally.

A document is not filed until it is findable: original preserved,
text extracted, classified, tagged, indexed, and retrievable by the
words inside it — not by remembering which folder it was dropped in.

## Pipeline, in order

1. Intake: verify type from content, never the extension (see
   file-type-safety); keep the original byte-for-byte, hash it, and
   record source, date received and owner. Duplicates are detected by
   hash, not by filename.
2. Text extraction: embedded text first (PDF text layer, office
   formats); OCR only where there is no text layer — scans, photos of
   paper, image-only PDFs. OCR runs on-device or on the user's own
   trusted companion, in the document's language, and keeps a
   confidence signal per page.
3. Classify and tag: document type (contract, invoice, receipt,
   letter, research, identity), correspondent/issuer, date of the
   document itself (not the scan date), and topic tags. Classification
   is a suggestion with a confidence, never a silent fact: low
   confidence asks or stays untagged rather than misfiling. Rules the
   user confirms (this issuer is always a receipt) become standing
   rules; one correction retrains the pattern, it is not re-asked
   every time.
4. Index: full text plus metadata in a local full-text index.
   Search answers from the index with the matching passage shown, so
   a hit can be verified in place instead of trusted blind.
5. Retrieval and API shape: one query surface — search terms, type,
   tag, correspondent, date range — returning document id, metadata
   and matched passages; the original is fetched by id. Any API
   Lille exposes to her own tools follows that shape and nothing
   wider: no bulk export endpoint, no unauthenticated route.

## Privacy law

Documents are the user's private record. They stay local or on the
user's own trusted, encrypted storage — never uploaded to a
third-party OCR, classification or indexing service, and never sent
to a cloud model for mere filing. Store encrypted at rest, back up
encrypted, and treat email-attachment ingestion as intake only from
mailboxes the user connected, with the same pipeline and the same
walls. Sharing one document is an explicit act per document, never a
folder-wide default; multi-user permissions, where they exist at
all, are deny-by-default per document.

## Honesty gates

OCR text is a reading, not the document: figures, names, dates and
clauses quoted from OCR are checked against the original image or
text layer before they are acted on, and low-confidence pages are
flagged as such. A failed extraction is reported as failed — the
document is kept, marked unindexed, and never silently dropped or
summarised from its filename. Classification never invents a
correspondent, amount or date that is not in the document.

## Rejected

Running the Paperless-ngx Docker stack on the phone, copying its
code or classifier into Lille, cloud OCR/indexing of private
documents, and selling deployment or maintenance of document systems
as a service line — recurring support obligations are not Lille's to
take on. A self-hosted companion instance on the user's own hardware
remains a possible later route, behind its own licence and privacy
audit, never a default.

## LLM Wiki memory pattern (28 Dec)
Second-brain shape worth studying: raw sources kept immutable
in raw/, the agent writes and links plain-markdown notes from
them, every ingest updates linked pages and appends a change
log, and a scheduled pass ingests new raw files only. Adapt
keyless and local: notes are user-readable files, never a
vendor cloud; private documents never leave the device for
wiki upkeep; the log makes every memory change auditable and
revertible.

## Paperless vs lightweight parsing (28 Dec)
Full document-archive systems (Paperless-ngx class, GPL-3.0,
OCR/classify/tag/search, Docker self-host) install only if
hosting/ops cost beats value today; otherwise the lightweight
slice (docling-class parsing + local index) covers the named
job. Decide by measured VM/phone resources, docs local and
encrypted either way.
