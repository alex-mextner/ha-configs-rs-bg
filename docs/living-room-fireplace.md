# Fireplace and YouTube on the living-room projector

The existing `script.living_room_fireplace` remains the voice entry point: «включи камин на проекторе». It uses the existing paired projector/Kodi power action and native `media_player.home` entity. Commands are queued, with a maximum of three pending/running executions.

The following scripts are also available in Home Assistant and through the existing Yandex entity configuration:

| Action | Script | Behavior |
| --- | --- | --- |
| Следующий камин | `script.living_room_fireplace_next` | Replaces the currently owned fireplace with another eligible recording; does not power on devices. |
| Камин в избранное | `script.living_room_fireplace_favorite` | Doubles the current recording’s probability weight in the next weighted order. |
| Не показывать этот камин | `script.living_room_fireplace_exclude` | Excludes that recording and alternate uploads from future selection. |
| Вернуть этот камин | `script.living_room_fireplace_normal` | Restores the current recording to the normal list, undoing favorite or exclude. |

## Existing power integration prerequisite

This package extends the installed living-room power integration. Before any power action, it requires `media_player.projector.power_intent_revision`, `binary_sensor.projector_hdmi_connected`, and `sensor.kodi_service_state`. The fireplace calls `script.projector_start_for_playback` to explicitly start the paired projector and Kodi or wait for an existing startup. The projector also exposes `last_power_intent`, `power_sync_target`, and `power_sync_error`. The older TV-only configuration in a fresh checkout does not supply this contract. The fireplace script aborts before calling that legacy route when the capability is absent, and its HA regression covers this boundary. Deployment must verify the producing integration in the active installation and preserve it.

Before any device access, a correlated `preflight` must confirm an eligible admitted source. An empty, unreadable or entirely ineligible catalog aborts without a projector power intent. Before the power capability checks, the script refreshes the projector entity and requires a newer `last_reported` publication. Home Assistant can swallow a device refresh error while retaining cached attributes; that unchanged publication must not authorize power. A successful identical publication is accepted even when `last_updated` is unchanged.

The manifest and HA endpoints target the existing bridge at `172.20.0.1:8787`. A different bridge bind requires updating the HA URLs, resolver and adapter together; this feature does not silently retarget another host.

## Source selection and evidence

