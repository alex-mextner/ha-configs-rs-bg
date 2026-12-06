# AirPlay receiver into Kodi

The receiver advertises the projector through the pinned UxPlay implementation. Discovery does not call Home Assistant or start Kodi. Actual H.264 screen mirroring creates the native mux pipeline, with received audio converted to AAC-LC while that session is active. An application AirPlay video request creates an encoded H.264/AAC source pipeline instead: HTTP(S) video or HLS is parsed and remuxed to the same local MPEG-TS stream. This path does not decode or encode video on the Odroid.

The Python service owns one receiver child and accepts its media only over a private Unix sequenced socket. Linux peer credentials must match that exact child PID and service UID. The socket directory is mode 0700 and the socket is mode 0600. Receiver JSON events use protocol 1 and a random 16-hex session identifier. TS packets carry the same identifier, consist of complete 188-byte packets, and are capped at 60160 bytes per message.

Only the first validated TS packet permits an authenticated start at the matching local host-action adapter. The endpoint must return promptly with accepted or pending; projector readiness and Kodi delivery happen in its normal media-intent worker. The only playable URL is `http://127.0.0.1:8798/airplay/<session>.ts`.

## Playback ownership

AirPlay uses its own media owner. A phone session may not inherit a fireplace lease or reopen a file after a later stop, source change or power command.

Pause and resume carry the same session identifier. A new video or seek creates a new identifier and playable URL; old packets and late cancellation replies cannot affect the replacement. Explicit end or error closes the media buffer immediately. Natural source EOF marks the stream as draining: HTTP serves all retained final video and audio before closing, and host ownership observation then retires the completed session. If a start request is already in flight when cancelled, its session is stopped afterwards; the host bridge keeps a cancellation tombstone so a late start cannot recover ownership.

The relay polls ownership every 3 seconds only after an actual start has been dispatched. Revocation closes that stream and signals the native child only while the same session still owns it. A late failed response for an old session cannot kill a newer session sharing the child. Repeated cancellation signals create at most one reaper for a child. The supervisor restarts discovery without replaying any video. Idle discovery has no decode or transcode pipeline and no ownership polling. Unresolved cancellations retain the bounded recheck described below.

A failed stop never revokes or terminates the receiver again. The relay initially sends at most four attempts for that exact session, with 1, 2 and 4 second delays. Other session actions run between cancellation attempts. Only a valid authenticated response for the same session, with a terminal cancellation status, acknowledges revocation. Accepted or pending responses, transport failures and malformed status values remain uncertain. An acknowledgement proves the adapter fenced admission; it does not prove Kodi physically stopped. Exhausted attempts remain explicitly unconfirmed in memory and diagnostics, without a time-based success assumption. Outside shutdown they are rechecked no more often than once a minute per session, with at least five seconds between such rechecks globally and FIFO rotation between uncertain sessions. Only a fresh matching acknowledgement removes an entry. At 128 unresolved cancellations, a new undispatched session is retired before any host start, bounding memory without discarding unknown outcomes; confirmed rechecks free that capacity without a service restart. Shutdown is bounded and logs any remaining uncertainty.

The default media buffer is 8 MiB, with at most two loopback streaming clients and eight HTTP handlers in total. Each request-line or header socket read has an eight-second inactivity timeout before dispatch; this is not a total deadline for a peer that keeps sending bytes. Requests must use the exact loopback Host header. Health diagnostics contain state, buffer size, whether a join point is retained, and cancellation counts; they never publish a session nonce or stream URL. A client that falls behind the retained continuous stream is disconnected. There is no unbounded queue or media file accumulation.

A new HTTP subscription starts at the newest retained actual H.264 IDR random-access point, prefixed by its CRC-checked PAT/PMT program tables. The index holds at most 128 points and discards entries with evicted media. If no decodable point remains, the subscription waits at most four seconds for a new one and otherwise returns unavailable; it does not serve a middle-of-GOP tail. This bounds replay delay to the sender's retained GOP rather than the entire warm-up buffer. Both streaming slots are reserved before this wait. A sender that provides no new IDR after the only retained IDR was evicted cannot be joined by this bounded copy-only path; compatibility with the actual phone requires the separate target test.

For application video, the native source holds its validated first media in preroll while the projector and Kodi become ready. Only a real HTTP GET that receives the initial decodable TS sends the private matching-session subscription receipt. HEAD and health probes have no playback effect. The first subscriber receives the complete retained mux prefix, including audio before the first H.264 random-access packet; later reconnects use the regular GOP join. If that prefix was evicted, the first join fails explicitly. The source then continues with clock-paced output, preserving the start of short clips during projector warm-up. This handshake is explicitly requested by the native application-video session; legacy mirroring receives no feedback packets. A failed receipt cancels the owning session with a safe diagnostic instead of leaving the source paused indefinitely. Native readiness has a bounded 90-second deadline.

## Installation closure

Install the reviewed and tested native receiver at `/opt/ha-airplay/uxplay` and the standalone Python entrypoint at `/opt/ha-airplay/ha_airplay_receiver.py`. Keep the entire directory owned by root and unwritable by other users. The entrypoint works with `python3 -I -S` and has no Python package dependencies.

The matching host bridge must provide authenticated POST /kodi/airplay with the shared media-intent and power gate. Its top-level JSON responses include boolean ok, a string status and the exact session_id. Active lifecycle statuses are accepted, pending or playing. Cancelled, failed, stopped or superseded are terminal admission states; a successful stop response with one of these statuses acknowledges a durable cancellation fence, while actual playback cleanup may still be asynchronous. Install this adapter before enabling the receiver: the relay distribution does not add that endpoint to an older host bridge.

