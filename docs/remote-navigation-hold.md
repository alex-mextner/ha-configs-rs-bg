# Held arrow navigation

The Odroid infrared receiver accelerates ordinary Up, Down, Left and Right navigation after a verified repeat of the same physical press. The initial press and distinct rapid taps keep the existing single-step route. Speaker-mode arrows, volume, climate, OK and the EKF learning receiver keep their existing behavior.

Outside the detected Yandex TV browser, the repeat frequency follows `min(20, 9 + 5 * log1p(max(0, held_seconds - 0.2) / 0.35))` steps per second. It starts near the physical infrared cadence, reaches approximately 15 steps per second after one second, 18 after two seconds and a maximum of 20 after about three seconds. The device transport may impose a lower effective rate.

Each repeat awaits the existing guarded `script.remote_nav` service. There is at most one accelerator command in flight. Slow dispatch skips missed time slots; it never accumulates a batch to replay later. Cancelling a queued accelerator call removes only that script run.

Infrared does not send a release event. The accelerator therefore expires 230 milliseconds after the last verified physical capture, measured using the kernel's monotonic timestamp. A new key, target, receiver selection, disabling or unloading cancels it. Expired or delayed captures cannot start a repeat burst. A new physical press starts acceleration again from the initial rate.

Focused checks live in `tests/ekf_appliances/test_navigation_hold.py`, `test_navigation_hold_runtime.py`, `test_remote_control_boundary.py` and `test_native_ir.py`. They exercise timing, backpressure, real Home Assistant queue cancellation, target changes and eager-task reentrancy without transmitting appliance commands.


## Yandex TV browser

The exact foreground package `com.yandex.browser.tv` uses native Android held-key semantics. The first physical press still takes the ordinary YAML route as one short DPAD press. Only a verified repeat of that same physical press may start a native hold, and only after the final initial dispatch has completed successfully. A queued or failed first step cannot be overtaken.

The adapter writes one `START_LONG` through the existing Android Remote API and one matching `END_LONG` when the physical heartbeat expires. It releases synchronously before a new direction or another Android command routed through the universal controller. App changes, display power transitions, receiver changes and integration unload also release the original key. The infrared watchdog is configured for 230 ms after the last physical capture; event-loop and transport delays can extend actual release time. There is no physical key-up signal.

Detection uses the configured Android media entity's registry identity, its matching native remote and the current API's foreground package. A cached HA `app_id` alone is insufficient after reconnect. The installed native extension's public keyboard observer supplies connection status; one guarded initial snapshot seeds that status. Only status is retained, never keyboard text or selection. An unavailable observer, unavailable entities or an unobserved app on the new connection leave ordinary navigation in place. A held physical press cannot automatically adopt a replacement connection or a newly opened browser.

Native writes enqueue bytes in the existing transport; they are not device acknowledgments. A failed key-down triggers one release attempt. A failed release never raises through receiver or unload handling, blocks further native holds in that connection generation and is not retried on a later connection. A disconnected device cannot be guaranteed to receive key-up. Other apps, Kodi and native display menus retain their logarithmic repeat path.

This communicates an actual held key to the browser. Its cursor speed and scrolling response remain browser behavior; no measured visual speed improvement is claimed by the inert regressions.