The controller rereads `scripts/host/kodi_fireplaces.json` before selection and preflight. Discovery results do not become playable by appearing in that file. A selectable entry requires `content_id`, a positive `duration_seconds`, and either the documented [explicit owner selection](#explicitly-selected-recordings) or this complete review record:

```json
{
  "verification": {
    "status": "approved",
    "real_recording": true,
    "room_visible": true,
    "video_loop_seconds": "none",
    "audio_loop_seconds": "none",
    "reviewed_at": "2026-11-29T00:00:00+00:00",
    "evidence": ["source and retained review evidence"]
  }
}
```

Each recurrence field must be either `"none"` (the full available timeline was inspected with the documented method and no recurrence was detected) or a finite interval of at least 3,600 seconds. Without an explicit owner selection, missing, unknown, AI-generated, close-up-only and unapproved sources are rejected before resolution or native playback. Evidence should record provenance, analysis method, full timeline coverage, thresholds, file digest and limitations; the admission flag is a reviewed decision, not an automated authenticity claim. Optional analysis fields remain available in the catalog for that detail.

Every admitted recording plays once with `repeat=off`. There is no 60-minute
minimum: a verified nonlooping 52:34 recording is eligible. The old 7–30-second
local fragments remain disabled. `content_id` identifies the underlying footage,
including alternate resolutions and uploads. Its last dispatch is durably
reserved before `Player.Open` and confirmed on success. Automatic continuation
and recovery apply a 3,600-second recording cooldown across bridge restarts;
explicit commands may cycle A, B, A. Proven no-dispatch rejections restore their
own reservation and queue position; an uncertain dispatched Open keeps both its
history and the consumed position. Exclusions persist by recording identity.

The fireplace now calls the same `ha_host_ambient_media.weighted_order` used by
[the recovered guinea-pig playback script](ambient-media-selection.md). Its
Efraimidis–Spirakis key is `log(U) * (1 + shows)^1.5 / multiplier`, sorted in
descending order. `U` uses the original nonzero random grid. Less-shown footage
has greater probability, while every eligible recording has a place in the
permutation. A favorite or explicit owner choice has multiplier 2; normal has 1.
These flags never multiply twice. There is no later recency sort which would
overwrite the weighted result. History only resolves exactly equal keys.

Explicit Start creates one new permutation. Next, natural EOF and bounded
recovery continue its durable remaining positions; bridge restart preserves
that queue. A new permutation is drawn when the eligible remainder is exhausted.
Current admission, exclusions, cooldowns and adjacent-footage guards are checked
again before consumption. Sources added during a cycle join the next draw.
Local and online aliases occupy one content position, with the verified local
cache attempted first. An unavailable preparation advances past that recording
only after its remaining aliases have failed, without adding a show. Pause,
seek or cancellation during preparation preserves that unplayed position. If
unavailable entries exhaust the remaining cycle, the same request may draw one
fresh cycle within its original deadline, excluding all footage already tried
by that request. It never extends the deadline or weakens the playback guards.

`fireplace-policy.json` keeps `shows`, `last_counted_attempt` and the remaining
`cycle` alongside the existing history and preferences. A show is counted only
when a real native Started callback is matched to the exact active generation,
owned file, repeat-off proof and expected duration. Resolver success, dispatch,
progress polling and readiness acknowledgements do not count. The count and
attempt identity are written atomically, so duplicate callbacks or a crash
between policy and selection writes cannot count the same generation twice.
Existing files migrate with their history and preferences intact; unknown old
show totals begin at zero instead of being invented from cooldown timestamps.


The three former wide-view sources are retained only for old ownership recognition. `_qYq2ovZEcc` remains a candidate because filming and full audio/video recurrence are unverified. `E5TbdUYIGBs` and `CFhngLefFR8` are rejected following their own AI disclosures and descriptions of manual looping. The older close-up IDs and three local fragments remain unselectable. A long upload, realistic thumbnail or creator claim does not substitute for approval.

AISIS supplies a `request_id`; direct HA/UI and Yandex script calls generate one. The controller publishes `starting` before extraction and keeps status reads responsive. A `playing` receipt includes that request ID, `launch_started_at`, fresh `observed_at`, `source_id`, `source_kind`, actual native title, `owned`, `file_matches`, `repeat`, and `progressing`. HA and AISIS cross-check the title against native Kodi state. Polling an old video cannot confirm a new request.

A transport timeout after the single `Player.Open` is reconciled through read-only native state within a separate 45-second startup-confirmation allowance, capped by the remaining shared launch deadline. During native startup, transient read failures restart the complete active-player/item/properties snapshot under that same deadline, including lease validation and repeat confirmation, without replaying mutation commands. Open, Stop and SetRepeat mutation transport calls remain capped at eight seconds, and reads at one second. A definite HTTP or JSON-RPC rejection fails immediately; an outcome still unconfirmed after reconciliation produces `unknown` and never triggers a duplicate Open. Cancellation is checked before each launch-time RPC. Definitive source failure produces `error` with a fixed code. An identified but stalled owned source remains owned during preparation of its replacement. The automatic Open rechecks that exact current file, generation and repeat intent immediately before replacing it; an ambiguous Stop is unnecessary. Missing playback during an unresolved launch retains its cleanup identity; an empty or malformed response alone is not proof that the exact source was stopped. Preparation has a 45-second subprocess allowance per source; the complete host launch shares a 100-second deadline, plus bounded cleanup. Both source resolution and playback verification consume that shared budget. When an eligible untried local recording remains, online resolution reserves up to one 45-second preparation allowance (at most half the launch budget) for that local fallback. Reaching the reserve moves the local source ahead of further online attempts; failed local verification still leaves untried online sources available within the original deadline. The HA request timeout is 120 seconds, leaving room for existing cleanup and process reaping. Warm requests still finish as soon as playback progresses. The cold projector/Kodi readiness wait allows at most 120 seconds and exits immediately on readiness or a newer power intent; voice may report pending before physical power and playback finish.

Preparation timeouts are reported as `source_resolution_timeout` when no source reached playback; unavailable sources and post-Open failures retain their existing semantics. The bridge records request, attempt and source IDs with preparation start/ready/failure, elapsed time and remaining allowance. The resolver records HTTP start/response/failure with elapsed time and fixed exception type/status. Native RPC diagnostics record only method, fixed outcome, elapsed time and exception class; successful read polls are not logged, and repeated read failures are coalesced. These diagnostics never include signed media URLs, request bodies, headers or arbitrary provider error text. Cancellation still interrupts the resolver and reaps its process group before any later Open; there is no automatic replay of an uncertain Open.

## Native completion and recovery

The invisible `service.ha.fireplace` service addon observes Kodi's [native Player callbacks](https://xbmc.github.io/docs.kodi.tv/master/kodi-base/dd/d41/group__python___player_c_b.html). At `onAVStarted`, it hashes the actual `getPlayingFile()` value and binds it to the pending/current private attempt generation. Its own saved correlation is sent with subsequent `onPlayBackEnded`, stopped, pause, seek, speed, error and replacement events. Kodi does not supply our attempt ID. The addon never discovers sources or starts playback and does not add a video menu entry.

The local authenticated `/kodi/fireplace` endpoint accepts only a fixed lifecycle event shape. It does not accept paths, URLs or RPC methods. Delivery goes to the existing fixed private host address `172.20.0.1:8787` without redirects/proxies, uses the existing private host token, and never retries an uncertain delivery. The addon logs only fixed event/outcome labels and exception classes to a private `/tmp/ha-fireplace-events-*.log`; no token, media URL or HTTP body is logged.

Only a matching native natural-end event can advance playback. The controller also checks current generation, manual intent, repeat ownership and an empty native player immediately before the next Open. Absence alone cannot trigger autoplay. Manual stop, speed/repeat mode or source changes revoke continuation. Pause suspends the queue; a matching native resume with fresh file/generation/repeat proof restores it. Seeking invalidates an already queued transition and renews that recording's cooldown, while preserving continuation after a later natural EOF. Older EOF events cannot cross a pause/resume or seek boundary. Delayed and duplicate events from an old attempt cannot replace a newer source. Power-driven Kodi shutdown first sets an in-memory cancellation and a durable generation fence without native RPC or waiting for the launch lock. A storage/audit failure cannot prevent native power-off, and its sanitized exception class is recorded. Bridge restart retains cleanup ownership but does not reconstruct permission for automatic continuation from missing events.

The host observer waits for lifecycle events rather than polling idle playback. Restarted or uncertain deliveries, and already received native starts awaiting coherent proof, get a finite 30-second reconciliation window, at most one observation per second; settled, paused and idle states do not create this polling loop. HTTP GET returns a published snapshot and nudges that worker without native RPC or the launch lock. Home Assistant uses the separate fixed `POST {"action":"status"}` request: it waits up to two seconds for an observation which began after that request, and returns that new proof in the same HTTP response. A timeout returns `unknown`, `progressing=false`, `error=observation_pending`; it cannot present the old playing snapshot as fresh. The wait holds neither the launch lock nor a native RPC transport. This fixes the observed false voice failure where GET returned a 6.9-second-old snapshot and HA retained it while its debounce delayed the next refresh. The REST sensor keeps its three-second HTTP timeout and sparse scan interval. Home Assistant refreshes on native state or title changes and explicit actions, with at most five delayed readbacks after a transition; position-only attribute updates do not trigger refreshes. Bounded startup reconciliation still reads progress until the source is proven. A sparse progress watchdog runs every 30 seconds only after a correlated native start of the exact owned, unpaused video. Two matching native playback-clock observations at least 30 seconds apart can prove a silent stall in the middle of a long recording; detection therefore normally takes 30–60 seconds rather than waiting for the advertised end. Each observation uses bounded read-only active-player, file and progress checks. Idle, paused, foreign playback and changed repeat/speed stop this watchdog. Native pause/resume and seek reset its evidence; resume rearms it with fresh ownership proof. Every timer carries its attempt, generation sequence and manual-control epoch, so an already queued cancelled timer cannot cross a later control boundary. The replacement also requires native speed 1 and repeat off immediately before Open. A pause/seek which cancels an owned replacement before Open retains the exact old lease and can resume its queue; a newer intent, Stop, changed file or uncertain Open cannot use that restoration. Native playback errors or a proven stall may move to another eligible source, at most twice per explicit session. Recovery never powers on a device or changes volume. Without an eligible source, playback ends with a truthful unavailable status.


A correlated native `started` event is retained before its first ownership read, so a transient read failure cannot consume the only callback. An uncertain pending Open may retain that evidence while its delivery generation is temporarily fenced; arming still requires the existing late promotion to commit the exact current generation and prove the owned file, repeat off and progress. Stop, replacement, cancellation, power fencing and process restart cannot restore that permission. Deferred evidence expires after 120 seconds; a later explicit status or resume event may nudge reconciliation within that age limit, but does not create a new native event or replay Open/SetRepeat. Fixed diagnostics distinguish deferred, ignored and armed outcomes and record the callback/catalog durations without media URLs, tokens or native response bodies.

## Maintained playback components

| Component | Version / revision | Purpose | License |
| --- | --- | --- | --- |
| Kodi | Debian `2:21.2+dfsg-4`, ARM64 | Native player | GPL-2.0-or-later |
| InputStream Adaptive | `21.5.25-Omega`, `ddc857b58094ea8542416b792a9abe6176320065` | DASH video and audio | GPL-2.0-or-later |
| Kodi addon SDK | `21.2-Omega`, `d1a1d48c3cb3722d39264ffdd8132f755ffecd27` | Native package ABI | GPL-2.0-or-later |
| SendToKodi | `0.10.3` | Pinned legacy builder/selector compatibility fixture in CI | MIT, copyright Tristan Teufel |
| yt-dlp | managed `2026.10.26` at initial deployment | Public YouTube extraction | Unlicense; bundled components retain their licenses |
| Deno | managed `v2.9.8` at initial deployment | YouTube JavaScript support | MIT |
| SmartTube for Kodi | `0.5.3`, `97520cdb1c37ad78a3c3346b867bfed68c12de2a` | Unchanged, checksum-pinned private provider/DASH modules for fireplace preparation | GPL-2.0-only |

Upstream: [Kodi](https://github.com/xbmc/xbmc), [InputStream Adaptive](https://github.com/xbmc/inputstream.adaptive), [SendToKodi](https://github.com/firsttris/plugin.video.sendtokodi), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [Deno](https://github.com/denoland/deno), [SmartTube](https://github.com/primez-x/plugin.video.smarttube).

The user-facing video catalog is the official `plugin.video.youtube`. The [phone pairing favourite](kodi-phone-casting.md#одна-команда-подключения-в-избранном) opens the internal helper as a Programs action. After the reviewed installation, disable the SmartTube and SendToKodi addon entries through Kodi APIs while retaining their source and userdata for rollback. Fireplace preparation imports the pinned SmartTube provider files directly; it does not require the SmartTube video catalog. The 2026-11-29 read-only installed-manifest audit found no reverse addon dependency on SendToKodi and no reference from the live hayoutube/host code or candidate runtime. Its retained CI fixture checks legacy builder compatibility.

## Prepared playback and cancellation

`ha_kodi_youtube_resolve.py` runs outside Kodi in a separately owned process group. It imports the unchanged, checksum-pinned SmartTube 0.5.3 metadata and DASH modules from their verified source buffers. The raw provider response must identify the requested video before parsing. The helper requires H264 video at 720/1080p plus non-DRC AAC and creates a private MPD. Each provider HTTP read has an eight-second timeout within the complete 45-second per-source preparation allowance. Timeout cleanup terminates and reaps the whole helper process group. The fireplace preparation path does not invoke yt-dlp or Deno. Kodi's tiny `plugin.video.hayoutube` adapter performs no extraction; it checks the current attempt generation immediately before resolving the already prepared stream.

InputStream Adaptive requires HTTP delivery of manifests. The existing host bridge serves only `GET /kodi/youtube/manifest?request_id=<attempt UUID>`, with its existing `X-HA-Host-Token` authentication. It verifies the current generation, fixed private path, size, and SHA256. There are no arbitrary filenames, upstream proxying, redirects, or new listeners. The host token appears only in ISA manifest headers; ordinary allowlisted YouTube headers appear only in media stream headers. The adapter rejects redirect/xlink manifests and media origins outside HTTPS Googlevideo.

The public voice request ID and private per-source attempt UUID have different purposes. Cancelling an attempt changes `~/.config/ha-host-actions/youtube/current-request.json`. The helper refuses late publication, the adapter refuses stale resolution, and the HTTP bridge refuses a stale MPD. The private descriptor and MPD live under `youtube/requests/<attempt UUID>/`; obsolete owned requests are bounded and cleaned without deleting the current generation, durable active/pending attempts, or unknown directories. Missing or unreadable selection history disables deletion, and protection is checked again immediately before removal.

Durable selection state is `~/.config/ha-host-actions/fireplace-selection.json`. It keeps the active, native-confirmed source separate from a pending preparing/prepared/opening candidate. The preparing record is durable before its generation becomes current. A crash before Open preserves the previous source and restores its manifest generation; a crash after Open requires fresh matching playback and progression before promotion when a valid repeat lease exists; an unleased pending candidate is fenced and stopped by exact identity. A definitively failed preparation also restores the previous generation. Explicit stop records durable cancellation and an intent sequence in the generation file; bridge close/restart does not invent a user stop. A newer start supersedes an older stop still waiting for the controller lock. Cancellation or an uncertain Open never revives an older attempt. If the same current uncertain attempt later has fresh, owned, exactly matching playback and progression, the monitor reconciles its generation, success receipt and history. It rechecks newer launch/stop intent and native identity after the durable write; explicit cancellation or foreign media prevents that reconciliation. Progress evidence must come from the same source, attempt and media identity, and final success publication rechecks stop intent after the durable history write. The existing `fireplace-owner.json` keeps prior repeat ownership for safe restoration. Selection state contains source IDs, timestamps, titles, and file hashes, not signed provider URLs. Provider URLs occur only in private, temporary playback files. Deleting selection or policy history defeats the recurrence guarantee; repair an unreadable file explicitly rather than silently resetting it.

YouTube URLs may expire, disappear, or be restricted. A short live check proves startup and progression; it does not promise uninterrupted playback for the full advertised 10/12-hour upload. Each new command prepares fresh URLs, and source availability is evaluated afresh. Two distinct reviewed local recordings are staged: «Камин в гостиной с ёлкой» (30 minutes) and «Зимний дом с панорамными окнами» (90 minutes). Their exact bytes, separate nonsynchronous licensed field audio, provenance and review limits are documented in [the dated media evidence](fireplace-media/2026-11-29/README.md). Their original YouTube audiovisual uploads remain disabled. Admission of these media does not authorize a catalog-only installation. Merge the approved-only, repeat-off core first; only then merge this catalog. During the coordinated release, install and activate that core before installing the reviewed catalog and the two final files, after their complete gates pass. Do not redownload YouTube videos as an assumed freely licensed fallback; these video prefixes are an owner-authorized private home cache, with no video redistribution permission asserted.

## Stored local assets and selection status

The three legacy files below reside in `/home/ultra/KodiLibrary/Ambience` and remain excluded from new selection. The two newly reviewed local recordings use the same final directory after the coordinated core-and-catalog release; inactive staging paths are never catalog entries. Fastily is rejected for picture/audio quality; Hotel is a short, sideways, obstructed shot. Fantastic has a clear picture, but sound quality has not been accepted. Keeping the existing files preserves attribution and current playback; it is not approval to select them. Exact bytes, source URLs, authors, and licenses are in the catalog; verify SHA256 before deployment.

| File | Attribution | License | SHA256 |
| --- | --- | --- | --- |
| `fireplace-fastily-1080p.webm` | FASTILY, [Fireplace 1 2021-02-14](https://commons.wikimedia.org/wiki/File:Fireplace_1_2021-02-14.webm) | CC BY-SA 4.0 | `248cc597abdf1e53e3d55ab998e1aadfff3c96f7c48ca2ce30362b74d5959267` |
| `fireplace-fantastic-1080p.webm` | free video library, [Fantastic fireplace](https://commons.wikimedia.org/wiki/File:Fantastic-fireplace-fire-chimney-hearth-_background_-_texture_-_motion_graphics_-_free_video_library.webm) | CC BY 3.0, using the explicit Commons license | `0d8094ccd902b986c16d453d7167664536b51978607a2c737e76f0220ce6bea5` |
| `fireplace-hotel-1080p.webm` | BrillLyle, [ABOedit2015-Video](https://commons.wikimedia.org/wiki/File:ABOedit2015-Video.webm) | CC0 1.0 | `484a6e8e11de5aa71fcd343a26602a833db330e57039366013d29d96bbe76466` |

The downloaded bytes are preserved without further editing or transcoding. The existing Fastily file is Wikimedia's published 1080p transcode; the two additions are the original uploaded files. Retain these attributions when copying the fallback assets. The two additional clips depict different scenes; cropped or alternate-resolution copies of one scene do not count as variety.

## Validation and deployment

`.github/workflows/kodi-inputstream-portable.yml` builds the pinned upstream native addon on GitHub's ARM64 runner, runs upstream tests, and verifies every packaged ELF against the observed Odroid runtime and Kodi API ranges. Artifacts include the ZIP, relative checksum, licenses, provenance, target baseline, ELF verification, and automatic private logs. Install only a successful matching artifact; system package/loader overrides are unnecessary.

`.github/workflows/kodi-fireplace.yml` runs the host regression suite and executes the actual fireplace YAML through Home Assistant 2026.9.3. Its contract fixture downloads immutable, checksum-verified SmartTube 0.5.3 modules and exercises the real provider parser and DASH builder through the resolver, authenticated reader, and Kodi adapter. A separate compatibility contract retains coverage of the pinned SendToKodi 0.10.3 builder and selector without requiring an enabled production addon. `.github/workflows/ha-regressions.yml` runs the unchanged `make test-regressions` gate; the local shipping command verifies successful native receipts for the maintained, fireplace and Ruff workflows and every required job, rejecting a dirty worktree/index or a changed commit. All three workflows run on pushed branches and applicable pull requests; only exact-commit push receipts satisfy the shipping helper. Complete unit/HA suites and builds run only in genuine CI. Bounded changed-file regression tests and static checks may run during editing; Runpod is not used for this work. Local PCs and household devices are used for editing, read-only diagnostics, deployment, and bounded live playback checks.

Production has unrelated local commits and active HA changes. Deploy only these fireplace files, addon files, and new media assets after backing up their exact prior contents. Install the fully tracked and reviewed entry point together with its complete sibling closure. The candidate preserves the audited live DNS overlay; deployment-time surgery of an unreviewed entry point is not part of this procedure. The integrated bridge imports `scripts/host/ha_host_fireplace.py`; any deployment of that bridge must install this sibling module in the same directory before restarting it. The module keeps the fireplace endpoints and bounded shutdown logic together while the bridge retains its outer authentication and audit boundary. A catalog or Evening-only deployment does not replace the running bridge or imply that this module has been installed. Reload the changed HA rest command, REST sensor, and script through supported services. Read projector/Kodi state before live checks; preserve human playback and restore only devices/volume changed by the check.

### Deployment closure

A deployment needs the exact entry point and complete dependency closure: `ha-host-actions.py`, `ha_host_fireplace.py`, `ha_host_dnsmasq.py`, `ha_host_audit.py`, `ha_host_media.py`, `ha_kodi_fireplace.py`, `ha_kodi_fireplace_rotation.py`, `ha_kodi_fireplace_events.py`, `ha_kodi_fireplace_policy.py`, `ha_kodi_fireplace_readiness.py`, `ha_kodi_youtube_resolve.py`, `ha_kodi_youtube_manifest.py`, `kodi_fireplaces.json`, plus the HA package and Kodi service-addon files. The per-candidate deployment manifest records every target, prior live SHA256, and reviewed candidate SHA256. An admitted-media data layer is validated separately and must not be overwritten with an older catalog. Install `scripts/host/kodi/service.ha.fireplace/` as the corresponding service addon alongside the existing playback adapter. The new service activates at the next permitted Kodi start; copying files alone is not evidence that callbacks are active. Preserve the audited live preimage and install the exact reviewed combined bridge bytes; do not reconstruct helper bindings during deployment. Apply the HA package through supported reloads and confirm its actual Yandex exposure. Native playback proof is a separate safe-time check, not a consequence of CI or matching hashes.

### Admission while another operation is pending

Preflight never waits for the controller's launch/native-observation lock. When
that lock is held, it returns a correlated `available: false`, `error: busy`
receipt without resolving a source, performing native RPC, or creating a power
intent. HA reports that preparation is still pending and stops before power.
When the lock is free, preflight explicitly uses manual eligibility, independent
of an automatic request which has been admitted but has not acquired the lock.
Start still rechecks every source and ownership guard. This is a bounded busy
contract; an explicit command does not silently take over an admitted launch.

## Manual rotation and automatic continuation

An explicit Start redraws the shared weighted order; Next consumes its next
eligible recording. With two approved recordings, three consecutive manual
commands may choose A, B, A. The same `content_id` is never an immediate
substitute under another upload or cache filename. Favorites receive twice the
normal probability weight at the next draw; they cannot displace other eligible
recordings from that cycle. Excluded recordings remain excluded until explicitly
returned to the normal list.


Automatic EOF continuation and recovery retain a 3600-second per-recording
cooldown across restarts. This playback history is separate from the stricter
content-admission rule: short internal audio or video loops require the documented
explicit owner selection to become eligible. A generic Start or Next command
does not grant that selection. A failed native dispatch also prevents retrying an alias
of that same recording within the current request.


### Shared media admission

The controller publishes `delivery_identities()` without waiting for source resolution.
Each durable active/opening record includes its real `request_id` and a stable
`intent_id`: an explicit start/next creates the intent, while its automatic EOF or
recovery children retain it. Only a correlated native EOF publishes `phase: ended`
during idle repeat settlement. An empty player list does not grant that authority.

`preparation_identity()` captures a pending admission; `cancel_preparation(expected)`
fences exactly that preparation durably without stopping active playback. A stale
identity cannot cancel a newer request. The HTTP adapter's `bind_media_rpc(dispatch)`
must run before controller construction; owned operations then pass through the shared
media arbiter, while `rpc()` remains the raw bounded transport to avoid recursion.

### Repeated native AV-start callbacks

Kodi can report AV start again while refining the stream duration. The event
listener compares the captured attempt and exact file hash, not duration, and
retains that capture after the host clears its initial-start flag. The generation
and current file must still match. A newly started listener cannot adopt an
already armed receipt, and a changed file or cancelled generation revokes the old
capture. This preserves natural EOF continuation without granting ownership from
player absence or stale state.

With another eligible recording available, a manual command always chooses
different footage from the previous selection, including after a stop, bridge
restart or pause longer than an hour. Favorite weighting and cache aliases cannot
override that choice. If only the previous recording remains eligible, the
existing one-hour replay boundary still applies. The manual A–B–A cycle remains
available without an artificial hour-long refusal.

### Observation and shutdown boundaries

A transient progress-read failure is a missing sample, not permission to disable
natural-EOF continuation. The active-only watchdog retries after its normal
interval, discarding the incomplete stall sample. A native resume with a
transient follow-up read also remains eligible for a later exact-file check.
A failed manual replacement keeps its correlated error receipt, while the
unchanged owned recording retains its watchdog.

A controller-issued Stop of a stalled intermediate attempt is recognized only
for that exact dispatch identity and intent. Its native callback does not cancel
the next eligible fallback. Aliases of already dispatched footage do not shorten
the last independent recording's progress allowance; an alias may still serve
as a fallback when preparation failed before dispatch.

Preference commands return `busy` promptly during a launch instead of applying
to a recording that replaced the one the user was looking at. An idle power-off
keeps the idle receipt. An active power-off first fences locally, then settles
ownership only from the matching confirmed Kodi shutdown result. A newer human
intent invalidates an older shutdown completion; no media RPC is performed by
this local settlement. Favorite, normal and exclude remain explicit per-recording preferences.


### Local file verification receipts

Approved local files keep their expected SHA256 in the reviewed catalog. The
controller hashes the complete file on a cache miss, with the existing preparation
deadline and cancellation checks. It records successful verification privately in
`fireplace-media-cache.json`, bounded to 64 entries and 64 KiB. Reuse requires the
same expected digest, device, inode, byte count, nanosecond modification time and
nanosecond change time. A missing, unreadable, oversized, symlinked or nonprivate
receipt causes another full verification. This receipt cannot admit a catalog
candidate or substitute for media provenance review.

The resolver checks the open descriptor and final path after hashing; the launch
checks the path identity again immediately before `Player.Open`. Replacement or
mutation requires new verification and cannot use the previous attestation.
Cancelled, expired or partial reads never create a successful receipt. The private
atomic cache survives a bridge restart, while history, preferences and ownership
remain separate. A coordinated install may warm this cache by calling the same
reviewed verifier on the actual installed bytes before starting the bridge; a
record copied from an earlier deployment digest is not a valid warm-up.

During native startup, a transient properties-read exception after the repeat
command's acknowledgement retries the complete read-only player/item/properties
snapshot in the remaining native budget. It does not repeat `Player.Open` or
`Player.SetRepeat`. Foreign playback, native stop, cancellation and definite
malformed state retain their existing terminal guards.

## Phone-enabled host dependency closure

The standalone fireplace file list above is not the installation list for the
phone-enabled host entry. That entry eagerly loads its verified bundle even
when phone discovery is disabled. Use the exact artifact's scoped runtime plan
and the canonical HOST_MODULES in scripts/ci/phone_runtime_artifact.py,
including ha_host_bundle.py, ha_host_http.py, the phone/AirPlay coordinator
and backend modules, ha_kodi_fireplace_events.py, and the adjacent pinned
websocket wheel. Preserve every separately reviewed core/catalog destination
with its declared preimage; never install just the old standalone list beside
the phone-enabled entry. The packaged isolated entry checks validate this
complete closure before the artifact is published.


### Explicitly selected recordings

On 2026-12-06 the owner explicitly asked to include all three recordings previously
supplied by Lena. They are now regular, selectable catalog sources with a separate
`selection.basis: user_selected` decision and its request date. The historical
media assessments are preserved separately and have not become `approved`:

| Recording | Preserved assessment |
| --- | --- |
| [WEwmnDa2s9k](https://www.youtube.com/watch?v=WEwmnDa2s9k) | The available sample confirmed an 82.15-second video repeat. |
| [q87NJ-696WM](https://www.youtube.com/watch?v=q87NJ-696WM) | The creator disclosed altered/generated sounds or visuals; which track is synthetic has not been established. |
| [nHLrPFCkhN4](https://www.youtube.com/watch?v=nHLrPFCkhN4) | Only a 228-second prefix was analyzed; complete-recording authenticity and recurrence remain unverified. |

This explicit choice has the same multiplier 2 as a favorite in the shared
weighted permutation. Each currently eligible recording occupies one position
in a cycle before a new cycle is drawn. Ordinary `normal`, `favorite`
and `exclude` preferences still apply; `normal` restores multiplier 1. The
priority applies to every alias of that footage, so an available verified local
cache still precedes its online alias. Adjacent-footage exclusion, one-hour
automatic cooldowns and native repeat-off remain in force.


Newly discovered videos cannot obtain this choice from metadata, their title or
the absence of an AI label. They still require independent media verification or
an explicit owner selection. The current request changes playback selection for
these three exact references; it does not change the recorded quality evidence
or assert that their original tracks satisfy the strict continuous-recording
criteria. The durable playback attempt and public playback proof expose `selection_basis`
and the bounded `verification_status` (`approved`, `candidate`, `rejected` or
`unknown`). Home Assistant retains both as sensor attributes; its visible action
descriptions promise an available recording without claiming that an explicit
owner choice passed the independent media review. Operational playback success
therefore remains distinct from content verification.

A [bounded metadata and manifest check](fireplace-media/2026-12-06/youtube-reference-metadata.json)
used the installed, pinned SmartTube resolver in an isolated temporary home.
All three exact IDs prepared 1920×1080 streams, and their reported durations
matched the catalog (42,897, 7,776 and 3,154 seconds). The former live reference is
now archived (`is_live: false`). This check did not alter native playback or the
live request generation; its temporary manifests were removed. It proves only
current preparation availability, not full-recording quality or continuous
native playback.
