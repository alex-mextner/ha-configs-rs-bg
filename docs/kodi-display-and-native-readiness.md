# Projector aspect ratio and native fireplace readiness

## Display repair on 6 December 2026

The fireplace file and Kodi's video view mode were correct, but Kodi was sending
a 4:3 desktop mode to the widescreen HDMI projector. The connected display
advertised 1920×1080 as its preferred mode. Kodi's GBM session had inherited the
1024×768 boot framebuffer because its saved screen mode was `DESKTOP`.

Read-only native observations distinguished the output fault from a stretched
video file:

| Observation | Before | After the confirmed settings change |
| --- | --- | --- |
| Kodi `System.ScreenMode` | 1024×768 at 60 Hz | 1920×1080 at 60 Hz |
| Kodi `videoscreen.screenmode` | `DESKTOP` | `0192001080060.00000pstd` |
| Kodi video view | Normal, zoom 1, pixel ratio 1 | Unchanged |
| Nonlinear stretch | Off | Unchanged |
| Current recording | Fog Forest living room | Same native file |
| Playback | Speed 1, repeat off | Speed 1, repeat off; time advanced |
| Volume / mute | 53 / false | Unchanged |

The repair used `Settings.GetSettings` for the system/display category, selected
the advertised **progressive 1920×1080 option by its dimensions and label**, then
used `Settings.SetSettingValue` for `videoscreen.resolution`. Resolution option
indices are runtime values and must never be hard-coded.

Kodi requires confirmation of a resolution change. The first attempt was left
unconfirmed and Kodi reverted it after its normal 15-second timeout. The second
attempt observed the specific native “Save this resolution?” dialog, verified
that the effective output was already 1920×1080 and the same owned fireplace was
still playing, focused its “Yes” button, and confirmed that exact dialog.
The settings request then returned true. No playback Open, Stop, power change,
XML edit, database edit or HA restart was used.

The confirmed operation completed at **17:27:44 UTC**. The durable, sanitized
[before/after receipt](fireplace-media/2026-12-06/display-mode-repair.json)
contains only settings, dimensions, timestamps, the source ID and a native file
identity digest. Its private diagnostic log
is `/tmp/ha-fireplace-display-confirm-20261206-vc7x4soi.log` on the media host.
It records the original values, advertised target, exact confirmation, native
file digest and before/after playback properties; it contains no credentials.
The earlier reverted attempt is recorded separately in
`/tmp/ha-fireplace-display-20261206-y823jyrv.log`.

A later native check at 17:33 UTC still reported 1920×1080 and the explicit saved
screen mode. The host's first snapshot was marked stale as designed; its
asynchronous refresh subsequently reported `playing`, `progressing=true`,
`file_matches=true`, `owned=true`, `repeat=off`, and no error. This was a
read-only check and did not start or replace a recording.

Do not introduce a periodic display fixer or force a mode before HDMI is ready.
The explicit persisted screen mode removes the observed desktop fallback.
If a future boot regresses, capture the effective mode and advertised modes
again before changing the startup path. Reverting this repair uses the same
Kodi Settings API to restore the recorded prior screen mode, with Kodi's normal
confirmation; do not restore an entire settings file.

## Cold-start callback race

Issue [#197](https://github.com/alex-mextner/ha-configs-rs-bg-spomenik/issues/197)
records a separate startup problem: Kodi could accept the one `Player.Open`
before the native fireplace event addon had constructed its Player callbacks.
The video would play, but no real AVStart reached the controller, so natural
continuation could not be armed.

The bridge now creates a fresh, private, expiring challenge immediately before
opening a prepared source. A warm listener receives the challenge through
Kodi's native notification API. A cold listener reads the pending challenge
once, after constructing its Player callbacks. In both cases it answers through
the existing authenticated fireplace endpoint.

A challenge file, notification acknowledgement or old callback is not proof.
The bridge waits for the exact fresh listener response, retains the original
launch deadline, checks cancellation, and rechecks that native media did not
change during the wait. A failed readiness read is a definite predispatch
rejection, so the owner cannot misinterpret it as an uncertain media Open and
stop the previous recording. Existing power and media ownership guards still run
before the one playback dispatch. Readiness never substitutes for AVStart;
only the actual native playback callback can arm natural continuation.

The raw snapshot fingerprints each active player's file, speed and repeat mode.
Kodi's player IDs and media types are validated independently because audio and
video may use either native playlist. A changed repeat mode during Next is newer
user intent and prevents the replacement before dispatch.

A saved legacy repeat-one lease needs an additional readiness check before its
first destructive Stop/SetRepeat migration. An absent listener or failed read
therefore preserves the old recording and receipt. After successful legacy
cleanup, the ordinary fresh pre-Open check still runs. Only this migration uses
two distinct acknowledgements; ordinary repeat-off playback uses one. The
controller correlates its own legacy Stop callback to the exact dispatched lease,
so that callback cannot cancel the replacement as if it were a manual Stop.

There is no periodic listener poll, synthesized start event, duplicate Open,
power action, or persistent ready flag. An absent listener causes a bounded
failure before playback is dispatched.

The isolated `test_listener_readiness.py` fixture connects the actual endpoint,
controller and native addon. The pre-fix delayed-listener case failed because
Open occurred before any listener response. The regular Kodi fireplace CI
workflow discovers this regression with the host suite; its related HA job
retains the existing YAML checks.
