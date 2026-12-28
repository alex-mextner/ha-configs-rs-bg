# Shared household media selection

## Source of the requirements

The guinea-pig implementation was recovered from the actual home host on
2026-12-06, rather than inferred from the fireplace implementation:

- `~/.local/bin/guinea-pig-discover`, 7,743 bytes, SHA-256
  `a741ee3b750bc620fe49deeeff4b01149ed06625abe45715ef33567dcdebc7c2`.
- HA `script.morskie_svinki_na_proektore`, read through
  `GET /api/config/script/config/morskie_svinki_na_proektore`.
  Its original configuration is retained as the inert regression fixture
  `tests/fireplace_media/fixtures/guinea-pig-playback-before.json`.
- HA `todo.morskie_svinki` and the existing
  `guinea_pigs_show_probe` / `guinea_pigs_show_counter` automations.
- The enabled `guinea-pig-discover.timer`: daily at 11:23, randomized by up
  to 20 minutes, persistent. Its oneshot service invokes
  `guinea-pig-discover --max 2`. This schedule is unchanged.

There are two related operations: ordering existing recordings and finding
new recordings. Both now use `scripts/host/ha_host_ambient_media.py`, while
their external service adapters and content-specific rules remain explicit.

## Playback order

The deployed guinea script uses Efraimidis-Spirakis sampling without
replacement. For a recording with `n` confirmed shows:

```text
weight = 1 / (1 + n)^1.5
key = log(U) * (1 + n)^1.5
```

Keys are sorted descending. The default nonzero uniform grid is the same as
the original HA template: integers 1 through 99,999 divided by 100,000.
The common function returns original items and draws once per distinct
recording identity. Invalid identities, counts, or random draws fail closed.
An optional positive finite preference multiplier divides the key; its default
is one and the guinea adapter does not override it. Preference changes affect
the probability, rather than imposing a separate sort that erases weighting.

For guinea pigs, the script reads open todo items, extracts `youtube:ID`
and `shows:N`, and asks the authenticated host's
`POST /media/ambient/order` for that permutation. The endpoint accepts only
a bounded list of IDs and nonnegative integer counts. It performs no network,
player, power, todo, or persistence operations. Duplicate todo IDs appear once,
using the largest supplied count so duplication cannot reset their history.

The actual HA payload is committed in
`scripts/ha/morskie_svinki_na_proektore.json`; its REST declaration is in
`packages/ambient_media.yaml`. A missing or unsuccessful ordering response
stops before the existing projector-start action. Empty playlists retain the
existing stop behavior. The endpoint returns IDs and counts; random ranking
keys are no longer exposed in the script response.

The remainder of the actual guinea playback script is preserved: one complete
ordered Kodi playlist per invocation, native shuffled=false, repeat=all.
The existing show-probe and show-counter automations remain the only writers
of guinea `shows:N`. Ordering does not count a show, and discovery does not
reset a count. The permutation is not recalculated on each EOF.

The fireplace controller consumes the same ordering primitive with its own
owned-session, content-alias, preference and native-confirmation rules.
Its playback remains repeat=off; content admission is still governed by
the fireplace catalog and independent audit evidence.

## Discovery profiles

| Rule | Guinea pigs | Fireplaces |
| --- | --- | --- |
| Discovery inputs | Original eight 4K-filtered queries | Existing two feeds and three queries, plus all three Lena reference IDs |
| Novelty | Todo items including completed, rejected history, and current-run IDs | Existing catalog and all candidate review history |
| Ranking | Trusted channel first, then views descending | Round-robin origin admission to the review queue |
| Metadata policy | Playable, not live, 1–40 minutes, horizontal >=1920 px; original topic/audio/content exclusions | Metadata can nominate a candidate; it cannot approve authenticity, a visible room, or long internal loop periods |
| Durable rejection | Existing `rejected.json` list | Existing rejected/manual-review rows |
| Default additions | At most two todo items per daily run | At most six new candidates per CI run |
| Incomplete/provider failures | Retry queue, never a content blacklist entry | Existing bounded metadata retries, never playback approval |

