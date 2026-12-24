# Copyright (C) 2026 alex-mextner
"""Build pinned official YouTube playback, personal and specialized repairs in CI."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import runpy
import sys
import tempfile
import time
import traceback
import zipfile
import zlib
from copy import copy
from datetime import UTC, datetime
from pathlib import Path

SPECIALIZED = runpy.run_path(
    str(Path(__file__).with_name("youtube_official_specialized_patches.py"))
)
SEARCH = runpy.run_path(
    str(Path(__file__).with_name("youtube_official_search_patches.py"))
)
DATA_TARGET = SPECIALIZED["DATA_TARGET"]
PROVIDER_TARGET = SEARCH["PROVIDER_TARGET"]
UTILS_TARGET = SPECIALIZED["UTILS_TARGET"]
repaired_utils_source = SPECIALIZED["repaired_utils_source"]

UPSTREAM_URL = (
    "https://github.com/anxdpanic/plugin.video.youtube/releases/download/"
    "v7.4.4/plugin.video.youtube-7.4.4.zip"
)
UPSTREAM_SHA256 = "2baa7f389816e961f2a509f639c5788ea1a8f9ce95bcd551916bb34df82e2da3"
UPSTREAM_PR = "https://github.com/anxdpanic/plugin.video.youtube/pull/1482"
UPSTREAM_COMMIT = "3d9cd07dcb7e476362adc8fcfb7aa585fbd3d9ec"
TARGET = (
    "plugin.video.youtube/resources/lib/youtube_plugin/youtube/client/request_client.py"
)
BEFORE_SHA256 = "816df34a46408456e4f3e95a24c6f4d8c3d267dfd737dfba9a2a3194c42aec0e"
AFTER_SHA256 = "37cde90c2e01c629d1c20809f17110fba5ef8c19d0d1aa6b7236a645f52b30da"
BEFORE = "            '_auth_type': 'vr',\n            '_use_subtitles': False,\n"
AFTER = (
    "            '_auth_type': 'vr',\n"
    "            '_use_adaptive': False,\n"
    "            '_use_subtitles': False,\n"
)

NOTICE_ANCHOR = "    See LICENSES/GPL-2.0-only for more information.\n"
CHANGE_NOTICE = (
    "    Local modifications 2026-11-29: exclude Android VR from generated DASH\n"
    "    manifests following upstream PR #1482; return the caller default when\n"
    "    a first-match JSON traversal is exhausted. Authentication is unchanged.\n"
)
PARSER_BEFORE = (
    "                        return new_result\n\n"
    "                if isinstance(next_key, range_type):\n"
)
PARSER_AFTER = (
    "                        return new_result\n"
    "                    return default\n\n"
    "                if isinstance(next_key, range_type):\n"
)


SPECIALS_TARGET = (
    "plugin.video.youtube/resources/lib/youtube_plugin/youtube/helper/yt_specials.py"
)
SPECIALS_BEFORE_SHA256 = (
    "b98a3622b79c469918c18d249e0c51842b07913389cf5f790991c29749569e56"
)
SPECIALS_AFTER_SHA256 = (
    "822d9db3eaf8e3327609fa5892014bc9b12db037b2fa35cbe6f8dc46fbe4dd8b"
)
SPECIALS_NOTICE = (
    "    Local modifications 2026-11-29: read authenticated TV subscrip"
    "tions\n"
    "    without a personal Data API key; retain folders and selected t"
    "abs.\n"
    "    Preserve typed Shorts/live items and explicit server continuat"
    "ion.\n"
)
SPECIALS_PATCHES = (
    (
        (
            "def _process_recommendations(provider, context, client):\n"
            "    function_cache = context.get_function_cache()\n"
            "    refresh = context.refresh_requested()\n"
            "    params = context.get_params()\n"
            "\n"
            "    browse_id = 'FEwhat_to_watch'\n"
            "    browse_client = 'tv'\n"
            "    browse_paths = client.JSON_PATHS['tv_shelf_horizontal']\n"
            "    # browse_client = 'android_vr'\n"
            "    # browse_paths = client.JSON_PATHS['vr_shelf']\n"
            "\n"
            "    json_data = function_cache.run(\n"
            "        client.get_browse_items,\n"
            "        function_cache.ONE_HOUR,\n"
            "        _refresh=refresh,\n"
            "        browse_id=browse_id,\n"
            "        client=browse_client,\n"
            "        do_auth=True,\n"
            "        page_token=params.get('page_token'),\n"
            "        click_tracking=params.get('click_tracking'),\n"
            "        visitor=params.get('visitor'),\n"
            "        json_path=browse_paths,\n"
            "    )\n"
            "    if not json_data:\n"
            "        return False, None\n"
            "\n"
            "    filler = partial(\n"
            "        function_cache.run,\n"
            "        client.get_browse_items,\n"
            "        function_cache.ONE_HOUR,\n"
            "        _refresh=refresh,\n"
            "        browse_id=browse_id,\n"
            "        client=browse_client,\n"
            "        do_auth=True,\n"
            "        json_path=browse_paths,\n"
            "    )\n"
            "    json_data['_pre_filler'] = filler\n"
            "    json_data['_post_filler'] = filler\n"
            "\n"
            "    result = v3.response_to_items(\n"
            "        provider,\n"
            "        context,\n"
            "        json_data,\n"
            "        allow_duplicates=False,\n"
            "    )\n"
            "    options = {\n"
            "        provider.CONTENT_TYPE: {\n"
            "            'content_type': CONTENT.VIDEO_CONTENT,\n"
            "            'sub_type': None,\n"
            "            'category_label': None,\n"
            "        },\n"
            "    }\n"
            "    return result, options"
        ),
        (
            "def _get_browse_data(context, client, browse_id='FEwhat_to_watch'"
            ",\n"
            "                     browse_paths=None):\n"
            "    function_cache = context.get_function_cache()\n"
            "    refresh = context.refresh_requested()\n"
            "    params = context.get_params()\n"
            "\n"
            "    browse_client = 'tv'\n"
            "    if browse_paths is None:\n"
            "        browse_paths = client.JSON_PATHS['tv_shelf_horizontal']\n"
            "    # browse_client = 'android_vr'\n"
            "    # browse_paths = client.JSON_PATHS['vr_shelf']\n"
            "\n"
            "    json_data = function_cache.run(\n"
            "        client.get_browse_items,\n"
            "        function_cache.ONE_HOUR,\n"
            "        _refresh=refresh,\n"
            "        browse_id=browse_id,\n"
            "        client=browse_client,\n"
            "        do_auth=True,\n"
            "        page_token=params.get('page_token'),\n"
            "        click_tracking=params.get('click_tracking'),\n"
            "        visitor=params.get('visitor'),\n"
            "        json_path=browse_paths,\n"
            "    )\n"
            "    if not json_data:\n"
            "        return None\n"
            "\n"
            "    filler = partial(\n"
            "        function_cache.run,\n"
            "        client.get_browse_items,\n"
            "        function_cache.ONE_HOUR,\n"
            "        _refresh=refresh,\n"
            "        browse_id=browse_id,\n"
            "        client=browse_client,\n"
            "        do_auth=True,\n"
            "        json_path=browse_paths,\n"
            "    )\n"
            "    json_data['_pre_filler'] = filler\n"
            "    json_data['_post_filler'] = filler\n"
            "\n"
            "    return json_data\n"
            "\n"
            "\n"
            "class _SelectedTvTabs(object):\n"
            "    # Stable repr keeps FunctionCache keys independent of a proce"
            "ss address.\n"
            "    def __repr__(self):\n"
            "        return '_SelectedTvTabs()'\n"
            "\n"
            "    def __call__(self, tabs):\n"
            "        candidates = [tab for tab in tabs if isinstance(tab, dict"
            ")]\n"
            "        selected = [tab for tab in candidates\n"
            "                    if tab.get('tabRenderer', {}).get('selected')"
            " is True]\n"
            "        return selected or [tab for tab in candidates\n"
            "                            if tab.get('tabRenderer', {}).get('se"
            "lected') is not False]\n"
            "\n"
            "\n"
            "def _subscription_browse_paths(client):\n"
            "    browse_paths = dict(client.JSON_PATHS['tv_shelf_horizontal'])"
            "\n"
            "    prefix = ('contents', 'tvBrowseRenderer', 'content')\n"
            "    secondary_nav = prefix + (\n"
            "        'tvSecondaryNavRenderer', 'sections', slice(None), None,\n"
            "        'tvSecondaryNavSectionRenderer', 'tabs', _SelectedTvTabs("
            "),\n"
            "        slice(None), None, 'tabRenderer', 'content',\n"
            "    )\n"
            "    for name in ('items', 'continuation'):\n"
            "        original_path = browse_paths[name]\n"
            "        if original_path[:len(prefix)] != prefix:\n"
            "            raise ValueError('Unexpected TV shelf JSON path')\n"
            "        browse_paths[name] = ((\n"
            "            original_path,\n"
            "            secondary_nav + original_path[len(prefix):],\n"
            "        ),)\n"
            "    return browse_paths\n"
            "\n"
            "\n"
            "def _process_recommendations(provider, context, client):\n"
            "    json_data = _get_browse_data(context, client)\n"
            "    if not json_data:\n"
            "        return False, None\n"
            "\n"
            "    result = v3.response_to_items(\n"
            "        provider,\n"
            "        context,\n"
            "        json_data,\n"
            "        allow_duplicates=False,\n"
            "    )\n"
            "    options = {\n"
            "        provider.CONTENT_TYPE: {\n"
            "            'content_type': CONTENT.VIDEO_CONTENT,\n"
            "            'sub_type': None,\n"
            "            'category_label': None,\n"
            "        },\n"
            "    }\n"
            "    return result, options"
        ),
    ),
    (
        ("    if feed_type not in _feed_types:\n        feed_type = 'videos'\n\n"),
        (
            "    if feed_type not in _feed_types:\n"
            "        feed_type = 'videos'\n"
            "\n"
            "    use_browse_feed = (\n"
            "        client.logged_in and not client.v3_api_available()\n"
            "        and not filtered and feed_type == 'videos'\n"
            "    )\n"
            "\n"
        ),
    ),
    (
        (
            "        json_data = client.get_my_subscriptions(\n"
            "            page_token=context.get_param('page', 1),\n"
            "            do_filter=filtered,\n"
            "            feed_type=feed_type,\n"
            "            refresh=refresh,\n"
            "            force_cache=(not refresh\n"
            "                         and refresh is not False\n"
            "                         and refresh is not None),\n"
            "            progress_dialog=progress_dialog,\n"
            "        )\n"
            "        if not json_data:\n"
            "            return False, None\n"
            "\n"
            "        filler = partial(\n"
            "            client.get_my_subscriptions,\n"
            "            do_filter=filtered,\n"
            "            feed_type=feed_type,\n"
            "            refresh=refresh,\n"
            "            force_cache=True,\n"
            "            progress_dialog=progress_dialog,\n"
            "        )\n"
            "        json_data['_post_filler'] = filler\n"
            "\n"
        ),
        (
            "        if use_browse_feed:\n"
            "            json_data = _get_browse_data(\n"
            "                context, client, browse_id='FEsubscriptions',\n"
            "                browse_paths=_subscription_browse_paths(client),\n"
            "            )\n"
            "        else:\n"
            "            json_data = client.get_my_subscriptions(\n"
            "                page_token=context.get_param('page', 1),\n"
            "                do_filter=filtered,\n"
            "                feed_type=feed_type,\n"
            "                refresh=refresh,\n"
            "                force_cache=(not refresh\n"
            "                             and refresh is not False\n"
            "                             and refresh is not None),\n"
            "                progress_dialog=progress_dialog,\n"
            "            )\n"
            "        if not json_data:\n"
            "            return False, None\n"
            "\n"
            "        if not use_browse_feed:\n"
            "            filler = partial(\n"
            "                client.get_my_subscriptions,\n"
            "                do_filter=filtered,\n"
            "                feed_type=feed_type,\n"
            "                refresh=refresh,\n"
            "                force_cache=True,\n"
            "                progress_dialog=progress_dialog,\n"
            "            )\n"
            "            json_data['_post_filler'] = filler\n"
            "\n"
        ),
    ),
    (NOTICE_ANCHOR, NOTICE_ANCHOR + "\n" + SPECIALS_NOTICE),
) + SPECIALIZED["SPECIALS_PATCHES"]


PLAYER_TARGET = (
    "plugin.video.youtube/resources/lib/youtube_plugin/youtube/client/player_client.py"
)
PLAYER_BEFORE_SHA256 = (
    "29c5a3585b61f10870c98c71043c79ed8e288d769749340c82875f40961c97ac"
)
PLAYER_AFTER_SHA256 = "743874861e3df26094fcc3f077f6fbd860237f84dec10aa7d627213a88425077"
PLAYER_BEFORE = (
    "            if use_adaptive:\n"
    "                _streams = response['adaptive_fmts']\n"
)
PLAYER_AFTER = (
    "            if (use_adaptive\n"
    "                    and response['client'].get('_use_adaptive', T"
    "rue)):\n"
    "                _streams = response['adaptive_fmts']\n"
)
PLAYER_NOTICE = (
    "    Local modifications 2026-11-29: honor each client adaptive el"
    "igibility\n"
    "    during progressive fallback, preserving its progressive and H"
    "LS streams.\n"
)


RESOURCE_TARGET = (
    "plugin.video.youtube/resources/lib/youtube_plugin/"
    "youtube/helper/resource_manager.py"
)
RESOURCE_BEFORE_SHA256 = (
    "e8c2bd0c5e573f35c24db5f3a022d5c232302fcf6e1ce12c6fd62bf334b04e90"
)
RESOURCE_AFTER_SHA256 = (
    "0d1f74cdfd7ed4e4d39aa782e7cb3ac7325ef51365fca17ed0088e674bbb922d"
)
RESOURCE_NOTICE = (
    "    Local modifications 2026-11-29: preserve authenticated virtual"
    " lists\n"
    "    and browse the signed-in library without a personal Data API k"
    "ey.\n"
    "    Merge fresh partial metadata without downgrading complete cach"
    "e rows.\n"
)
RESOURCE_PATCHES = (
    (
        (
            "                    if v3_api_available else\n"
            "                    client.get_browse_items(\n"
        ),
        (
            "                    if (v3_api_available\n"
            "                        or playlist_id.upper() "
            "in client._VIRTUAL_LISTS) else\n"
            "                    client.get_browse_items(\n"
        ),
    ),
    (
        (
            "                        response_type='playlistItems',\n"
            "                        client='tv',\n"
            "                        json_path=client.JSON_PATHS['tv_playlist'],\n"
        ),
        (
            "                        response_type='playlistItems',\n"
            "                        client='tv',\n"
            "                        do_auth=client.logged_in,\n"
            "                        json_path=client.JSON_PATHS['tv_playlist'],\n"
        ),
    ),
    (
        (
            "    def get_related_playlists(self, channel_id, defer_cache=False):\n"
            "        result = self.get_channels("
            "(channel_id,), defer_cache=defer_cache)\n"
        ),
        (
            "    def get_related_playlists(self, channel_id, defer_cache=False):\n"
            "        if channel_id == 'mine' and not self._client.v3_api_available():\n"
            "            return None\n"
            "        result = self.get_channels("
            "(channel_id,), defer_cache=defer_cache)\n"
        ),
    ),
    (
        (
            "    def get_my_playlists(self, channel_id,"
            " page_token, defer_cache=False):\n"
            "        result = self._client.get_playlists_of_channel("
            "channel_id, page_token)\n"
        ),
        (
            "    def get_my_playlists(self, channel_id,"
            " page_token, defer_cache=False):\n"
            "        client = self._client\n"
            "        if channel_id == 'mine' and not client.v3_api_available():\n"
            "            if not client.logged_in:\n"
            "                return None\n"
            "            result = client.get_browse_items(\n"
            "                browse_id='FEplaylist_aggregation',\n"
            "                client='tv',\n"
            "                do_auth=True,\n"
            "                page_token=page_token,\n"
            "                response_type='playlists',\n"
            "                json_path=client.JSON_PATHS['tv_grid'],\n"
            "            )\n"
            "        else:\n"
            "            result = client.get_playlists_of_channel("
            "channel_id, page_token)\n"
        ),
    ),
    (NOTICE_ANCHOR, NOTICE_ANCHOR + "\n" + RESOURCE_NOTICE),
) + SPECIALIZED["RESOURCE_PATCHES"]


BEFORE_MEMBER_SHA256S = {
    TARGET: BEFORE_SHA256,
    PLAYER_TARGET: PLAYER_BEFORE_SHA256,
    SPECIALS_TARGET: SPECIALS_BEFORE_SHA256,
    RESOURCE_TARGET: RESOURCE_BEFORE_SHA256,
    DATA_TARGET: SPECIALIZED["DATA_BEFORE_SHA256"],
    PROVIDER_TARGET: SEARCH["PROVIDER_BEFORE_SHA256"],
    UTILS_TARGET: SPECIALIZED["UTILS_BEFORE_SHA256"],
}
AFTER_MEMBER_SHA256S = {
    TARGET: AFTER_SHA256,
    PLAYER_TARGET: PLAYER_AFTER_SHA256,
    SPECIALS_TARGET: SPECIALS_AFTER_SHA256,
    RESOURCE_TARGET: RESOURCE_AFTER_SHA256,
    DATA_TARGET: SEARCH["DATA_AFTER_SHA256"],
    PROVIDER_TARGET: SEARCH["PROVIDER_AFTER_SHA256"],
    UTILS_TARGET: SPECIALIZED["UTILS_AFTER_SHA256"],
}


def digest(data: bytes) -> str:
    """Return a content identifier for public upstream source or artifacts."""
    return hashlib.sha256(data).hexdigest()


def repaired_source(data: bytes) -> bytes:
    """Require the pinned preimage, both exact fixes and the dated change notice."""
    if digest(data) != BEFORE_SHA256:
        message = "The installed-source preimage is not the pinned 7.4.4 release"
        raise ValueError(message)
    source = data.decode("utf-8")
    if source.count(BEFORE) != 1:
        message = "The Android VR profile anchor is not unique"
        raise ValueError(message)
    source = source.replace(BEFORE, AFTER, 1)
    if source.count(PARSER_BEFORE) != 1:
        message = "The first-match traversal anchor is not unique"
        raise ValueError(message)
    source = source.replace(PARSER_BEFORE, PARSER_AFTER, 1)
    if source.count(NOTICE_ANCHOR) != 1:
        message = "The license notice anchor is not unique"
        raise ValueError(message)
    result = source.replace(
        NOTICE_ANCHOR, NOTICE_ANCHOR + "\n" + CHANGE_NOTICE, 1
    ).encode("utf-8")
    if digest(result) != AFTER_SHA256:
        message = (
            "The repaired source differs from the reviewed fixes and change notice"
        )
        raise ValueError(message)
    return result


def repaired_specials_source(data: bytes) -> bytes:
    """Require exact subscription routing changes and the dated GPL notice."""
    if digest(data) != SPECIALS_BEFORE_SHA256:
        message = "Subscriptions helper is not the pinned 7.4.4 release"
        raise ValueError(message)
    source = data.decode("utf-8")
    for before, after in SPECIALS_PATCHES:
        if source.count(before) != 1:
            message = "A subscription routing source anchor is not unique"
            raise ValueError(message)
        source = source.replace(before, after, 1)
    result = source.encode("utf-8")
    if digest(result) != SPECIALS_AFTER_SHA256:
        message = "Subscriptions helper differs from the reviewed repair"
        raise ValueError(message)
    return result


def repaired_player_source(data: bytes) -> bytes:
    """Keep disabled adaptive media out of the progressive fallback too."""
    if digest(data) != PLAYER_BEFORE_SHA256:
        message = "Player source is not the pinned 7.4.4 release"
        raise ValueError(message)
    source = data.decode("utf-8")
    if source.count(PLAYER_BEFORE) != 1 or source.count(NOTICE_ANCHOR) != 1:
        message = "A player repair source anchor is not unique"
        raise ValueError(message)
    result = (
        source.replace(PLAYER_BEFORE, PLAYER_AFTER, 1)
        .replace(NOTICE_ANCHOR, NOTICE_ANCHOR + "\n" + PLAYER_NOTICE, 1)
        .encode("utf-8")
    )
    if digest(result) != PLAYER_AFTER_SHA256:
        message = "Player source differs from the reviewed fallback repair"
        raise ValueError(message)
    return result


def repaired_resource_source(data: bytes) -> bytes:
    """Preserve personal routes and fresh partial browse metadata in the cache."""
    if digest(data) != RESOURCE_BEFORE_SHA256:
        message = "Resource manager is not the pinned 7.4.4 release"
        raise ValueError(message)
    source = data.decode("utf-8")
    for before, after in RESOURCE_PATCHES:
        if source.count(before) != 1:
            message = "A personal playlist routing source anchor is not unique"
            raise ValueError(message)
        source = source.replace(before, after, 1)
    result = source.encode("utf-8")
    if digest(result) != RESOURCE_AFTER_SHA256:
        message = "Resource manager differs from the reviewed personal repair"
        raise ValueError(message)
    return result


def repaired_data_source(data: bytes) -> bytes:
    """Compose search with the exact reviewed typed-browse source."""
    browse_source = SPECIALIZED["repaired_data_source"](data)
    return SPECIALIZED["repaired_source"](
        browse_source,
        SEARCH["DATA_BEFORE_SHA256"],
        SEARCH["DATA_AFTER_SHA256"],
        SEARCH["DATA_PATCHES"],
    )


def repaired_provider_source(data: bytes) -> bytes:
    """Use native server pagination only for the marked TV search response."""
    return SPECIALIZED["repaired_source"](
        data,
        SEARCH["PROVIDER_BEFORE_SHA256"],
        SEARCH["PROVIDER_AFTER_SHA256"],
        SEARCH["PROVIDER_PATCHES"],
    )


def write_archive(
    original: zipfile.ZipFile, changed: dict[str, bytes], destination: Path
) -> None:
    """Publish a complete ZIP atomically; preserve an existing destination."""
    with tempfile.NamedTemporaryFile(
        dir=destination.parent, prefix=".youtube-repair-", suffix=".zip", delete=False
    ) as stream:
        temporary = Path(stream.name)
        try:
            with zipfile.ZipFile(stream, "w") as repaired:
                repaired.comment = original.comment
                for entry in original.infolist():
                    payload = (
                        changed[entry.filename]
                        if entry.filename in changed
                        else original.read(entry)
                    )
                    repaired.writestr(copy(entry), payload)
            stream.flush()
            os.fsync(stream.fileno())
            os.link(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)


def build(source_zip: Path, output_directory: Path) -> dict[str, object]:
    """Preserve every other archive member and all upstream license bytes."""
    original_bytes = source_zip.read_bytes()
    if digest(original_bytes) != UPSTREAM_SHA256:
        message = "Upstream release archive checksum mismatch"
        raise ValueError(message)
    output_directory.mkdir(parents=True, exist_ok=True)
    destination = (
        output_directory / "plugin.video.youtube-7.4.4-local-repair-20261206.zip"
    )
    if destination.exists():
        message = "Refusing to overwrite an existing repair artifact"
        raise FileExistsError(message)
    with zipfile.ZipFile(io.BytesIO(original_bytes)) as original:
        names = original.namelist()
        if len(names) != len(set(names)):
            message = "The release contains duplicate archive members"
            raise ValueError(message)
        original.read("plugin.video.youtube/LICENSES/GPL-2.0-only")
        changed = {
            TARGET: repaired_source(original.read(TARGET)),
            PLAYER_TARGET: repaired_player_source(original.read(PLAYER_TARGET)),
            SPECIALS_TARGET: repaired_specials_source(original.read(SPECIALS_TARGET)),
            RESOURCE_TARGET: repaired_resource_source(original.read(RESOURCE_TARGET)),
            DATA_TARGET: repaired_data_source(original.read(DATA_TARGET)),
            PROVIDER_TARGET: repaired_provider_source(original.read(PROVIDER_TARGET)),
            UTILS_TARGET: repaired_utils_source(original.read(UTILS_TARGET)),
        }
        before_hashes = {name: digest(original.read(name)) for name in changed}
        after_hashes = {name: digest(data) for name, data in changed.items()}
        if (
            before_hashes != BEFORE_MEMBER_SHA256S
            or after_hashes != AFTER_MEMBER_SHA256S
        ):
            message = "Changed members do not match the reviewed source maps"
            raise ValueError(message)
        write_archive(original, changed, destination)
    receipt = {
        "upstream_url": UPSTREAM_URL,
        "upstream_archive_sha256": UPSTREAM_SHA256,
        "upstream_pr": UPSTREAM_PR,
        "upstream_commit": UPSTREAM_COMMIT,
        "license": "GPL-2.0-only",
        "local_change_date": "2026-12-06",
        "local_change_notice": CHANGE_NOTICE.strip(),
        "python_version": sys.version,
        "zlib_runtime_version": zlib.ZLIB_RUNTIME_VERSION,
        "changed_members": [name for name in names if name in changed],
        "before_member_sha256s": before_hashes,
        "after_member_sha256s": after_hashes,
        "subscription_change_notice": SPECIALS_NOTICE.strip(),
        "player_change_notice": PLAYER_NOTICE.strip(),
        "personal_playlist_change_notice": RESOURCE_NOTICE.strip(),
        "browse_metadata_change_notice": SPECIALIZED["DATA_NOTICE"].strip(),
        "video_metadata_change_notice": SPECIALIZED["UTILS_NOTICE"].strip(),
        "search_data_change_notice": SEARCH["DATA_NOTICE"].strip(),
        "search_provider_change_notice": SEARCH["PROVIDER_NOTICE"].strip(),
        "artifact_name": destination.name,
        "artifact_sha256": digest(destination.read_bytes()),
        "scope": (
            "Exclude Android VR adaptive media from DASH and fallback; preserve "
            "scalar first-match defaults "
            "and authentication; read subscriptions, virtual lists and the signed-in "
            "playlist library without a personal API key; retain typed specialized "
            "feeds, partial cache metadata and bounded server continuation; "
            "use the existing TV client for default video search without a key"
        ),
    }
    (output_directory / "repair-provenance.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
    )
    return receipt


def main() -> None:
    """Build a private candidate artifact; deployment is a separate guarded action."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-zip", required=True, type=Path)
    parser.add_argument("--output-directory", required=True, type=Path)
    arguments = parser.parse_args()
    os.umask(0o077)
    started = time.monotonic()
    with tempfile.NamedTemporaryFile(
        mode="w", prefix="kodi-youtube-repair-builder-", suffix=".log", delete=False
    ) as log:
        event = {
            "at": datetime.now(UTC).isoformat(),
            "stage": "start",
            "command": "build_pinned_official_youtube_repair",
            "private_log": log.name,
        }
        log.write(json.dumps(event) + "\n")
        log.flush()
        print(json.dumps(event), file=sys.stderr, flush=True)  # noqa: T201 - keep machine-readable stdout for the artifact receipt.
        return_code = 1
        try:
            receipt = build(arguments.source_zip, arguments.output_directory)
            log.write(json.dumps(receipt, indent=2) + "\n")
            print(json.dumps(receipt))  # noqa: T201 - intentional artifact receipt on this CLI.
            return_code = 0
        except Exception as error:
            failure = {
                "at": datetime.now(UTC).isoformat(),
                "stage": "failure",
                "error_type": type(error).__name__,
                "errno": getattr(error, "errno", None),
                "trace": [
                    {
                        "file": Path(frame.filename).name,
                        "line": frame.lineno,
                        "function": frame.name,
                    }
                    for frame in traceback.extract_tb(error.__traceback__)
                ],
            }
            log.write(json.dumps(failure) + "\n")
            log.flush()
            print(json.dumps(failure), file=sys.stderr, flush=True)  # noqa: T201 - sanitized error detail; no source contents or credential values.
            raise
        finally:
            completion = {
                "at": datetime.now(UTC).isoformat(),
                "stage": "complete",
                "return_code": return_code,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "private_log": log.name,
            }
            log.write(json.dumps(completion) + "\n")
            log.flush()
            print(json.dumps(completion), file=sys.stderr, flush=True)  # noqa: T201 - report completion and the private log on success or failure.


if __name__ == "__main__":
    main()
