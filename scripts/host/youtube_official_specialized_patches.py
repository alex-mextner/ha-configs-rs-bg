# Copyright (C) 2026 alex-mextner
"""Exact specialized-feed source deltas for the pinned official addon."""

from __future__ import annotations

import hashlib

DATA_TARGET = (
    "plugin.video.youtube/resources/lib/youtube_plugin/youtube/client/data_client.py"
)
DATA_BEFORE_SHA256 = "afc4fb046bfb65a3a78241ed0449756ef273ec6d0f7b56d26df32b8e08b5a127"
DATA_AFTER_SHA256 = "18c1f9976606f01a7aa6c66fbed03be812f38ba5a4b58e2f49648259aa0f2ed6"
DATA_NOTICE = (
    "    Local modifications 2026-11-29: preserve explicit reel and bro"
    "adcast\n"
    "    metadata for opted-in TV browse paths, including empty-page cu"
    "rsors.\n"
)

UTILS_TARGET = (
    "plugin.video.youtube/resources/lib/youtube_plugin/youtube/helper/utils.py"
)
UTILS_BEFORE_SHA256 = "3ca9d11556340828be10582056fe62afb0ff87bc4b354a14ddcfc1e1e9269259"
UTILS_AFTER_SHA256 = "7c9bde60f65ee8b13ed947c770cf93b274ba668fc09b9d7ef1564a9359b2f96a"
UTILS_NOTICE = (
    "    Local modifications 2026-11-29: retain typed partial Shorts an"
    "d live\n"
    "    metadata while preserving complete Data API video classificati"
    "on.\n"
)

SPECIALS_PATCHES = (
    (
        ("    HIDE_LIVE,\n"),
        ("    HIDE_LIVE,\n    HIDE_NEXT_PAGE,\n"),
    ),
    (
        ("from ...kodion.items import DirectoryItem, UriItem\n"),
        ("from ...kodion.items import DirectoryItem, NextPageItem, UriItem\n"),
    ),
    (
        (
            "    def __call__(self, tabs):\n"
            "        candidates = [tab for tab in tabs if isinstance(tab, dict)"
            "]\n"
        ),
        (
            "    def __call__(self, sections):\n"
            "        candidates = [\n"
            "            tab for section in sections if isinstance(section, dic"
            "t)\n"
            "            for tab in section.get('tvSecondaryNavSectionRenderer'"
            ", {}).get('tabs', ())\n"
            "            if isinstance(tab, dict)\n"
            "        ]\n"
        ),
    ),
    (
        ("def _subscription_browse_paths(client):\n"),
        ("def _subscription_browse_paths(client, include_shorts=False):\n"),
    ),
    (
        (
            "        'tvSecondaryNavRenderer', 'sections', slice(None), None,\n"
            "        'tvSecondaryNavSectionRenderer', 'tabs', _SelectedTvTabs()"
            ",\n"
        ),
        ("        'tvSecondaryNavRenderer', 'sections', _SelectedTvTabs(),\n"),
    ),
    (
        ("        ),)\n    return browse_paths\n"),
        (
            "        ),)\n"
            "    if include_shorts:\n"
            "        browse_paths['item_id'] = (\n"
            "            'tileRenderer', 'onSelectCommand',\n"
            "            ('watchEndpoint', 'reelWatchEndpoint'), 'videoId',\n"
            "        )\n"
            "        browse_paths['short_id'] = (\n"
            "            'tileRenderer', 'onSelectCommand', 'reelWatchEndpoint'"
            ", 'videoId',\n"
            "        )\n"
            "        browse_paths['broadcast_type'] = (\n"
            "            'tileRenderer', 'header', 'tileHeaderRenderer',\n"
            "            'thumbnailOverlays', slice(None), None,\n"
            "            'thumbnailOverlayTimeStatusRenderer', 'style',\n"
            "        )\n"
            "        browse_paths['preserve_empty_continuation'] = True\n"
            "    return browse_paths\n"
        ),
    ),
    (
        (
            "        and not filtered and feed_type == 'videos'\n"
            "    )\n"
            "\n"
            "    with context.get_ui().create_progress_dialog(\n"
        ),
        (
            "        and not filtered\n"
            "    )\n"
            "    specialized_feed = use_browse_feed and feed_type != 'videos'\n"
            "\n"
            "    with context.get_ui().create_progress_dialog(\n"
        ),
    ),
    (
        ("                browse_paths=_subscription_browse_paths(client),\n"),
        (
            "                browse_paths=_subscription_browse_paths(\n"
            "                    client, include_shorts=specialized_feed,\n"
            "                ),\n"
        ),
    ),
    (
        (
            "        if not json_data:\n"
            "            return False, None\n"
            "\n"
            "        if not use_browse_feed:\n"
        ),
        (
            "        if not json_data:\n"
            "            return False, None\n"
            "\n"
            "        if specialized_feed:\n"
            "            # FunctionCache may share this response with another l"
            "isting.\n"
            "            json_data = dict(json_data)\n"
            "            json_data.pop('_pre_filler', None)\n"
            "            json_data.pop('_post_filler', None)\n"
            "            json_data['items'] = [\n"
            "                item for item in json_data.get('items', ())\n"
            "                if (item['snippet'].get('isShort') is True\n"
            "                    if feed_type == 'shorts' else\n"
            "                    item['snippet'].get('liveBroadcastContent')\n"
            "                    in ('live', 'upcoming'))\n"
            "            ]\n"
            "\n"
            "        if not use_browse_feed:\n"
        ),
    ),
    (
        (
            "        result.extend(v3.response_to_items(\n"
            "            provider, context, json_data,\n"
            "            item_filter={\n"
        ),
        (
            "        result.extend(v3.response_to_items(\n"
            "            provider, context, json_data,\n"
            "            process_next_page=not specialized_feed,\n"
            "            item_filter={\n"
        ),
    ),
    (
        (
            "                'vod': True,\n"
            "            },\n"
            "        ))\n"
            "        return result, options\n"
        ),
        (
            "                'vod': True,\n"
            "            },\n"
            "        ))\n"
            "        if specialized_feed:\n"
            "            token = json_data.get('nextPageToken')\n"
            "            if (token and token != params.get('page_token')\n"
            "                    and not params.get(HIDE_NEXT_PAGE)):\n"
            "                next_params = dict(\n"
            "                    params,\n"
            "                    page=(params.get(PAGE) or 1) + 1,\n"
            "                    page_token=token,\n"
            "                    next_page_token=True,\n"
            "                )\n"
            "                if json_data.get('visitorData'):\n"
            "                    next_params['visitor'] = json_data['visitorDat"
            "a']\n"
            "                if json_data.get('clickTracking'):\n"
            "                    next_params['click_tracking'] = json_data['cli"
            "ckTracking']\n"
            "                result.append(NextPageItem(context, next_params))\n"
            "        return result, options\n"
        ),
    ),
)


