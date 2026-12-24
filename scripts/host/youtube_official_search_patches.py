# Copyright (C) 2026 alex-mextner
"""Exact default-search deltas for the existing pinned official addon."""

from __future__ import annotations

DATA_BEFORE_SHA256 = "18c1f9976606f01a7aa6c66fbed03be812f38ba5a4b58e2f49648259aa0f2ed6"
DATA_AFTER_SHA256 = "d658a04acfa1e881b192e7a3174ca4222cf25f4022fb4c0ededfa8c25ffc8a19"
PROVIDER_TARGET = (
    "plugin.video.youtube/resources/lib/youtube_plugin/youtube/provider.py"
)
PROVIDER_BEFORE_SHA256 = (
    "7cc8c4c161cde7d5abfc2d2fef440e784c1b51635f9e64739feaa779035e958a"
)
PROVIDER_AFTER_SHA256 = (
    "97e89428aeb5843ffe9cfd5833162594c710f23a3fcb70cb4412674743382cfe"
)

DATA_NOTICE = (
    "    Local modifications 2026-12-06: use the existing TV client for default\n"
    "    video searches without a personal API key; normalize selected playback\n"
    "    commands and retain server cursors. Explicit filters keep the Data API.\n"
)
PROVIDER_NOTICE = (
    "    Local modifications 2026-12-06: preserve native opaque continuation for\n"
    "    TV search, including empty or fully filtered pages, without extra requests.\n"
)

SEARCH_METHODS = """    @staticmethod
    def _tv_search_text(value):
        if isinstance(value, string_type):
            return value
        if not isinstance(value, dict):
            return ''
        for key in ('content', 'simpleText'):
            text = value.get(key)
            if isinstance(text, string_type):
                return text
        runs = value.get('runs')
        if not isinstance(runs, list):
            return ''
        return ''.join(run['text'] for run in runs
                       if isinstance(run, dict)
                       and isinstance(run.get('text'), string_type))

    def _tv_search_video(self, row):
        lockup = self.json_traverse(row, ('lockupViewModel',))
        if not isinstance(lockup, dict):
            return None
        command = self.json_traverse(lockup, (
            'rendererContext', 'commandContext', 'onTap', 'innertubeCommand',
        ))
        watch_id = self.json_traverse(command, ('watchEndpoint', 'videoId'))
        reel_id = self.json_traverse(command, ('reelWatchEndpoint', 'videoId'))
        video_id = watch_id or reel_id
        if not isinstance(video_id, string_type) or not video_id:
            return None
        title = self._tv_search_text(self.json_traverse(lockup, (
            'metadata', 'lockupMetadataViewModel', 'title',
        )))
        thumbnails = self.json_traverse(lockup, (
            'contentImage', 'thumbnailViewModel', 'image', 'sources',
        ))
        if not isinstance(thumbnails, list):
            thumbnails = []
        snippet = {
            'title': title,
            'channelId': None,
            'thumbnails': [
                image for image in thumbnails
                if isinstance(image, dict)
                and isinstance(image.get('url'), string_type)
            ],
            'isShort': bool(reel_id and reel_id == video_id),
        }
        overlays = self.json_traverse(lockup, (
            'contentImage', 'thumbnailViewModel', 'overlays',
        ))
        if isinstance(overlays, list):
            for overlay in overlays:
                badges = self.json_traverse(overlay, (
                    'thumbnailBottomOverlayViewModel', 'badges',
                ))
                if not isinstance(badges, list):
                    continue
                for badge in badges:
                    style = self.json_traverse(badge, (
                        'thumbnailBadgeViewModel', 'badgeStyle',
                    ))
                    if not isinstance(style, string_type):
                        continue
                    broadcast = {
                        'THUMBNAIL_OVERLAY_BADGE_STYLE_LIVE': 'live',
                        'THUMBNAIL_OVERLAY_BADGE_STYLE_UPCOMING': 'upcoming',
                        'THUMBNAIL_OVERLAY_BADGE_STYLE_DEFAULT': 'none',
                    }.get(style)
                    if broadcast:
                        snippet['liveBroadcastContent'] = broadcast
                        break
                if 'liveBroadcastContent' in snippet:
                    break
        return {
            'kind': 'youtube#video', 'id': video_id, '_partial': True,
            'snippet': snippet,
        }

    def _search_tv(self, params):
        token = params.get('pageToken')
        payload = ({'continuation': token} if token else
                   {'query': params.get('q', '')})
        response = self.api_request(
            'tv', 'POST', path='search', post_data=payload,
            do_auth=self.logged_in,
        )
        if not isinstance(response, dict) or not response:
            return None
        section = self.json_traverse(response, (
            'continuationContents', 'sectionListContinuation',
        )) if token else self.json_traverse(response, (
            'contents', 'sectionListRenderer',
        ))
        sections = section.get('contents') if isinstance(section, dict) else None
        if not isinstance(sections, list):
            sections = []
        items, seen = [], set()
        continuation = None
        for section in sections:
            shelf = self.json_traverse(section, (
                'shelfRenderer', 'content', 'horizontalListRenderer',
            ))
            if not isinstance(shelf, dict):
                continue
            rows = shelf.get('items')
            if isinstance(rows, list):
                for row in rows:
                    item = self._tv_search_video(row)
                    if item and item['id'] not in seen:
                        seen.add(item['id'])
                        items.append(item)
            cursors = shelf.get('continuations')
            if continuation is None and isinstance(cursors, list):
                for cursor in cursors:
                    candidate = self.json_traverse(cursor, ('nextContinuationData',))
                    value = (candidate.get('continuation')
                             if isinstance(candidate, dict) else None)
                    if isinstance(value, string_type) and value:
                        continuation = candidate
                        break
        result = {
            'kind': 'youtube#videoListResponse',
            'items': items,
            '_tv_search': True,
        }
        if continuation:
            result['nextPageToken'] = continuation['continuation']
            tracking = continuation.get('clickTrackingParams')
            if isinstance(tracking, string_type) and tracking:
                result['clickTracking'] = tracking
        visitor = self.json_traverse(response, ('responseContext', 'visitorData'))
        if isinstance(visitor, string_type) and visitor:
            result['visitorData'] = visitor
        return result

"""

