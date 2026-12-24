# Official Kodi YouTube repair

Tracking: [YouTube and the projector, issue 69](https://github.com/alex-mextner/ha-configs-rs-bg-spomenik/issues/69).

This repair keeps the existing official YouTube 7.4.4 installation and its account.
It changes seven Python archive members to repair Android VR DASH media that stop
around the first minute, malformed recommendation metadata, and personal browsing
when the existing account has no personal Data API key. The specialized follow-up
preserves the existing playback and personal-playlist repairs, adding typed
Shorts/Live metadata, bounded pagination and partial-cache merging. Default video
search now uses the existing TV client when no personal key is configured.
Authentication
uses the saved account without replacement credentials.

## Playback and personal lists

The observed freeze involved Android VR client 28, audio itag 140 and repeated
HTTP 403 responses near 60.5 seconds. The [upstream repair, PR 1482](https://github.com/anxdpanic/plugin.video.youtube/pull/1482)
adds `'_use_adaptive': False` to that client profile. The normal DASH builder then
keeps usable media from other clients. Android VR authentication, Oculus identity,
request order and watch-history selection remain intact. Progressive and HLS
paths remain available; this flag does not disable all Android VR media.

The 7.4.4 fallback also used adaptive formats as individual audio streams after
DASH selection failed. That path now honors the same client eligibility flag.
When only Android VR authenticates, a supplied HLS manifest or progressive MP4
can still be selected. If neither exists, the addon reports `No streams found`
instead of silently selecting the excluded VR audio. This does not promise that
every restricted video is playable: available formats and account permission
still depend on YouTube.

The second defect is in `json_traverse`: the first-match branch (`slice`, then
`None`) falls through into collection mode when no entry matches. A missing
channel becomes `[None, ...]`, breaking duplicate grouping and Kodi ListItem
properties. Returning the caller's default after that exhausted branch preserves
the video with absent channel metadata. Collection mode, bounded collection and
successful scalar matches keep their existing behavior. This covers the missing
API key and failed API enrichment paths described in [upstream issue 1500](https://github.com/anxdpanic/plugin.video.youtube/issues/1500).

The ordinary unfiltered subscription feed now uses authenticated TV browse when
no personal Data API key is configured. It accepts both the older shelf response
and the newer secondary-navigation wrapper, retaining the extracted server
continuation and both browse fillers. The selected tab takes precedence over
inactive content. Its selector has a stable representation so function-cache keys
do not depend on a process address. Only the data source changes: the normal
first-page Shorts/Live folders, hide-folder preferences and item filtering remain.
The default recommendations entry still requests `FEwhat_to_watch`.
The existing RSS route remains selected for configured API keys, signed-out
bookmarks and filtered feeds. It does not switch keys or clients in response to an
API quota error. Filtered subscriptions can still require a Data API channel list
unless usable cached subscriptions or local bookmarks exist. For a signed-in
account without that key, the unfiltered Shorts and Live folders now filter the
same authenticated `FEsubscriptions` page by explicit reel endpoints and
LIVE/UPCOMING overlay styles. They do not invent separate browse endpoints.

On 29 November, the installed official profile retained refresh tokens and remote
history/Watch later identifiers. Personal API credentials were empty. The repair
therefore must keep the addon functional through its existing missing-key fallback;
it does not create a Google project or request a replacement login.

## Personal playlist resources

Native Kodi browsing exposed a separate `ResourceManager` routing defect after
the original three-member repair. Without a personal Data API key, it bypassed
`YouTubeDataClient.get_playlist_items`: history used `VLHL` instead of the existing
`FEhistory` handler, and Watch later/liked/private playlists omitted the existing
login. The personal playlist library also attempted Data API channel resolution
before it could return any playlist. A lone **Go back** item is not a successful
personal section.

The fourth member keeps virtual `HL`, `WL` and `LL` lists on their existing
upstream handler, including authentication and extracted continuation tokens.
Ordinary playlist fallback uses the available account login; public playlists
remain readable when signed out. For the signed-in `mine` library without a
personal API key, it uses the already existing authenticated
`FEplaylist_aggregation` route and `tv_grid` parser. This is the account's playlist
library, including saved playlists. Unavailable related-channel metadata is
skipped before the real library request; the configured Data API route and other
channels retain their previous behavior. No new endpoint, OAuth scope, key,
account, or network write is introduced.

The new tests ran against both pristine 7.4.4 and the released three-member repair
in [run 46244014227](https://github.com/alex-mextner/ha-configs-rs-bg-spomenik/actions/runs/46244014227),
commit `4a0b4ddc9b67020e6b5a07d4fe6db585283896eb`. Both archives produced the same
eight named behavioral failures and four passing controls, with no fixture errors.
The follow-up adds signed-out library and other-channel controls. Its expanded
fifteen-case suite requires nine named pristine failures and six passing controls,
then all fifteen cases must pass against the candidate. Package-style discovery
also runs without archive fixtures; it must skip the optional contracts cleanly.
The discovery regression failed with `ModuleNotFoundError` in
[run 46246934665](https://github.com/alex-mextner/ha-configs-rs-bg-spomenik/actions/runs/46246934665)
before the sibling-fixture import was corrected.

These personal-resource tests execute `ResourceManager` and the upstream data
client. They do not execute the complete provider/v3/Kodi listing path. Synthetic
continuation fixtures establish extracted-token forwarding and authentication;
real response layouts, rendered personal items and continuation still require
post-install native Kodi acceptance. An empty page or a lone **Go back** does not
satisfy that acceptance.

## Upstream choice

The latest stable [upstream release](https://github.com/anxdpanic/plugin.video.youtube/releases)
remains 7.4.4. The official 8.0.0-beta5 prerelease was published on 28 November 2026
and replaces the addon with a TV-based implementation. Its account storage is
`accounts.json`; the v7 migration currently covers playback settings, not
`access_manager.json`. A direct upgrade would not preserve the visible current
login. Keep this narrow 7.4.4 repair until an account-preserving upgrade has been
verified.

The installed [SmartTube for Kodi](https://github.com/primez-x/plugin.video.smarttube)
0.5.3 explicitly has no Google sign-in or account synchronization. Its subscriptions,
history, Watch later and saved playlists are stored on the device. Personal account acceptance belongs to
`plugin.video.youtube`; a working SmartTube or Home YouTube Playback route does
not establish it.

## Exact source and license

| Item | SHA-256 |
| --- | --- |
| Original official 7.4.4 ZIP | `2baa7f389816e961f2a509f639c5788ea1a8f9ce95bcd551916bb34df82e2da3` |
| Original request_client.py | `816df34a46408456e4f3e95a24c6f4d8c3d267dfd737dfba9a2a3194c42aec0e` |
| Repaired request_client.py | `37cde90c2e01c629d1c20809f17110fba5ef8c19d0d1aa6b7236a645f52b30da` |
| Original yt_specials.py | `b98a3622b79c469918c18d249e0c51842b07913389cf5f790991c29749569e56` |
| Repaired yt_specials.py | `822d9db3eaf8e3327609fa5892014bc9b12db037b2fa35cbe6f8dc46fbe4dd8b` |
| Original player_client.py | `29c5a3585b61f10870c98c71043c79ed8e288d769749340c82875f40961c97ac` |
| Repaired player_client.py | `743874861e3df26094fcc3f077f6fbd860237f84dec10aa7d627213a88425077` |
| Original resource_manager.py | `e8c2bd0c5e573f35c24db5f3a022d5c232302fcf6e1ce12c6fd62bf334b04e90` |
| Repaired resource_manager.py | `0d1f74cdfd7ed4e4d39aa782e7cb3ac7325ef51365fca17ed0088e674bbb922d` |
| Original data_client.py | `afc4fb046bfb65a3a78241ed0449756ef273ec6d0f7b56d26df32b8e08b5a127` |
| Repaired data_client.py | `d658a04acfa1e881b192e7a3174ca4222cf25f4022fb4c0ededfa8c25ffc8a19` |
| Original utils.py | `3ca9d11556340828be10582056fe62afb0ff87bc4b354a14ddcfc1e1e9269259` |
| Repaired utils.py | `7c9bde60f65ee8b13ed947c770cf93b274ba668fc09b9d7ef1564a9359b2f96a` |
| Original provider.py | `7cc8c4c161cde7d5abfc2d2fef440e784c1b51635f9e64739feaa779035e958a` |
| Repaired provider.py | `97e89428aeb5843ffe9cfd5833162594c710f23a3fcb70cb4412674743382cfe` |

The only changed members are `youtube/client/request_client.py`,
`youtube/client/player_client.py`, `youtube/client/data_client.py`,
`youtube/helper/yt_specials.py`, `youtube/helper/resource_manager.py`,
`youtube/helper/utils.py` and `youtube/provider.py`, relative to
`plugin.video.youtube/resources/lib/youtube_plugin/`. Each includes a dated local
modification notice. Existing
copyright statements, GPL-2.0-only license text, addon identity, version, settings
and every other member remain byte-identical. The repository carries the builder
and tests, not a vendored copy of third-party source. The builder rejects unknown
release and source checksums, writes the ZIP privately and publishes it atomically
without replacing an existing artifact. Failed writes leave no partial ZIP.

The upstream Android VR change is pinned to commit
`3d9cd07dcb7e476362adc8fcfb7aa585fbd3d9ec`. PR 1482 is now closed without merging;
its old CI state and author's offline report are not acceptance of our artifact.
ZIP compression can vary across Python/zlib builds, so the actual ZIP digest is
recorded in each successful CI receipt in addition to the fixed member digest.

## CI contract

`kodi-youtube-official-repair.yml` downloads the bounded official release in a
GitHub hosted runner, builds the candidate and executes hash-pinned upstream
methods against both archives. Its gate is the tracked
`scripts/host/verify_youtube_official_repair.py` from the same checked-out head as
the tests and builder, including on pull requests. It requires:

- Adaptive baseline: exactly five named failures out of ten tests, no errors or skips.
- Recommendation baseline: exactly five named failures out of seven tests, no errors or skips.
- Subscription baseline: exactly eight named failures out of thirteen tests, no errors or skips.
- Personal-resource baseline: exactly nine named failures out of fifteen tests, no errors or skips.
- Specialized baseline: exactly twenty named failures out of twenty-five tests, no errors or skips.
- Search baseline: exactly eight named failures out of fourteen tests, no errors or skips.
- Candidate: all eighty-four tests pass; the original forty-five execute before specialized and search cases.
- Identical archive membership; only the seven declared source members differ; GPL bytes match.
- Failed publication leaves no archive; a racing publisher cannot overwrite an existing archive.
- An altered upstream ZIP and each of the seven altered source preimages are rejected.
- Every Python member in the repaired archive compiles successfully.

The adaptive cases execute the real client builder, request ordering, stream
processing and history selection. The recommendation cases execute the real
traversal, browse producer, API fallback, duplicate grouping and ListItem producer.
The subscription cases execute the real UI entrypoint and browse producer,
including real first-page folders, extracted next-page tokens in both layouts,
continuation responses, default recommendations and the preserved RSS branches.
The dedicated workflow supplies every archive explicitly; unrelated test discovery
skips these suites without downloading or building anything. The artifact gate
rejects every skipped contract test. Fixtures replace
network traffic, Kodi capabilities and storage boundaries. They
do not prove live Google account access, CDN range availability or actual playback.

The tests-first recommendation baseline was reproduced in
[run 46214222995](https://github.com/alex-mextner/ha-configs-rs-bg-spomenik/actions/runs/46214222995)
on commit `e2ac7869a796b45f15f5dbfeaab5c347b1b5b0a7` before implementing the return.
The subscription route baseline was independently reproduced in
[run 46215343258](https://github.com/alex-mextner/ha-configs-rs-bg-spomenik/actions/runs/46215343258)
on commit `d10c68efacf66daaf80c6920e21dda941a1ecd24` before changing the helper.
The additional VR-only fallback defect was reproduced against the prior repair in
[run 46225234383](https://github.com/alex-mextner/ha-configs-rs-bg-spomenik/actions/runs/46225234383)
on commit `1018f56222377f9662150a568bd4f4d2d75ecac9`: ten cases ran, and the
progressive-only and no-fallback cases both selected unwanted VR audio. HLS and
saved authentication/history contracts passed. The added player guard closes
those two failures.

All third-party workflow actions are pinned to commit SHAs. The artifact workflow
publishes the candidate ZIP, provenance and `native-contract-receipt.json` only
after the complete contract succeeds. The latter recomputes the ZIP digest and
both before/after member maps from the archives that were actually tested, then
compares them with constants from the checked-out reviewed source. It also records
the actual workflow ref/SHA and the checked-out gate script digest, so the
merge-ref workflow and tested source are distinguishable.

## Installation and rollback

The installer must receive the reviewed source commit and a successful dedicated
artifact run for that exact commit. Treat the downloaded receipt as a consistency
record; independently verify provenance through the native GitHub API:

1. Read `repos/alex-mextner/ha-configs-rs-bg-spomenik/actions/runs/<run-id>` and the
   requested attempt. Require `conclusion=success`, matching run ID/attempt and
   `head_sha` equal to the reviewed source commit. Both `repository.full_name`
   and `head_repository.full_name` must identify this repository. Accept only
   `push`, `workflow_dispatch`, or a same-repository `pull_request`; verify the
   PR head SHA/repository as well for that event. Reject fork artifacts.
2. Verify the run's workflow ID/path resolves to
   `.github/workflows/kodi-youtube-official-repair.yml`. Read that run's artifact
   listing, select the unexpired `kodi-youtube-official-repair-<reviewed-head>`
   artifact and download it by its native API artifact ID. Record the artifact
   ID and outer ZIP SHA-256; compare it to the API digest when supplied.
3. Match the receipt's repository, event, head, run ID/attempt and all named
   baseline/candidate results to that independent run. Compute the inner addon
   ZIP digest locally. Compare both receipt maps and the actual source-member
   digests to `BEFORE_MEMBER_SHA256S` / `AFTER_MEMBER_SHA256S` loaded from the
   reviewed commit, including its adjacent specialized and search patch modules,
   not constants claimed only by the downloaded artifact.
4. Compare complete archive membership and every member against the independently
   checksum-verified upstream ZIP. Exactly the seven allowlisted members may
   differ; every other file, including all licenses, must match byte for byte.

A green unrelated workflow, earlier artifact or unverified ZIP is insufficient.
Pull-request runs explicitly check out the source head, and the artifact name
uses that same head rather than the synthetic merge commit.
During the coordinated media window, verify Kodi is inactive and the installed
addon is 7.4.4. For a pristine installation, require all seven exact original member
digests. For an already released repair, require its independently reviewed full
member map, including the still-original `data_client.py` and `utils.py`; never
accept an arbitrary mixture of known digests. Replace only members that differ
from the verified candidate. Require regular files at the expected paths and
owners. Back up every file that will change privately, then replace it atomically
while preserving ownership and mode. If any replacement fails, restore this
operation's originals before Kodi can start. Read back all seven repaired member
digests.
Leave `settings.xml`, `api_keys.json` and `access_manager.json` unchanged. An
unexpected preimage stops the installation and requires inspection.

Rollback restores only this operation's saved sources while Kodi is inactive and
all installed members still match this repair. Preserve an unrelated subsequent addon update.
Kodi starts later through its normal coordinated route.

## Native acceptance

First use the existing account's normal token refresh and read-only browse routes
to confirm Home/recommendations, subscriptions, playlists, history and Watch later
return the intended sections. Record counts and outcomes, not tokens or private
response contents. An expired access token alone is not a reason to sign out or
ask the user to log in again.

Playback acceptance must use the official
`plugin://plugin.video.youtube/play/?video_id=<public-id>` route. Record the repaired
member digest, actual local addon proxy/MPD source and a bounded new log interval.
Capture advancing native time continuously for at least 180 seconds, video/audio
metadata, unmuted state and the output route. Capture actual video frames at
separated points and verify that the pictured video advances. This spans the
observed 60.5-second failure; it does not establish playback for every video or
indefinite playback. Check the interval for HTTP 403,
adaptive download exhaustion and stalls. A title alone, a working fireplace through
SmartTube, or a running audio device cannot establish official-addon playback or
that a person heard the speakers. No playback, service restart or volume action is
part of the overnight package preparation.

The first released three-member repair has a partial native result from
29 November: one official-plugin public-video launch produced 76.664 seconds of
advancing time, H264 video, two-channel AAC audio and an unchanged unmuted output.
The selected media used DASH. That bounded observation is evidence beyond the
original freeze point, but it did not complete the required 180 seconds or the
comparison of separated actual frames. The full acceptance remains outstanding
until those observations are recorded after the final source installation.

## Specialized subscriptions

The twenty-five-test contract covers explicit reel identifiers, LIVE/UPCOMING
overlays, selected-tab scope, metadata consumers, opaque continuation links, the
ordinary feed boundary and mixed cached/fresh partial metadata. The subscriptions
contract separately protects the recommendation boundary.

The tests-only commit `8fa5c26e2934624e97e3bc28a72bd09e0e84d9a9` ran in hosted
[CI 46259284829](https://github.com/alex-mextner/ha-configs-rs-bg-spomenik/actions/runs/46259284829)
before these runtime changes. The existing forty-five candidate cases passed.
Pristine upstream produced twenty named specialized failures; the released
four-member candidate produced nineteen. Both had zero errors and zero skips.
The remaining candidate control verifies the ordinary feed excludes reels.
The verifier retains the exact pristine failure set and requires every candidate
case to pass before publishing an artifact.

The new browse paths opt into reel IDs and typed live metadata only for these
specialized folders. Ordinary subscriptions and recommendations retain their
watch-only maps. Selected tabs are chosen across navigation sections before any
unmarked fallback tab. Channel IDs retain the upstream string-or-absent contract.

Each specialized UI page fetches one server page. It filters a copy of the cached
response and removes filler callbacks so the generic renderer cannot scan more
pages implicitly. A real server cursor produces a native **Next page** entry
even if filtering leaves no videos. Hidden, exhausted and repeated cursors do not
produce that entry. The query and section parameters are retained; visitor and
click-tracking values are updated from the server response when present. The
native jump menu is disabled for opaque server tokens.

Fresh browse items also merge into a partially populated data cache. Missing
videos are retained, explicit `False` and new broadcast flags replace stale
partial values, and missing snippet fields preserve existing metadata. In the
forced-cache path, an untyped fresh row clears a cached live/upcoming flag, so
ordinary feeds return to their existing VOD behavior. Fresh absent-valued keys are
retained when there is no cached value to preserve. Complete Data API cache rows
remain authoritative. Incoming dictionaries are not modified,
and the merged partial values are cached together. This does not clear the cache
or change the account profile.

The metadata consumer uses explicit reel identity on partial browse items instead
of inferring it from duration. Partial live/upcoming metadata survives missing
start-time details; ordinary partial items remain VOD. Full Data API and existing
untyped RSS classification stay on their prior paths.

These fixtures do not establish live Kodi acceptance. The observed personal
response contained two UPCOMING tiles, fifteen reels and twenty-seven ordinary
tiles; active LIVE is additionally covered by a schema fixture. After installation,
verify the native Shorts and Live folders, real continuation and preserved user
filters with the current account. A filtered empty page with a cursor is not proof
that the account has no matching subscriptions.


## Default video search

The fourteen-test search contract exercises the existing public search methods,
the real v3 response pagination and native next-page item. Its fixtures use the
observed TV lockupViewModel layout for the first page and continuation. They
contain invented values only. Playback identity comes from the selected onTap
watch/reel command; menu identities and unrelated renderer data are excluded.
Two bounded read-only responses on 29 November contained four first-page shelves
(20, 8 and 10 watch tiles, then 99 reels) and one continuation shelf with 20 watch
tiles. The first page had 37 DEFAULT badges and one LIVE badge; the next
page had 19 DEFAULT badges and one LIVE badge. Ordinary and live fixture rows use the
same neutral label, so only the explicit badgeStyle enum distinguishes them.
Every normalized row, including the reel following a live row, checks its live
classification. Synthetic cases require every intended shelf to be collected, retain
the first shelf's real cursor and preserve typed live metadata for the provider's
existing live=False filter. No response titles, video IDs or tokens are fixtures.
The contract covers normalized title/thumbnail/partial metadata, one server page,
opaque cursors, empty pages with continuation, exhaustion and the hidden-next-page
setting. Configured Data API behavior remains covered. The final Kodi media
construction and enrichment call (`_process_list_response`) is a test boundary;
the real response pagination, video filter and `NextPageItem` execute. Live search
acceptance also requires composition with the partial metadata/cache repairs from
the Shorts/Live follow-up; these source contracts alone do not establish playback.

The missing-key fallback is limited to the default video query.
Explicit unsupported filters and explicit safeSearch stay on the original
Data API route; a configured strict search setting also stays there. The TV
request reuses the existing account/client context and adds no false safety
override. Equivalence between the Data API's default moderate filtering and the
TV account's results has not been established, so this repair does not claim
identical filter semantics. No keys, scopes or new login are introduced.

The exact upstream reference is official tree
9a7b68f9c412d89ec5a4aaed462779d3b814e14b; its search request and parser describe
the observed public schema. This is a targeted compatibility repair of 7.4.4,
not an installation of the unreleased rewrite. The local implementation uses
that public schema without copying the GPL-3.0 rewrite into the GPL-2.0 addon.
The existing search tests ran RED before this implementation; final hosted GREEN
and coordinated Kodi acceptance are required before declaring the device fixed.

The approved tests-only commit `92dda50a2b9b0df7ec9dc02f8264d729aa440dda` produced
actual RED in [run 46262802184](https://github.com/alex-mextner/ha-configs-rs-bg-spomenik/actions/runs/46262802184):
the prior forty-five candidate tests passed, and pristine/current search each
produced the eight expected named assertion failures with zero errors or skips.
The observed shelf/live subcases extend the same fourteen-method contract before
runtime implementation; their updated hosted result remains a separate check.

### Search runtime and release gate

The 6 December continuation composes the previously prepared Shorts/Live repair
with the narrow default-search implementation. The existing client sends one
authenticated TV search request per view, preserving the saved account. A first
page sends the literal query; subsequent pages send the opaque server token.
Only selected on-tap watch/reel commands identify playable videos. Menu commands,
unrelated renderers and non-playable tiles do not supply IDs or pagination.
Known shelves are collected in order, duplicate IDs within a page are collapsed,
and metadata comes only from the matching lockup. LIVE/UPCOMING classification
uses explicit badge styles, with ordinary/default badges kept distinct.

The response marks its own TV source. Only that marked path disables generic
pagination and adds the native next-page entry using a non-repeated server
cursor, even after user filters leave no videos. Exhaustion and hide-next-page
produce no invented link. Query, section and user-filter parameters survive;
visible IDs are carried as the next page's duplicate exclusion list. The normal
Data API renderer retains its previous pagination behavior.

Seven exact source members are permitted to differ. The builder, both adjacent
patch modules, verifier and contract pins are one reviewable unit. The first
forty-five cases, specialized twenty-five and search fourteen must all pass on
the exact candidate while pristine upstream retains its exact named failures.
No local suite or addon archive build substitutes for the GitHub hosted result.
Production installation and account-preserving acceptance are coordinated with
the fireplace service changes, while Kodi is inactive.