RESOURCE_PATCHES = (
    (
        (
            "        if not result:\n"
            "            if yt_items_dict:\n"
            "                result = yt_items_dict\n"
        ),
        (
            "        if forced_cache and yt_items_dict:\n"
            "            merged = {}\n"
            "            for id_ in ids:\n"
            "                fresh = yt_items_dict.get(id_)\n"
            "                cached = result.get(id_)\n"
            "                if not fresh or (cached and not cached.get('_parti"
            "al')):\n"
            "                    continue\n"
            "                entry = dict(cached or {})\n"
            "                fresh_snippet = fresh.get('snippet') or {}\n"
            "                snippet = dict(entry.get('snippet') or {})\n"
            "                if 'liveBroadcastContent' not in fresh_snippet:\n"
            "                    snippet.pop('liveBroadcastContent', None)\n"
            "                snippet.update((key, value) for key, value in fres"
            "h_snippet.items()\n"
            "                               if value is not None or key not in "
            "snippet)\n"
            "                entry.update(fresh)\n"
            "                if fresh_snippet or 'snippet' in entry:\n"
            "                    entry['snippet'] = snippet\n"
            "                merged[id_] = entry\n"
            "            if merged:\n"
            "                result.update(merged)\n"
            "                self.cache_data(merged, defer=defer_cache)\n"
            "\n"
            "        if not result:\n"
            "            if yt_items_dict:\n"
            "                result = yt_items_dict\n"
        ),
    ),
)