DATA_PATCHES = (
    (
        "    metadata for opted-in TV browse paths, including empty-page cursors.\n",
        "    metadata for opted-in TV browse paths, including empty-page cursors.\n"
        "\n" + DATA_NOTICE,
    ),
    (
        "    def search_with_params(self,\n",
        SEARCH_METHODS + "    def search_with_params(self,\n",
    ),
    (
        """        settings = self._context.get_settings()

        # prepare default params
""",
        """        settings = self._context.get_settings()
        # TV search supports only an unfiltered default video query. Explicit
        # safety/filter options must retain the original Data API semantics.
        tv_params = {key: value for key, value in params.items() if value}
        if (not self.v3_api_available()
                and not kwargs
                and settings.safe_search() in ('moderate', 'none')
                and 'safeSearch' not in params
                and tv_params.get('type') == 'video'
                and not (set(tv_params) - {'q', 'type', 'pageToken'})):
            return tv_params, self._search_tv(tv_params)

        # prepare default params
""",
    ),
)

PROVIDER_PATCHES = (
    (
        "    See LICENSES/GPL-2.0-only for more information.\n",
        "    See LICENSES/GPL-2.0-only for more information.\n\n" + PROVIDER_NOTICE,
    ),
    ("    HIDE_MEMBERS,\n", "    HIDE_MEMBERS,\n    HIDE_NEXT_PAGE,\n"),
    ("    NewSearchItem,\n", "    NewSearchItem,\n    NextPageItem,\n"),
    (
        """        result.extend(v3.response_to_items(
            self, context, json_data,
            item_filter={
                'live_folder': True,
            } if event_type else {
                'live': False,
            },
        ))
        return result, options
""",
        """        tv_search = json_data.get('_tv_search') is True
        videos = v3.response_to_items(
            self, context, json_data,
            process_next_page=not tv_search,
            item_filter={
                'live_folder': True,
            } if event_type else {
                'live': False,
            },
        )
        result.extend(videos)
        if tv_search:
            token = json_data.get('nextPageToken')
            if (token and token != page_token
                    and not params.get(HIDE_NEXT_PAGE)):
                next_params = dict(
                    params,
                    page=(params.get(PAGE) or 1) + 1,
                    page_token=token,
                    next_page_token=True,
                    exclude=[item.video_id for item in videos
                             if getattr(item, 'video_id', None)],
                )
                if json_data.get('visitorData'):
                    next_params['visitor'] = json_data['visitorData']
                if json_data.get('clickTracking'):
                    next_params['click_tracking'] = json_data['clickTracking']
                result.append(NextPageItem(context, next_params))
        return result, options
""",
    ),
)
