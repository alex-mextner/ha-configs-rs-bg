# Vacuum controls

Each vacuum has one compact `custom:vacuum-control-card` on the existing dashboard. The card shows the robot, its state, battery and current floor. Opening it displays the map and local ordered cleaning plan in a modal; it stays on the current dashboard.

Configure a fixed vacuum entity:

~~~yaml
type: custom:vacuum-control-card
entity: vacuum.kolian
catalog_entity: sensor.vacuum_voice
~~~

Add another card for another vacuum. There is no robot selector. A legacy sensor-based card may specify `robot_entity_id`; if no robot is specified, it binds only when the catalog contains exactly one robot and keeps that identity through later updates.

## Map and ordered cleaning

Tap a room to append it directly to the plan. Drag a room from the map to a gap in the plan to insert it there. Drag a step by its handle to reorder it, or focus the handle and use the arrow keys. Removing or reordering a step changes only the local draft.

**＋ Зона** creates a rectangle on the currently visible part of the map. Move the rectangle or resize it using its corner handles. Rooms stay selectable while zones are present. Each room and each rectangle is a separate serial queue job, including repeated rooms. The plan accepts up to ten jobs.

Two-finger gestures always pan and continuously zoom the map. The first finger's pending tap or zone edit is cancelled when a second finger begins a gesture, so zooming cannot accidentally add a room or commit a partial zone. Mouse wheel zoom and dragging the background are also supported. **Показать всю карту** restores the initial view.

The bottom controls stay visible while the map and plan scroll:

| Launch button | Dispatcher mode | Dreame option |
| --- | --- | --- |
| Сухая | `vacuum_only` | `sweeping` |
| Влажная | `vacuum_and_mop` | `sweeping_and_mopping` |

The chosen button applies its mode to the complete current draft. With an empty draft, it cleans the current map/floor. The suction selector applies a supported explicit suction level to every job; **Текущая** leaves the device's current level unchanged.

There is no additional map-selection or plan-validation button. A launch first validates the entire sequence through `vacuum_voice.start_queue` with `dry_run: true`, then submits the identical sequence with `dry_run: false`. If the map, room bindings, available modes or draft change while validation is pending, the launch is rejected. A failed or uncertain dispatch preserves the draft and is never automatically retried.

The backend remains authoritative. It validates every task again, preserves serial execution and advances only after a matching successful cleaning-history record. Returning to the dock or receiving a generic completion event is insufficient. Changed map geometry, missing proof or a conflicting external command halts progression. The voice API retains its support for mixed-mode plans.

**Отменить оставшиеся шаги** cancels pending queue work while the current physical cleaning continues. It is shown only on a card whose vacuum belongs to the active queue.

## Exact room geometry and Home Assistant names

The popup renders its own SVG map from Dreame's authenticated saved-map data. It does not embed upstream map-card controls or place room rectangles over a camera image. This avoids baked-in duplicate labels, lock controls and room/zone mode switches.

The geometry loader verifies the saved-map identity and authoritative segment-mask fingerprint. Room paths and hit testing use the same exact segment cells, including concave boundaries and holes. Bounding boxes are never substituted for room polygons. User-created cleaning zones remain rectangular.

Room names and area/floor bindings come from the catalog's Home Assistant registry mapping. Label anchors are inside their actual segments. The card avoids overlapping names and reveals smaller labels as the map is enlarged. The map is fetched only when its identity changes or the user explicitly retries a failed read.

Current map/floor information is visible above the map. Where multiple saved maps exist, unavailable map choices explain that the active map must be selected in the vacuum's app. Merely opening the popup or viewing the list never changes the robot's physical map selection. Explicit native map settings, when exposed, live in the separate settings dialog.

Zones use the geometry's calibration to convert between displayed coordinates and native vacuum coordinates. Any draft from an older map becomes stale and cannot be launched.

## Device settings

The gear button opens a separate settings dialog. The main cleaning popup contains the map and plan. Controls are grouped into cleaning, power, carpets, navigation/AI, dock, maintenance, voice, maps and general settings.

Only capabilities bound to this vacuum's actual Home Assistant device are shown. Switches, selects, numbers and time settings use their native HA services after an explicit user action. Maintenance sensors are read-only; resetting a consumable counter requires the displayed confirmation. Unavailable controls remain visibly disabled. Opening the dialog, reading state or rendering screenshots does not call a device service.

When the robot reports that mop pads are absent, the Wet button remains visible and disabled beside an illustration of the robot and two pads:

> Для влажной уборки установите моющие насадки

Unknown pad state is not presented as confirmed absence. Other mode restrictions use a brief availability message.

### Voice packs