The same seven guinea channels retain their trusted ranking and audio/content
exceptions, with no new channel quota or diversity restriction. Identity uses
the native YouTube channel ID; display names remain labels. A trusted channel
can supply both additions, while an unrelated channel using the same name does
not gain an exception. Missing or malformed channel identity stays retryable.
The raw “no talking / no narration / no voice” declaration is captured before
negative-audio phrases are normalized; this repairs an unreachable exception
in the old ASR rule while retaining the existing content policy.

The IDs were confirmed from public native watch/channel metadata on 2026-12-06:

| Legacy label | Verified channel |
| --- | --- |
| Cavy Calm | [UCeatBLZ56lGmcBisvlIoWPw](https://www.youtube.com/watch?v=MnZpPs64LQ4&hl=en) |
| GuineaDad | [UCBnD6FWitIakVK8ID-QGT1A](https://www.youtube.com/watch?v=9hmEzGKrvLQ&hl=en) |
| Animal ASMR | [UCOBZeasbz1kDUCSuQNUIcaw](https://www.youtube.com/watch?v=d97H23jgj-Y&hl=en) |
| It's Pigs! | [UCVHZ6YNaSLE8fBiKMlIhPDA](https://www.youtube.com/watch?v=GhdMfGppcN8&hl=en) |
| phoenixrisingharley | [UCtGPSSkGUMmC--gahwOUT3Q](https://www.youtube.com/watch?v=vFppDTiZJHg&hl=en) |
| I C Cinnamon | [UCXX2GlzI3xPjp4dwtC1uTCw](https://www.youtube.com/watch?v=6lsHKFUeY9E&hl=en) |
| Yummy Celino | [UCc14t-crYpOSUoqJM8k9bLA](https://www.youtube.com/channel/UCc14t-crYpOSUoqJM8k9bLA?hl=en) |

Both adapters share public metadata parsing and round-robin unseen-ID
selection. A persisted query cursor moves the first origin on the next run,
so a repeatedly partial budget does not always favour the first source.
Known, rejected, and shared IDs do not consume another origin's turn.

Guinea retry bookkeeping is stored separately in
`~/.local/state/guinea-pig-discover/discovery.json`; the deployed rejected
list keeps its name and format. Up to three pending metadata records are
retried per run. Failed retries move behind other pending records. Successful
metadata inspections also stay queued until fresh HA readback confirms the
item exists, including candidates beyond the addition limit and interrupted adds.
The new inspection budget is 96 fresh records per run, plus those retries.
A public authentication/bot-check response, truncated page or missing native
metadata stays retryable. Missing native identity, title, channel, duration or
video dimensions cannot become a permanent content rejection. Missing search
titles require native inspection, and the first occurrence wins for duplicate
IDs within a run. None of these absences proves the content is unsuitable.

The command reads both needs_action and completed HA items before discovery,
refreshes that history after public inspection and immediately before each add,
and skips IDs that appeared meanwhile. IDs observed as open or completed in these fresh reads are skipped. The
existing HA API cannot make the separate history read and add globally atomic. An unavailable or malformed
todo history stops the run. An uncertain
add acknowledgement also stops immediately; the next invocation first reads
HA again, instead of blindly repeating the add. A private run lock prevents
overlapping instances. State replacements are atomic; dry-run retains all
state-file bytes and makes no todo writes.

The CLI reports complete, partial, unavailable and unconfirmed outcomes
separately. A complete run exits 0; a partial provider failure exits 2 while
retaining any confirmed additions; provider unavailability or an unconfirmed
add exits 1. The machine-readable receipt and private log carry the same
outcome and return code. A later write failure retains earlier confirmed
additions and identifies attempted items whose results remain uncertain. Pending
candidates keep their native inspection when a later search title changes.
Malformed titles require native inspection and
malformed descriptions stay retryable without interrupting other candidates.

## Home Assistant concurrency boundary

The installed Home Assistant 2026.9.3 `todo.add_item` accepts `item`,
`description`, `due_date` and `due_datetime`. It exposes no caller-selected UID,
uniqueness key, expected version or conditional insert. Its service constructs
an item without a UID. The actual `todo.morskie_svinki` entity uses `local_todo`;
that backend locks its internal mutation, then performs an unconditional add.
The exposed websocket operations list, move and subscribe to items.

These facts were read from the installed implementation on 2026-12-06:

| Installed source | SHA-256 |
| --- | --- |
| [todo/__init__.py](https://github.com/home-assistant/core/blob/2026.9.3/homeassistant/components/todo/__init__.py) | `06e163e59f11d15ddf3d6a587ff054a1e848d0692c1b01e636046fe006df0a14` |
| [local_todo/todo.py](https://github.com/home-assistant/core/blob/2026.9.3/homeassistant/components/local_todo/todo.py) | `897cbcd7e0c0fd784594b2d4e4416c9182c6d38a10d883260a43287e7203ed41` |

The command serializes cooperating CLI invocations with its file lock, refreshes
both open and completed history before writes, and confirms outcomes through
readback. An independent HA writer can still insert the same video between the
separate read and add requests. Global exactly-once insertion is therefore
outside this native API contract. Playback coalesces duplicate video IDs with
their largest existing show count. Existing todo entries and counter data
remain owned by Home Assistant; no compensating deletion or new integration is
introduced to pretend the read/add pair is atomic.

## Fireplace evidence boundary and CI

Lena's reference IDs are `WEwmnDa2s9k`, `nHLrPFCkhN4`, and `q87NJ-696WM`.
Unseen seeds enter the candidate queue even if all public indexes fail.
Already known catalog/history IDs retain their existing admission and review
records. Discovery never upgrades a metadata-only row to selectable.

Real scenes, visible surroundings, no synthetic imagery, and the agreed
minimum internal audio/video loop periods require the existing independent
full-media audit. User-selected references retain the catalog's explicit
user-selection basis; they do not acquire fabricated audit evidence.

`discover-fireplace-media.yml` retains its monthly cron
`31 9 1 * *` and manual trigger. Pull requests run discovery controls only.
The real scheduled/manual job uses the shared core and preserves the existing
candidate publication guards. Private logs are written under /tmp and uploaded
as a separate artifact so queue downloads retain their flat filenames.
Full-media audit remains a separate CI job.

CI checks execute the real discovery adapters, authenticated host HTTP route,
and actual HA script/REST template in Home Assistant 2026.9.3. They cover
completed exclusions, durable rejection, provider retries, duplicate IDs,
trusted ranking, fair origin rotation, all Lena seeds, weighted order,
the pure endpoint, and failure before power. The production timer and live
discovery command are not invoked by fixtures.

## Deployment and rollback

Install the reviewed `guinea_pig_discover.py` as the existing home command
`~/.local/bin/guinea-pig-discover`, together with its adjacent
`ha_host_ambient_media.py`. Preserve the current timer, token, todo contents,
show-counter automations, and rejected history. Keep an exact backup of the
old command before replacement. The immutable runtime CI artifact carries the
CLI as source for the home installation, alongside the common module. The new
state file is additional bookkeeping
and is compatible with rolling the command back.

The host bridge needs the new common module, its trusted import closure, the
pure-order route, and bounded HTTP dispatch. The live bridge entry differs
from repository main, so apply a reviewed scoped patch to a freshly
fingerprinted live preimage; do not replace the whole entry from main.
Preserve each exact preimage for rollback and verify the complete installed
postimage hash before restarting the existing service.

After the host route responds correctly, install the new REST declaration
and call the existing `rest_command.reload`. Update only the existing
guinea script configuration after comparing its fresh preimage with the
captured source, use the scoped script config API, whose native post-write hook reloads scripts
itself. No second script reload is needed. No new HA integration
or full HA restart is needed. Roll back the captured script configuration,
REST declaration and exact host preimages if acceptance fails.