DATA_PATCHES = (
    (
        ("                items.append({\n                    'kind': item_kind,\n"),
        (
            "                normalized_item = {\n"
            "                    'kind': item_kind,\n"
        ),
    ),
    (
        (
            "                        'playlistId': _playlist_id,\n"
            "                    }\n"
            "                })\n"
            "        if not items:\n"
        ),
        (
            "                        'playlistId': _playlist_id,\n"
            "                    }\n"
            "                }\n"
            "                if json_path.get('short_id'):\n"
            "                    reel_id = self.json_traverse(item, json_path['"
            "short_id'])\n"
            "                    normalized_item['snippet']['isShort'] = bool(\n"
            "                        reel_id and reel_id == item_id\n"
            "                    )\n"
            "                if json_path.get('broadcast_type'):\n"
            "                    style = self.json_traverse(item, json_path['br"
            "oadcast_type'])\n"
            "                    broadcast = {\n"
            "                        'LIVE': 'live', 'UPCOMING': 'upcoming', 'D"
            "EFAULT': 'none',\n"
            "                    }.get(style)\n"
            "                    if broadcast:\n"
            "                        normalized_item['snippet']['liveBroadcastC"
            "ontent'] = broadcast\n"
            "                items.append(normalized_item)\n"
            "        if not items and not json_path.get('preserve_empty_continu"
            "ation'):\n"
        ),
    ),
    (
        ("    See LICENSES/GPL-2.0-only for more information.\n"),
        (
            "    See LICENSES/GPL-2.0-only for more information.\n"
            "\n"
            "    Local modifications 2026-11-29: preserve explicit reel and bro"
            "adcast\n"
            "    metadata for opted-in TV browse paths, including empty-page cu"
            "rsors.\n"
        ),
    ),
)


UTILS_PATCHES = (
    (
        (
            "            if duration <= shorts_duration:\n"
            "                media_item.short = True\n"
            "\n"
            "        broadcast_type = snippet.get('liveBroadcastContent')\n"
        ),
        (
            "            if duration <= shorts_duration:\n"
            "                media_item.short = True\n"
            "        if yt_item.get('_partial') and isinstance(snippet.get('isS"
            "hort'), bool):\n"
            "            media_item.short = snippet['isShort']\n"
            "\n"
            "        broadcast_type = snippet.get('liveBroadcastContent')\n"
        ),
    ),
    (
        (
            "            media_item.completed = False\n"
            "            media_item.live = False\n"
            "            media_item.upcoming = False\n"
            "            media_item.vod = True\n"
            "            start_at = None\n"
        ),
        (
            "            media_item.completed = False\n"
            "            if not (yt_item.get('_partial')\n"
            "                    and broadcast_type in ('live', 'upcoming')):\n"
            "                media_item.live = False\n"
            "                media_item.upcoming = False\n"
            "            media_item.vod = not (media_item.live or media_item.up"
            "coming)\n"
            "            start_at = None\n"
        ),
    ),
    (
        ("    See LICENSES/GPL-2.0-only for more information.\n"),
        (
            "    See LICENSES/GPL-2.0-only for more information.\n"
            "\n"
            "    Local modifications 2026-11-29: retain typed partial Shorts an"
            "d live\n"
            "    metadata while preserving complete Data API video classificati"
            "on.\n"
        ),
    ),
)


def repaired_source(
    data: bytes, before_sha: str, after_sha: str, patches: tuple[tuple[str, str], ...]
) -> bytes:
    """Reject unpinned input, ambiguous anchors and unexpected output bytes."""
    if hashlib.sha256(data).hexdigest() != before_sha:
        message = "Specialized source is not the pinned 7.4.4 release"
        raise ValueError(message)
    source = data.decode("utf-8")
    for before, after in patches:
        if source.count(before) != 1:
            message = "A specialized source anchor is not unique"
            raise ValueError(message)
        source = source.replace(before, after, 1)
    result = source.encode("utf-8")
    if hashlib.sha256(result).hexdigest() != after_sha:
        message = "Specialized source differs from the reviewed repair"
        raise ValueError(message)
    return result


def repaired_data_source(data: bytes) -> bytes:
    """Preserve typed browse metadata only for opted-in routes."""
    return repaired_source(data, DATA_BEFORE_SHA256, DATA_AFTER_SHA256, DATA_PATCHES)


def repaired_utils_source(data: bytes) -> bytes:
    """Retain explicit partial metadata through the real Kodi item consumer."""
    return repaired_source(data, UTILS_BEFORE_SHA256, UTILS_AFTER_SHA256, UTILS_PATCHES)
