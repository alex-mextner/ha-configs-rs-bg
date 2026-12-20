# Copyright (c) 2026 Ultra. All rights reserved.
"""Thin authenticated bridge adapter for the independently owned video queue."""

from __future__ import annotations

import importlib.util
import os
import threading
import time
from pathlib import Path
from typing import Any


class DownloadBridge:
    """Keep download lifecycle wiring separate from host and projector actions."""

    def __init__(
        self,
        media_controller: Any,
        torrents: Any,
        filesystem: Any,
        error: type[Exception],
        audit: Any,
    ) -> None:
        """Retain trusted host callbacks without starting a downloader."""
        self.media_controller = media_controller
        self.torrents = torrents
        self.filesystem = filesystem
        self.error = error
        self.audit = audit
        self.downloads = None
        self.lock = threading.Lock()

    def ingest(self, path: Path, metadata: dict[str, Any]) -> None:
        """Register verified output through the existing media controller."""
        kind = "series" if metadata.get("media_type") == "series" else "movies"
        result = self.media_controller().add_local(
            [path], kind, deadline=time.monotonic() + 5, download_source=metadata
        )
        if result.get("errors") or not result.get("linked_count"):
            message = "video_library_pending"
            raise self.error(message)

    def torrent_reservation(self) -> int:
        """Count remaining active native payload on the same verified media disk."""
        controller = self.media_controller()
        directory = Path(
            os.environ.get(
                "HA_MEDIA_DOWNLOAD_DIR", str(Path.home() / "Downloads/Online")
            )
        )
        device = self.filesystem(directory)
        return sum(
            controller.catalog.wanted_remaining(row)
            for row in self.torrents(timeout=3)
            if row.get("status") != 0 and self.filesystem(row["downloadDir"]) == device
        )

    def reserved_for(self, path: str) -> int:
        """Read immutable reservations without taking the mutable-state lock."""
        if self.downloads is None:
            return 0
        try:
            return self.downloads.reserved_for(path)
        except (OSError, RuntimeError, ValueError):
            message = "video_capacity_unavailable"
            raise self.error(message) from None

    def controller(self) -> Any:
        """Lazily construct one queue sharing the existing media capacity lock."""
        with self.lock:
            if self.downloads is None:
                spec = importlib.util.spec_from_file_location(
                    "ha_media_downloads",
                    Path(__file__).with_name("ha_media_downloads.py"),
                )
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                media = self.media_controller()
                media.external_reservation = self.reserved_for
                self.downloads = module.MediaDownloads(
                    Path.home() / ".local/state/ha-media-downloads",
                    Path(
                        os.environ.get(
                            "HA_MEDIA_DOWNLOAD_DIR",
                            str(Path.home() / "Downloads/Online"),
                        )
                    ),
                    self.ingest,
                    capacity_lock=media.lock,
                    torrent_reservation=self.torrent_reservation,
                )
            return self.downloads

    def route(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Expose only bounded authenticated jobs and sanitized errors."""
        try:
            controller = self.controller()
            return getattr(controller, action)(payload)
        except Exception as exc:  # noqa: BLE001 - redact external service failures
            if type(exc).__name__ == "DownloadError":
                raise self.error(str(exc)) from None
            self.audit(
                "video_download_request",
                outcome="failed",
                error_class=type(exc).__name__,
            )
            message = "video_service_unavailable"
            raise self.error(message) from None

    def close(self) -> None:
        """Finish owned workers without preventing the catalogue lease cleanup."""
        if self.downloads is not None:
            try:
                self.downloads.close()
            except Exception as exc:  # noqa: BLE001 - preserve catalogue lease cleanup
                self.audit(
                    "video_shutdown",
                    outcome="flush_failed",
                    error_class=type(exc).__name__,
                )