The packaged paths and dependency closure target Debian 13 / Armbian. They are not a NixOS service module.

Private configuration belongs at `/home/ultra/.config/ha-airplay/config.json`, owned by ultra with mode 0600. It contains:

- `runtime_directory`: `/run/ha-airplay`
- `receiver`: `/opt/ha-airplay/uxplay`
- `receiver_arguments`: the reviewed native options, as a list of strings; include `-m` followed by the stable interface MAC supplied privately on the target
- `host_url`: `http://172.20.0.1:8787/kodi/airplay`
- `token`: the existing private host-action token
- `http_port`: 8798
- `buffer_bytes`: 8388608
- `name`: `Проектор`

The stable MAC belongs only in the private target configuration, not in public examples or receipts. It keeps the native device identity stable and bypasses automatic interface enumeration, which is restricted by the service sandbox. Do not regenerate it on each restart.

Do not put the token in git, command-line arguments or logs. The systemd unit creates its runtime directory and keeps the GStreamer registry there, so discovery does not require writable program or home directories.

Native runtime dependencies are those recorded by the ARM64 build's ELF and GStreamer plugin receipts. The application-video closure includes encoded URI parsing, HTTP source, HLS/MP4/TS demuxers and TLS support, as well as the mirror audio and TS mux plugins. The build checks the URI source's parse-streams capability and records actual plugin hashes, linked libraries and installed package versions. Install the missing runtime packages after checking the target package transaction; GIO TLS modules and the CA trust store are explicit dependencies. Building a binary alone does not make this closure complete.

## Automatic diagnostics

The relay initializes logging before reading its configuration. Each invocation
prints its private `/tmp/ha-airplay-<timestamp>-<unique>/run.log` path at startup
and completion, with timestamps, safe lifecycle stages, exit status and elapsed
time. The runtime log rotates at 512 KiB with two backups. It does not record the
private configuration, tokens, stream URLs or packet payloads. Error records
include the exception class and source frames without raw exception text.

The systemd unit uses `PrivateTmp`; while the service is running, its exact log
can be read through `/proc/<MainPID>/root/tmp/...` by the operator. Journald also
receives the same safe progress. Temporary logs are not permanent storage.

Host-action replies log the operation, validated status and success flag, without private tokens or stream identifiers. Stream diagnostics distinguish a successful join, missing random access, eviction of the last retained keyframe, failed native subscription receipt, and bytes served before disconnect. These stages separate Kodi admission or joining failures from native source/mux errors.

CI source preparation, dependency recording and packaging also create private
per-run logs automatically. The delivery retains the source, runtime-closure and
packaging logs, native test log and relay process test log. No manual shell
redirection is required from the person running these scripts.

## Complete distribution

`artifact-manifest.json` binds immutable contents to the repository commit and
records the verified native-to-HTTP, application-video lifecycle and relay-process boundaries. A verified
build fails packaging if required files are missing. The distribution includes
the receiver, Python relay, systemd unit, this operations guide, native contract,
actual runtime package closure and verification receipts.

It also retains both pinned upstream source archives with their included
licenses, the receiver patch and renderer, the precise native and AAC-ELD fixture
sources, source-preparation scripts and build workflows. These files accompany
the GPL-linked fixture binaries so the exact build can be reproduced. The
manifest lists the three installation destinations and modes. The authenticated
host bridge remains an explicit external dependency; it must be reviewed and
installed with the matching media-owner adapter before enabling this service.

## Evidence and limits

`test-airplay-relay.yml` runs the actual isolated Python process against private IPC, loopback HTTP and an authenticated host-action test server. It covers zero wake on discovery or metadata alone; first-TS start; malformed/stale packets; cancellation during an in-flight start; pause/resume and old-session end; receiver-only cancellation; bounded memory buffers and release on end. Failure controls exercise unavailable host actions, bounded stop retries, uncertain cancellation, stale negative responses, invalid HTTP status lines, malformed JSON outcomes, nonce-free health, header timeouts, bounded handler allocation and loopback Host validation. Application-video regressions additionally cover matching-session readiness, metadata-only HEAD, no feedback to mirroring peers, observable cancellation when the feedback path fails, seek replacement while old cancellation is in flight, and final TS drain at natural EOF.

The ARM64 workflow executes the actual C++ callbacks through the isolated Python relay, authenticated private IPC and its real HTTP stream. Independent FFmpeg probing verifies both H.264/AAC-LC and the AAC-ELD input path, decoded video/audio frames and A/V start alignment. Its audio-only case makes no host-action requests. A silent mirror case keeps the native sender open for twelve seconds and requires a real HTTP decoder using the Kodi 21.2 H.264/MPEG-TS demux settings to produce its first frame before sender EOF, so finite-file probing cannot hide a live startup failure. Application-video fixtures exercise the encoded URI path, delayed HTTP attachment, pause/resume, seek and natural EOF through the real relay. The same artifact job also runs the isolated relay process-boundary suite; both layers must pass before its receipt is marked verified. Real-phone acceptance on the installed target remains a separate requirement.

This path supports AirPlay screen mirroring with H.264 video and AAC audio, plus compatible application video delivered as HTTP(S) media or HLS with H.264/AAC. It does not implement Apple TV DRM, protected streaming-service playback, HEVC conversion or arbitrary unsupported codecs. Actual application compatibility depends on the sender's AirPlay request and unprotected source media; physical iPhone/projector acceptance is recorded separately from CI. YouTube phone casting uses the separate YouTube Lounge/DIAL integration.
