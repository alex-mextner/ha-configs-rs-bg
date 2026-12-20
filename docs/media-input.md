# Unified Torrents input

The Torrents view starts with one **Поиск и загрузка** field. Enter a film or series title, a YouTube or other supported video page, a magnet link, a RuTracker topic, or an HTTP(S) torrent-file link. Press **Enter** or the action beside the field.

| Input | First action | Starting a download |
| --- | --- | --- |
| Film or series title | Search torrent providers | Choose a release and press its download action |
| Magnet, RuTracker topic, torrent-file URL | Prepare the title and available size | Press **Скачать** in the preview |
| YouTube or another video page | Prepare the title and available formats | Choose a format and press **Скачать** |

Pasting a link never starts a download. The **Что искать** selector applies to name searches. For online videos, **Сохранить как** separately chooses **Видео**, **Фильм**, or **Сериал**. **Сериал** is available only when the source supplies a season and episode number. A generic video stays a video unless the user explicitly chooses a film.

## Quality and progress

The default list shows 1080p variants with a known combined size of at most 10 GiB, displayed as 10 ГБ. **Другие варианты** exposes other qualities and sizes. When a format's size is unknown, the preview says that the download is limited to 10 GiB. The selected format, category, preview token, and Transmission entry are captured together when **Скачать** is pressed.

Torrent downloads keep the existing inline Transmission controls. Web downloads appear in **Видео по ссылкам**, with a state, percentage, size, and **Отменить** while active. A completed file still awaiting library registration shows **Скачано** and **Добавляется в Kodi…**; an exhausted indexing retry shows an indexing error while retaining the downloaded file. Polling starts immediately and then follows the configured interval. A failed initial poll does not retry on unrelated Home Assistant state updates. Refreshes arriving during one pending request coalesce into one fresh follow-up after that request finishes.

Editing the field or switching its Transmission entry invalidates an outstanding preview. Late responses cannot replace a newer preview or report an old request as the current result. Old torrent-search rows disappear while a new link is prepared; a new name search reveals results only after a matching fresh search snapshot arrives.

## Provider availability

On 2026-11-19 at 00:17 UTC, one request from Odroid to the configured Pirate Bay endpoint returned HTTP 403; live availability is unconfirmed. A provider failure does not hide usable results from another provider.

## Home Assistant configuration

`ui-transmission.yaml` places `custom:media-search-card` first in the first vertical stack. It replaces both the separate name-search and manual-add inputs. The existing results and download cards follow it; login and statistics occupy the second stack.

The frontend resource is registered in `configuration.yaml`:

```yaml
- url: /local/community/media-search-card/media-search-card.js?v=20261119a
  type: module
```

Both new cards require an explicit `entry_id`. The input accepts `media_type: both` by default and an optional `results_entity`; its default is `sensor.ruttracker_search_results`. The web-download card accepts `refresh_interval` in milliseconds, with a minimum effective interval of five seconds.

## Service contract

All calls use the `rutracker_transmission` domain and Home Assistant's response envelope.

| Service | Required inputs | Result |
| --- | --- | --- |
| `resolve_input` | `input`, `entry_id` | Search status or a torrent/video preview with `request_id` |
| `add_prepared_torrent` | `request_id`, `entry_id` | Existing torrent-add response and any registration warning |
| `download_video` | `request_id`, `format_id`, `entry_id` | Queued job |
| `get_video_downloads` | `entry_id` | Job list |
| `cancel_video` | `job_id`, `entry_id` | Updated job |

The input sends the default quality preference and 10 GiB ceiling to `resolve_input`. Web download requests also carry `media_type: video|movies|series` and `allow_other`. The latter is true only when **Другие варианты** was visible and the captured format was outside the preferred list. The server owns the preview and format details; the browser never supplies a replacement stream URL to the download call.

See [torrent search and release selection](torrent-search.md) for search receipts, source registration, duplicate handling, and stable torrent controls.

## Component verification

The baseline is the completed **V35** media/search implementation, source commit `56c850854f315f6255fb8cf37ab6a5fe9f30a900`. The new input and web-download queue are a subsequent feature; the V35 test result does not verify them.

`tests/test_media_input_card.py` exercises the actual custom elements with jsdom. Its cases cover explicit download, malformed responses, stale requests, entry changes, escaping, keyboard focus, quality/category selection, bounded polling, and post-mutation refresh. Run it through the established isolated CI workflow with the repository's browser-DOM dependencies.

The optional visual step uses Python Playwright and its bundled driver, independently of the host Node version:

```sh
python -m pip install --no-cache-dir playwright==1.65.2
python -m playwright install --with-deps --only-shell chromium
python tests/render_media_input.py --output /absolute/new/ci-artifact-directory
```

Run this step in the established CI environment, not on the home server. The output directory must be new. If browser dependencies are missing, the step fails and records that failure.

The renderer loads production custom-element source into an isolated component fixture. It blocks external requests and uses visibly identified synthetic service data. It captures before, after, video-preview, and other-format states at widths of 320, 390, and 1280 pixels. Actual DOM bounds verify that the new input precedes downloads, stays inside the viewport, and remains the only input. Baseline component hashes, source hashes, browser versions, screenshots, and measurements are recorded in `receipt.json`; `execution.log` retains the automatic log.

These screenshots verify the components and fixture layout. They do not constitute a signed-in Home Assistant end-to-end test.
