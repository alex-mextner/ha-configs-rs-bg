# Copyright (C) 2026 alex-mextner
"""Authenticated host HTTP dispatch shared by the standalone bridge."""

from __future__ import annotations

import hmac
import json
import logging
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler
from typing import Any

CAST_BODY_ROUTES = {
    ("POST", "/kodi/cast"),
    ("POST", "/kodi/cast/event"),
    ("POST", "/kodi/airplay"),
}
CAST_BODY_LIMIT = 32 * 1024
CAST_READ_TIMEOUT = 3


def _require_cast_body(*, condition: bool) -> None:
    if not condition:
        raise ValueError


def _read_cast_body(
    handler: BaseHTTPRequestHandler,
    error_type: type[Exception],
    *,
    message: str = "invalid_cast_body",
) -> dict[str, Any]:
    try:
        length = int(handler.headers.get("Content-Length", "0"))
        _require_cast_body(
            condition=0 < length <= CAST_BODY_LIMIT
            and not handler.headers.get("Transfer-Encoding")
        )
        handler.connection.settimeout(CAST_READ_TIMEOUT)
        raw = handler.rfile.read(length)
        _require_cast_body(condition=len(raw) == length)
        value = json.loads(raw)
        _require_cast_body(condition=isinstance(value, dict))
    except (ValueError, TypeError, OSError) as error:
        raise error_type(message) from error
    return value