Voice controls reflect native capabilities. A volume control does not imply that the integration offers a language preset selector. When the robot does not report its installed language, the UI says so instead of inventing a current value.

The advanced **Своя озвучка** section accepts a package URL and the language/package identifier supplied by its source. **Подготовить пакет** calls `vacuum_voice.prepare_voice_pack`, which obtains the actual file size and MD5 checksum automatically and returns them without installing anything. The frontend checks that the returned URL and identifier still match the requested package, displays the file metadata, and invalidates the preparation if the inputs or robot change.

The separate **Установить озвучку** button calls the verified native `dreame_vacuum.vacuum_install_voice_pack` service with `entity_id`, `url`, `lang_id`, `md5` and `size`. Preparation does not establish model compatibility; the package source must confirm that it fits this model. No package is installed during rendering or frontend QA. Native account permissions, backend preparation restrictions and device validation remain in force.

## Source and deployment

The pinned Dreame integration remains managed through `integration-sources.json` and its Git submodule. Preserve its source revision, license and HACS reconciliation workflow. The optional upstream Xiaomi map-card bundle can remain available to other dashboards; this compact card no longer depends on it.

Deploy these modules together:

- `www/vacuum-control/vacuum-control-card.js`
- `www/vacuum-control/vacuum-control-model.js`
- `www/vacuum-control/vacuum-map-geometry.js`
- `www/vacuum-control/vacuum-control-settings.js`

Register only the card entry point as a Lovelace JavaScript module. Its imports carry the same release version to prevent a stale model, geometry or settings module from mixing with a new card. Preserve unrelated dashboard resources and configuration.

Use supported Home Assistant APIs for registry bindings and stored Lovelace dashboards. Do not edit `.storage`. Use the repository's supported deployment workflow to validate changed YAML and resources; these static frontend modules can be updated without restarting Home Assistant.

### Existing integration setup and pinned sources

The Mijia X10+ still uses the supported Xiaomi Home cloud account setup for map metadata. Token-only setup does not provide the required map and rooms. Use the account's actual region; on an Odroid N2 with 4 GB RAM, retain Dreame's **Low resolution** option.

For account setup, use Dreame's config flow with `configuration_type: mi` and its native login/CAPTCHA steps. Credentials belong to the integration's protected configuration flow, never to Lovelace YAML.

| Component | Recorded release | Recorded source commit |
| --- | --- | --- |
| [Tasshack/dreame-vacuum](https://github.com/Tasshack/dreame-vacuum/tree/fec086caf064f2681e8bcc7be20a0d0ef54f444d) | v2.0.3 | `fec086caf064f2681e8bcc7be20a0d0ef54f444d` |
| Optional [Xiaomi map card](https://github.com/PiotrMachowski/lovelace-xiaomi-vacuum-map-card/tree/58242a97918fed2fa0dc47b0ddb692a14e162cbd) | v2.4.1 | `58242a97918fed2fa0dc47b0ddb692a14e162cbd` |

Both source trees retain their upstream MIT notices. Initialize the required backend submodule, then use the managed integration installer for the running HA version:

~~~sh
git submodule update --init --checkout --depth 1 -- submodules/dreame-vacuum
docker exec homeassistant-homeassistant-1 python3 \
  /config/scripts/ha_setup_integrations.py \
  --target dreame_vacuum --ha-version 2026.9.3
~~~

If another dashboard still uses the optional upstream map card, `scripts/ha_setup_vacuum_frontend.py` remains its audited release installer. It verifies the recorded source revision and asset checksum and refuses unknown replacement artifacts. The compact vacuum popup does not need that bundle.

## Verification

The focused check is:

~~~sh
node --test tests/vacuum_control_card_test.mjs
~~~

It covers ordered room/zone targets, empty-plan whole-floor launches, suction/mode validation, stale-map rejection, automatic preflight races, duplicate launch suppression, pointer taps and map-to-list insertion, touch handle reordering, continuous pinch and two-finger pan, zone-edit cancellation, pad-state messaging and settings service construction.

Browser verification uses an isolated synthetic map fixture for layout and local interactions, then the actual Home Assistant UI for deployment acceptance. Keep private house maps out of public evidence. Physical vacuum commands, voice-pack installation and audible speaker tests are separate from frontend QA and must not be issued silently.

The native CI browser job runs `node tests/vacuum_control_browser.cjs` with Playwright. It sends real Chromium touch events against a synthetic map and uploads mobile screenshots, source hashes and the assertion log as `vacuum-control-browser-evidence`. The fixture has no Home Assistant credentials and cannot issue a real vacuum command.

Wider integration, regression and review checks run through the repository's established CI.
