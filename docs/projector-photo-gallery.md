# Projector family photo gallery

Launch `script.family_photos_projector` (Фотографии на проекторе). Next, previous,
and stop use `script.projector_gallery_next`, `script.projector_gallery_previous`,
and `script.projector_gallery_stop`. Stop also cancels pending launch; bounded preparation may finish without
starting devices. An already dispatched Open is reconciled after its reply and
only the cancelled session is stopped. Kodi 21.2 acknowledges a slideshow before
its GUI queue executes it. A private durable dispatch receipt therefore survives
HA/host restarts and is not cleared by an inactive player alone. For a Kodi reply, only an HTTP-200,
exactly correlated JSON-RPC 2.0 core rejection (-32700, -32600, -32601, -32602)
proves that Player.Open was not dispatched; generic execution errors, malformed
responses and transport failures retain the receipt. Kodi 21.2's
[Player.Open implementation](https://github.com/xbmc/xbmc/blob/21.2-Omega/xbmc/interfaces/json-rpc/PlayerOperations.cpp)
returns validation errors before posting playback; the [JSON-RPC dispatcher](https://github.com/xbmc/xbmc/blob/21.2-Omega/xbmc/interfaces/json-rpc/JSONRPC.cpp) rejects invalid requests before calling that handler. Our transport requires
its exact `ha-host-actions` request ID; an uncorrelated parse error stays unknown.
A local deadline exhausted before the transport call is also proven unsent: an
Open receipt is settled and a Stop restores its prior receipt. Exceptions after
entering the transport retain uncertainty. Confirmed launch rejection produces a
persistent explanation unless the user has already cancelled or replaced that request. Cancelled pending
Opens are reconciled periodically until their exact slideshow appears and is
stopped, or Kodi process absence is positively confirmed. No polling runs without
an unfinished cancellation. Unsettled dispatches retain their cache and block a
new video Open; a confirmed Kodi shutdown resolves an otherwise unknown outcome.
A Stop is also recorded before transmission. A successful synchronous picture Stop
acknowledgement settles its receipt; a video Stop also requires observed departure.
A lost Stop response is not retried or settled by natural playback disappearance:
its delayed delivery could still affect a replacement. Confirmed Kodi process
absence is the recovery boundary for that unknown delivery.
A short host admission records each new gallery request before it enters the
launch queue. Under the shared media lock it reads HA's current published request
and rejects an older request before changing the gallery epoch. Reversed HTTP
arrival or a late reply after Stop cannot replace the latest accepted request. A newer accepted gallery or video request fences older preparation;
late preparation cannot silently restore the earlier mode.
The existing paired projector/Kodi start action handles power. Manual power-off
cancels pending playback. The final host actor checks the exact captured power
revision and settled ON state again after obtaining shared media authority. Stop does not undo a power-on already sent; use the
existing projector power control to switch the room off. Launch writes intent immediately; a serialized worker skips superseded or
cancelled queued requests. The public wrapper and worker both admit at most ten
concurrent requests, so excess clicks cannot replace accepted intent. Empty
selections notify before power-on.

## Original capture boundary

Only original EXIF DateTimeOriginal from 2025-10-15 00:00 Europe/Belgrade
(2025-10-14 22:00 UTC) is admitted. Import, file modification and catalog fallback
dates are never authoritative. Every search page applies the cutoff and every
candidate must independently pass original-file EXIF verification. Undated,
older, future, hidden, archived and trashed files are omitted. Apple and DJI
date spellings work; absent OffsetTimeOriginal means Belgrade wall time.
Only the primary JPEG APP1 Exif directory is authoritative. Thumbnail TIFF blocks are ignored; non-JPEG formats and EXIF beyond the first 1 MiB are omitted.

## Private configuration and cache

Host bridge POST /kodi/photo-gallery accepts admission, preparation, observation and scoped picture actors with the existing host token and a correlated request ID. Open additionally requires the exact opaque HA power revision; other operations do not authorize power. Playback paths come only from the verified server manifest. The endpoint cannot power devices, start Kodi or change the cutoff. Install photo-gallery.json mode 0600 in ~/.config/ha-host-actions with
sources: [{url, api_key}], one per owner, at most two. URLs must use a numeric
IP address; source resolution never invokes DNS. Dedicated Immich keys need
asset.read, asset.view and asset.download. Secrets never reach Kodi or frontend.
The existing Immich Kiosk and its album remain independent.

Preparation considers at most 10 pages of 200 candidates per owner, returns up
to 60 randomized verified JPEG previews, and allows 75 seconds with 6-second
network timeouts. Original prefixes are capped at 1 MiB, previews at 4 MiB,
and the private cache at 128 MiB. Prepared generations have a ten-minute lease covering physical startup and confirmation. Expired owned generations are removed only after actual process absence or native playback observation; active or uncertain playback is preserved. Empty sources never reuse old cache.
Directories use 0700; files use 0600. Status checks Kodi's actual picture path
against the exact immutable session manifest before next/previous/stop.


The gallery controls picture player 2 only; existing guinea pigs, fireplace and
TV actions use video player 1. It fences its own pending requests and checks the
exact current picture before a control command. Kodi's standard
[Player.Stop API](https://kodi.wiki/view/JSON-RPC_API/v13#Player.Stop) accepts only
playerid, without an expected item or compare-and-swap condition. A completely
independent Kodi picture takeover between the observation and command cannot be
excluded atomically. The host media-intent coordinator retains video ownership and provides the shared
actor boundary for explicit video admission and gallery mutations. Gallery
admission fences older video preparation, and new video intent invalidates older
prepared galleries. Accepted gallery/native preparation retains an existing
delivered video owner and its controls until an actual prepared handoff; failure
to prepare photographs does not disable the current fireplace or cast session. Before a physical switch, unresolved managed Open deliveries
must settle; cancellation alone is not proof that Kodi has executed its queue.
The existing local-file, guinea-pig playlist and episode launchers retain one
accepted video lease across lookup, preparation and power waits. Their final
native action checks that same lease and the current power intent. No other
managed picture producer exists in the current household configuration.

## Deployment and verification

The production bridge and Kodi both run on the ODROID under user `ultra`, as
confirmed from their systemd units. Immich is the separate photo-service host.
The private local directory requires a shared filesystem and UID between bridge
and Kodi; a remote Kodi host is not supported by this local-path deployment.

The shared coordinator is required for the gallery and the updated local-file,
guinea-pig and episode launchers. Before updating those caller packages, verify
that `~/.config/ha-host-actions` is owned by the service user with mode 0700,
`ha-token` is a private mode-0600 HA credential for that same user, and the verified
websocket runtime dependency is installed through the existing host bundle.
A missing credential or dependency deliberately rejects admission; there is no
raw Kodi fallback. This household has the enabled casting configuration, so the
existing `/kodi/cast/capabilities` readiness response is a supported non-acting
check. Inspect its delivery summary as well; do not clear unresolved journals to
make a readiness check pass.

Install the gallery and native-video sibling modules together with the scoped
coordinator, bridge, fireplace and host-entrypoint changes, preserving other live
edits. Publish the entrypoint after its dependencies, then restart
ha-host-actions.service. Install the gallery package and the changed existing
caller packages. Update only the preimage-checked guinea-pig block in scripts.yaml;
preserve every other live script. Check configuration and use supported reload
services without HA restart.
Add UI actions beside fireplace/guinea pigs via Lovelace API. Preserve the existing
Yandex inclusion list through its supported options flow; YAML names alone do
not expose new scripts. The gallery entity explicitly maps Yandex turn_off to
its cancellation/stop script; it must not inherit the script domain's on-only
default. Preparation and manifest inspection can verify
real photographs without lighting the room. The HTTP verification uses a uniquely
named HA request helper, runs begin and prepare as the real service user, then
restores only its unchanged helper value; it never calls Open or power services. Actual Kodi Player.Open validation
requires a visible projector run and must be reported separately.

Targeted host selection and HA script regressions run in the existing Kodi CI.