def _send_result(handler: Any, route_key: tuple[str, str], result: Any) -> None:
    if route_key in {
        ("GET", "/kodi/youtube/manifest"),
        ("GET", "/kodi/cast/manifest"),
    }:
        handler.send_response(200)
        handler.send_header("Content-Type", "application/dash+xml")
        handler.send_header("Content-Length", str(len(result)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(result)
    else:
        handler.send_json(200, {"ok": True, **result})


def _unexpected_payload(path: str, error: Exception) -> tuple[int, dict[str, Any]]:
    if path.startswith(("/kodi/cast", "/kodi/airplay")):
        return 503, {"ok": False, "protocol": 1, "error": "cast_unavailable"}
    return 500, {"ok": False, "error": repr(error)}


def _log_request(handler: Any, fmt: str, args: tuple[Any, ...]) -> None:
    # No query string, request headers, body, stream URL, or credential in logs.
    """Log only the method, path, client address, and status."""
    status = args[1] if len(args) > 1 and fmt.startswith('"%s"') else "event"
    try:
        path = urllib.parse.urlsplit(getattr(handler, "path", "")).path
    except ValueError:
        path = "<invalid>"
    client = getattr(handler, "client_address", ("unknown",))[0]
    logging.getLogger("ha-host-actions").info(
        "%s %s %s status=%s",
        client,
        getattr(handler, "command", "invalid"),
        path,
        status,
    )


def _dispatch(
    handler: Any,
    host: dict[str, Any],
    route_key: tuple[str, str],
    route: Any,
    query: str,
) -> tuple[int, str | None]:
    """Preserve core route responses and bound only the new media protocols."""
    if route_key == ("POST", "/media/ambient/order"):
        body = _read_cast_body(
            handler, host["InvalidInput"], message="invalid_ambient_body"
        )
        _send_result(handler, route_key, route(body))
        return 200, None
    response = host.get("_route_response")
    if response is not None and not route_key[1].startswith(
        ("/kodi/cast", "/kodi/airplay")
    ):
        return response.send(handler, route_key, route, query)
    if route_key in CAST_BODY_ROUTES:
        result = route(handler.read_cast_body())
    elif route_key in host["BODY_ROUTES"]:
        result = route(handler.read_json_body())
    elif route_key in host["QUERY_ROUTES"]:
        result = route(urllib.parse.parse_qs(query))
    else:
        result = route()
    _send_result(handler, route_key, result)
    return 200, None


def make_handler(host: dict[str, Any]) -> type[BaseHTTPRequestHandler]:
    """Bind the existing route namespace without freezing its injectable callbacks."""

    class Handler(BaseHTTPRequestHandler):
        """Serve the existing authenticated routes with sanitized audit records."""

        token = host["read_secret"](host["TOKEN_FILE"])

        def log_message(self, fmt: str, *args: Any) -> None:
            """Log the safe established request fields, even for malformed HTTP."""
            _log_request(self, fmt, args)

        def authorized(self) -> bool:
            """Compare the supplied host token with the configured credential."""
            supplied = self.headers.get("X-HA-Host-Token", "")
            if not self.token:
                return False
            return hmac.compare_digest(supplied, self.token)

        def send_json(self, status: int, payload: dict[str, Any]) -> None:
            """Write the unchanged UTF-8 JSON envelope."""
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode(
                "utf-8"
            )
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def read_json_body(self) -> dict[str, Any]:
            """Decode the existing optional object and preserve its error contract."""
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            if not raw:
                return {}
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                error_message = "JSON body must be an object"
                # Existing wire contract reports this ValueError as HTTP 500.
                raise ValueError(error_message)  # noqa: TRY004
            return parsed

        def read_cast_body(self) -> dict[str, Any]:
            """Read the bounded phone-only body contract."""
            return _read_cast_body(self, host["CastRejected"])

        def dispatch(
            self, route_key: tuple[str, str], route: Any, query: str
        ) -> tuple[int, str | None]:
            """Dispatch through the established or bounded phone response path."""
            return _dispatch(self, host, route_key, route, query)

        def handle_route(self) -> None:
            """Authorize, dispatch and audit with the established error statuses."""
            started = time.monotonic()
            url = urllib.parse.urlsplit(self.path)
            route_key = (self.command, url.path)
            route = host["ROUTES"].get(route_key)
            label = url.path if route is not None else "unknown"
            status, error_class = 500, None
            try:
                if route is None:
                    status = 404
                    self.send_json(status, {"ok": False, "error": "not_found"})
                    return
                if not self.authorized():
                    status = 403
                    self.send_json(status, {"ok": False, "error": "forbidden"})
                    return
                status = 200
                status, error_class = self.dispatch(route_key, route, url.query)
            except host.get("CastRejected", ()) as exc:
                status, error_class = 409, type(exc).__name__
                self.send_json(status, {"ok": False, "protocol": 1, "error": str(exc)})
            except host["ManifestError"] as exc:
                status, error_class = 404, type(exc).__name__
                self.send_json(status, {"ok": False, "error": str(exc)})
            except host["FireplaceError"] as exc:
                status, error_class = 503, type(exc).__name__
                endpoints = host.get("_fireplace_endpoints")
                proof = (
                    endpoints.failure_status()
                    if endpoints is not None
                    else {"state": "error"}
                )
                self.send_json(status, {**proof, "ok": False, "error": str(exc)})
            except host["KeyboardFailure"] as exc:
                status = 422 if exc.code == "invalid_input" else 409
                error_class = type(exc).__name__
                self.send_json(status, {"ok": False, "error": exc.code})
            except host["InvalidInput"] as exc:
                status, error_class = 400, type(exc).__name__
                self.send_json(status, {"ok": False, "error": str(exc)})
            except Exception as exc:  # noqa: BLE001 - sanitize new phone failures; retain legacy envelope.
                error_class = type(exc).__name__
                status, payload = _unexpected_payload(url.path, exc)
                self.send_json(status, payload)
            finally:
                host["_audit"](
                    "request",
                    route=label,
                    method=self.command,
                    status=status,
                    error_class=error_class,
                    elapsed_ms=round((time.monotonic() - started) * 1000),
                )

        def do_GET(self) -> None:
            """Dispatch the existing GET routes."""
            self.handle_route()

        def do_POST(self) -> None:
            """Dispatch the existing POST routes."""
            self.handle_route()

    return Handler
