# Fireplace candidate discovery

The monthly job runs at 09:31 UTC on the first day of the month. It reads public
operator feeds and search pages and adds at most six unseen recordings to
`automation/fireplace-candidates`. It takes one unseen ID from each available
index in turn, keeping provider order inside that index, then starts another
round if the budget remains. Existing history, catalog IDs and duplicates across
indexes are skipped before consuming a turn. Empty or failed indexes cannot
block the others. It separately retries at most
three of the oldest incomplete watch-page or AI-disclosure metadata records.
A failed public request is recorded and does not discard the next source. There
are no authenticated downloads, cookie retries, full media downloads, playback,
power actions or runtime catalog writes in this job.

## History and admission

Every existing queue row remains in its original position, including ID-only
records, local evidence, manual rejections and records later promoted into the
runtime catalog. Catalog membership prevents new duplicate additions; it does
not erase the earlier review. Unknown top-level history fields also survive.
Unsupported queue schemas fail visibly without truncating the history.

Only an unreviewed candidate with a complete machine-row schema can have its
incomplete metadata retried. Incomplete or manually changed row schemas remain
unchanged and do not prevent other candidates from being published.
The refresh preserves its identity, first-seen date, notes, nonmetadata reasons
and all capture/room/repetition evidence. If a public watch request fails, it keeps
the previous title, duration, operator, publication date and description hash; only
the retry timestamp and metadata reasons advance. It may update public metadata or reject
an explicitly disclosed AI source. Human decisions are never retried or replaced.
Missing watch-page root data is marked `ai_disclosure_unchecked`. The current
parser does not distinguish a missing disclosure panel inside an otherwise parsed
watch root. Neither case, nor an absent label, proves that a recording is real.

An absent AI label, a promising title, a long runtime and an operator claim do
not approve a video. Every newly discovered record remains nonselectable with
unknown real-recording, room-framing, video-repeat and audio-repeat results.
The independent media review and an explicitly reviewed catalog change remain
necessary before autoplay. A genuine 52-minute recording is not filtered merely
because it is shorter than an hour.

## Publication boundary

The metadata job has read-only repository permission. A separate write job runs
only the fixed workflow code and validates the downloaded JSON against the
immutable prior queue fetched from GitHub. It allows only the bounded metadata
refreshes above and new unapproved candidates. It rejects changed human history,
removed rows, invented verification, duplicate identities and mismatched source
run/head metadata before its first GitHub write.

Both jobs read the queue using GitHub's Contents metadata plus the corresponding
Git blob. This supports queues above the Contents API's 1 MiB inline-content
limit. The read and output budget is consistently 2 MiB; reaching it produces a
clear failure while preserving the existing branch. Publication checks the
original branch head and uses a non-forced update, so a concurrent review cannot
be overwritten. The write job never imports executable code from its downloaded
artifact.

A bounded per-run autolog records counts, public request failure classes
and source/run identifiers. The workflow retains the log and resulting queue for
30 days. A completed run means its bounded queue work completed; inspect its
`errors` list for public metadata failures. Push and pull-request runs execute
fixture controls only, without public discovery or queue writes. Authorized manual
dispatches use the selected branch; release verification dispatches use `main`.

## Operator sources and bounded selection

The two feed IDs come from the saved public metadata of the recordings already
reviewed for the local pool. This identifies the operators; it does not approve
other uploads from their channels.

| Operator | Original recording | Exact channel ID | Saved metadata SHA-256 |
| --- | --- | --- | --- |
| Fog Forest Ambience | [t6HTrdGZFlk](https://www.youtube.com/watch?v=t6HTrdGZFlk) | `UCZpe0xr8vHFKI7JgPH29xGg` | `113bd318203288e95c2e3f68539b82243cc0254227e317a6f51d6947659cf4b4` |
| The Escaper | [UyVYTVktY90](https://www.youtube.com/watch?v=UyVYTVktY90) | `UCflxoE14C6zalJV8s4UXJJA` | `8bdfc2090df5566cc4317f0935baa649b58f665f52471608d654301283749df7` |

The retained metadata files are `<video-id>-ytdlp.json` under the project evidence
directory `fireplace-curation-20261129/operator-leads-second/`; they were inspected
on 2026-11-29. The three room/pub/cabin search queries are unchanged. There are
still only five index requests and at most six new plus three retry watch-page
requests. This allocation prevents a continuously updated feed from monopolizing
the six candidate slots; it cannot guarantee suitable framing or authentic footage.

The first two released discovery runs
[46248693248](https://github.com/alex-mextner/ha-configs-rs-bg-spomenik/actions/runs/46248693248)
and
[46248850075](https://github.com/alex-mextner/ha-configs-rs-bg-spomenik/actions/runs/46248850075)
completed publication but added twelve candidates from the old 24/7 operator
feeds. That exposed the previous feed-first truncation. The follow-up regression
uses twelve fresh results in every index and requires all five available origins
to contribute before any origin receives a second slot. Another control verifies
that known and shared IDs do not consume a source's turn or duplicate a request.

## Sources and validation

GitHub documents the Contents API size-dependent response and Git blob reads:

- https://docs.github.com/en/rest/repos/contents
- https://docs.github.com/en/rest/git/blobs

YouTube documents its disclosure labels and their limited meaning:

- https://support.google.com/youtube/answer/15447836?hl=en
- https://support.google.com/youtube/answer/14328491?hl=en

Hosted regressions execute the actual workflow read/publication Python blocks
against a bounded GitHub API fixture, as well as the real discovery path. They
cover ID-only and reviewed history, a 1.1 MiB queue, over-budget rejection,
transient/changed metadata, provider ordering, bounded retries, and a full
metadata-retry-to-publication transition preserving human notes. Failed retries
retain previously captured metadata, and malformed manual rows are preserved
without being fetched or blocking publication of a new candidate. These controls
prove queue behavior; they do not prove the authenticity or loop period of any
recording.

Shared source parsing, query rotation and the real guinea-pig consumer are documented in [Shared household media selection](ambient-media-selection.md).
