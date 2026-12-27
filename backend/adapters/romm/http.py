"""Standalone HTTP client for the RomM API."""

import base64
import contextlib
import gzip
import http.client
import json
import logging
import os
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar, NoReturn

from adapters.romm.retry import RetryLadder, RetryListener
from domain.custom_headers import stored_custom_headers
from domain.header_value import no_header_can_carry
from lib.certifi_bundle import ca_bundle as _ca_bundle
from lib.errors import (
    DeviceWriteError,
    RommApiError,
    RommAuthError,
    RommClientError,
    RommConflictError,
    RommConnectionError,
    RommForbiddenError,
    RommNotFoundError,
    RommRateLimitedError,
    RommReportedServerError,
    RommServerError,
    RommSSLError,
    RommTimeoutError,
    RommUnprocessableEntityError,
    TokenHostMismatchError,
    TokenUnsendableError,
)
from lib.url_host import same_origin, without_userinfo
from models.cover import CoverRevalidation

_CONTENT_TYPE_JSON = "application/json"


def _could_not_be_built(exc: BaseException) -> bool:
    """Whether *exc* is ``urllib`` or ``http.client`` refusing to build a request.

    ``InvalidURL`` for an address ``http.client`` cannot read as a host and port,
    and a ``ValueError`` from ``urllib.request.Request`` or from a header value
    (``UnicodeEncodeError`` among them). Their text holds the request material
    they refused. ``json.JSONDecodeError`` and ``UnicodeDecodeError`` are
    ``ValueError`` too but say that an answer could not be read, and are not.
    """
    if isinstance(exc, json.JSONDecodeError | UnicodeDecodeError):
        return False
    return isinstance(exc, http.client.InvalidURL | ValueError)


def _on_device(operation, *args):
    """Run a file operation on a download's destination, its ``OSError`` raised as a :class:`DeviceWriteError`."""
    try:
        return operation(*args)
    except OSError as exc:
        raise DeviceWriteError(exc.errno, exc.strerror) from exc


class RommHttpAdapter:
    """Low-level HTTP client for RomM API requests.

    Parameters
    ----------
    settings:
        Shared settings dict (held by reference — mutations are visible here).
    logger:
        Logger instance.
    user_agent:
        Outgoing ``User-Agent`` header value — ``"<package name>/<version>"``,
        both from ``domain/identity.py`` (e.g. ``"romm-tender/1.2.3"``).
        Required because Cloudflare's Bot Fight Mode 403s the default
        ``Python-urllib`` UA before requests reach self-hosted RomM origins.
    on_retry:
        Optional :data:`RetryListener` invoked once per retry (before the
        backoff sleep) so the UI can surface "connecting… (attempt N/M)". A
        settable attribute, not a hard dependency: ``bootstrap`` wires the
        loop-threadsafe emit after construction (the loop/emit only exist at
        service-wiring time), and tests can pass a spy at construction.
    log_debug:
        The ``DebugLogger`` seam — the only route to a log line a user can
        actually read, since it is what the ``log_level`` setting gates. Required
        and keyword-only, like every other adapter taking this seam: a
        ``logger.debug`` fallback would reach nothing, so an omission would not
        degrade the trace but delete it.
    """

    _CONNECT_TIMEOUT = 30
    _READ_TIMEOUT = 60
    _DOWNLOAD_BLOCK_SIZE = 65536

    def __init__(
        self,
        settings: dict[str, Any],
        logger: logging.Logger,
        user_agent: str,
        on_retry: RetryListener | None = None,
        *,
        log_debug: Callable[[str], None],
    ) -> None:
        self._settings = settings
        self._logger = logger
        self._user_agent = user_agent
        self._retry = RetryLadder(logger, on_retry=on_retry)
        self._log_debug = log_debug
        self._logged_header_names: tuple[str, ...] | None = None

    @property
    def on_retry(self) -> RetryListener | None:
        """The per-retry listener the ladder fires — see :data:`RetryListener`.

        A property because the listener belongs to the ladder while the
        composition root assigns it on the adapter after construction.
        """
        return self._retry.on_retry

    @on_retry.setter
    def on_retry(self, listener: RetryListener | None) -> None:
        self._retry.on_retry = listener

    # ------------------------------------------------------------------
    # SSL / Auth helpers
    # ------------------------------------------------------------------

    def ssl_context(self) -> ssl.SSLContext:
        """SSL context for RomM connections. Respects user insecure toggle."""
        # create_default_context uses secure defaults (TLS 1.2+, cert verification).
        # S4423 is a false positive — Python 3.10+ defaults are safe.
        ctx = ssl.create_default_context(cafile=_ca_bundle())
        if self._settings.get("romm_allow_insecure_ssl", False):
            # Intentionally disabled for self-hosted RomM with self-signed certs.
            # User opts in via settings toggle with UI warning. (S5527, S4830)
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        return ctx

    def auth_header(self) -> str | None:
        """Bearer auth header value, or ``None`` when no Client API Token is stored.

        The token is host-bound: it is sent only to the server it was minted
        against. When a token is stored together with its minting origin
        (``romm_api_token_origin``) and that origin no longer matches the
        current ``romm_url`` origin, a :class:`TokenHostMismatchError` is raised
        instead of leaking the bearer to a wrong/hostile host (#1039). A legacy
        token minted before origin stamping (origin ``None``) is still attached,
        so existing installs keep working until their next sign-in stamps it.
        A token no header can carry raises :class:`TokenUnsendableError` before
        it is put on a request.

        Returning ``None`` lets callers omit the ``Authorization`` header on
        unauthenticated probes (fresh setup, before a token is minted). An empty
        ``Bearer `` value is malformed and some RomM versions 500 on it, which
        would deadlock first-time connection setup.
        """
        token = self._settings.get("romm_api_token") or ""
        if not token:
            return None
        origin = self._settings.get("romm_api_token_origin")
        if origin is not None and not same_origin(origin, self._settings.get("romm_url")):
            raise TokenHostMismatchError("Stored token was minted for a different server than the configured URL")
        if no_header_can_carry(token):
            raise TokenUnsendableError("Stored token holds a character no HTTP header can carry")
        return f"Bearer {token}"

    def _apply_origin_headers(self, req: urllib.request.Request) -> None:
        """Attach what EVERY request to the configured RomM origin carries.

        The user's configured proxy headers (#1822) and Tender's
        ``User-Agent`` — the two that do not depend on being signed in, so the
        sign-in requests carry them too: an authenticating proxy sits in front of
        sign-in as well, and without them the user cannot authenticate at all.

        The configured headers go on FIRST, so a name the validation somehow let
        through still cannot displace a header the adapter sets afterwards. They
        are read from the live settings dict at call time, the way ``romm_url``
        is: a value captured at construction would go stale the moment the user
        edits it. ``download_external`` deliberately does not call this — its
        host is a third-party CDN, not the RomM origin.
        """
        attached: list[str] = []
        for header in stored_custom_headers(self._settings.get("romm_custom_headers")):
            req.add_header(header.name, header.value)
            attached.append(header.name)
        self._log_attached_header_names(attached)
        req.add_header("User-Agent", self._user_agent)

    def _log_attached_header_names(self, attached: list[str]) -> None:
        """Record which custom headers go out, whenever that set changes.

        Names only: a value is the credential the proxy checks (#1822). This is
        the only place that can answer whether Tender attached anything at
        all — the first question a "my proxy still rejects me" report raises,
        and one nothing else on the machine can settle, since the request
        leaves over TLS and Tender is the last reader of its own headers.

        Logged on CHANGE rather than per request because this helper runs on
        every outgoing call: a library sync would otherwise write one identical
        line per request. The empty set is logged too — "nothing configured" is
        the answer that separates a mis-saved setting from a rejected one.

        It goes through the injected ``log_debug`` seam rather than
        ``logger.debug``, which reaches no log a user can read —
        ``host.logging_setup.configure_logging`` owns the root's level and why
        nothing moves it. The user's ``log_level`` setting gates this seam; it
        reaches ``logger.debug`` nowhere.
        """
        names = tuple(attached)
        if names == self._logged_header_names:
            return
        self._logged_header_names = names
        if names:
            self._log_debug(f"[headers] attaching to RomM requests: {', '.join(names)}")
        else:
            self._log_debug("[headers] none configured for RomM requests")

    def _apply_default_headers(self, req: urllib.request.Request) -> None:
        """Attach the origin headers plus ``Authorization``, when a Client API Token is stored."""
        self._apply_origin_headers(req)
        header = self.auth_header()
        if header is not None:
            req.add_header("Authorization", header)

    @staticmethod
    def _basic_auth_header(username: str, password: str) -> str:
        """Base64-encoded Basic Auth header value for *username* / *password*."""
        credentials = base64.b64encode(f"{username}:{password}".encode()).decode()
        return f"Basic {credentials}"

    # ------------------------------------------------------------------
    # Error translation & the retry seams
    # ------------------------------------------------------------------

    # Maps HTTP status codes to (error_class, custom_message_template_or_None).
    # None means use the default ``msg``.
    _HTTP_STATUS_MAP: ClassVar[dict[int, tuple[type[RommApiError], str | None]]] = {
        401: (RommAuthError, None),
        403: (RommForbiddenError, None),
        404: (RommNotFoundError, None),
        409: (RommConflictError, None),
        429: (RommRateLimitedError, "Rate limited — too many requests ({method} {url})"),
    }

    def _translate_http_status(
        self, code: int, msg: str, url: str, method: str, *, phrase: str | None = None
    ) -> RommApiError:
        """Map an HTTP status code to a typed error carrying the answer's reason *phrase*."""
        entry = self._HTTP_STATUS_MAP.get(code)
        if entry:
            cls, tpl = entry
            text = tpl.format(method=method, url=url) if tpl else msg
            error = cls(text, url=url, method=method)
        elif code >= 500:
            error = RommServerError(msg, status_code=code, url=url, method=method)
        elif 400 <= code < 500:
            error = RommClientError(msg, status_code=code, url=url, method=method)
        else:
            error = RommApiError(msg, url=url, method=method)
        error.phrase = phrase
        return error

    @staticmethod
    def _read_error_detail(exc: urllib.error.HTTPError) -> Any:
        """Read the FastAPI ``detail`` field from an error response body, or ``None``.

        Reads the ``HTTPError`` body once (it is otherwise discarded) and returns
        its ``detail`` value, so a caller can distinguish two responses that share
        a status code but carry different ``detail`` text. Any unreadable /
        non-JSON body degrades to ``None``.
        """
        try:
            raw = RommHttpAdapter._decoded_body(exc.read(), exc.headers).decode()
            body = json.loads(raw) if raw else None
        except Exception:  # unreadable / non-JSON body — degrade to no detail
            return None
        return body.get("detail") if isinstance(body, dict) else None

    # FastAPI's stock ``detail`` for a route that does not exist. RomM's own
    # entity 404s word their detail per version ("Rom with id '42' not found"),
    # so the requested id is deliberately NOT parsed back out of it — that
    # wording moves between releases while this one default stays put.
    # Blocklisting the default is the robust test in the other direction:
    # anything else carrying a ``detail`` string counts as RomM answering.
    # Matched case-insensitively: a real entity answer always NAMES the entity,
    # so it can never be the bare phrase in any casing, while a proxy that
    # rephrases the default must not slip through as an entity verdict.
    _GENERIC_NOT_FOUND_DETAIL = "Not Found"

    @staticmethod
    def _has_json_content_type(exc: urllib.error.HTTPError) -> bool:
        """Whether the error response announced a JSON body.

        ``HTTPError.headers`` is the header set the response was built with,
        which is absent on a response that never carried one — hence the
        truthiness guard the non-optional type annotation does not imply.
        """
        headers = exc.headers
        content_type = headers.get("Content-Type", "") if headers else ""
        return _CONTENT_TYPE_JSON in content_type.lower()

    @classmethod
    def _carries_romm_detail(cls, exc: urllib.error.HTTPError, detail: Any) -> bool:
        """Whether an error response is RomM's own: a JSON body whose ``detail`` is a non-blank string.

        A missing, unparseable, or non-object body reaches here as
        ``detail=None`` and is treated exactly like a non-JSON one.
        """
        return cls._has_json_content_type(exc) and isinstance(detail, str) and bool(detail.strip())

    @classmethod
    def _is_entity_not_found(cls, exc: urllib.error.HTTPError, detail: Any) -> bool:
        """Whether a 404 is RomM's entity layer answering "this entity does not exist".

        True only for RomM's own answer (:meth:`_carries_romm_detail`) whose
        ``detail`` names something — i.e. is not
        :attr:`_GENERIC_NOT_FOUND_DETAIL` in any casing.
        """
        if not cls._carries_romm_detail(exc, detail):
            return False
        return detail.strip().casefold() != cls._GENERIC_NOT_FOUND_DETAIL.casefold()

    def _translate_not_found(self, exc: urllib.error.HTTPError, url: str, method: str, *, detail: Any) -> RommApiError:
        """Map a 404 to :class:`RommNotFoundError` only when RomM answered about an entity.

        ``RommNotFoundError`` is read across the codebase as "RomM says this
        entity does not exist" — in the removed-game cleanup it is deletion
        authority — so it may only be raised for a response that came from
        RomM's entity layer (:meth:`_is_entity_not_found`). A reverse proxy's
        HTML or empty 404 and FastAPI's generic route-404 (a misconfigured path
        prefix) carry no entity verdict, so they degrade to a plain
        :class:`RommApiError`, the transport class every catch-all site
        classifies as unreachable/unknown. That fails such a caller OPEN rather
        than letting infrastructure authorize a deletion.
        """
        msg = f"HTTP {exc.code}: {exc.reason} ({method} {url})"
        if self._is_entity_not_found(exc, detail):
            return self._translate_http_status(exc.code, msg, url, method, phrase=exc.reason)
        return RommApiError(msg, url=url, method=method)

    def _translate_server_error(self, exc: urllib.error.HTTPError, url: str, method: str) -> RommApiError:
        """Map a 5xx to :class:`RommReportedServerError` when RomM answered it itself.

        RomM's own answer (:meth:`_carries_romm_detail`) says the server is
        there; a proxy's HTML or empty 5xx — a 502 for a stopped container —
        proves nothing about RomM and stays a plain :class:`RommServerError`,
        which ``classify_error`` calls unreachable. Only a body announced as
        JSON is read: a proxy's error page can never be the proof.
        """
        detail: Any = self._read_error_detail(exc) if self._has_json_content_type(exc) else None
        msg = f"HTTP {exc.code}: {exc.reason} ({method} {url})"
        if self._carries_romm_detail(exc, detail):
            error = RommReportedServerError(msg, exc.code, detail=detail, url=url, method=method)
            error.phrase = exc.reason
            return error
        return self._translate_http_status(exc.code, msg, url, method, phrase=exc.reason)

    def _translate_unprocessable(
        self, exc: urllib.error.HTTPError, url: str, method: str
    ) -> RommUnprocessableEntityError:
        """Build a :class:`RommUnprocessableEntityError` carrying the parsed 422 ``detail``.

        Reads the ``HTTPError`` response body once and extracts its ``detail``
        list (RomM/FastAPI's per-field validation errors). A missing/unreadable
        body degrades to ``detail=None`` — the caller then falls back to a
        whole-request strategy rather than a per-entry one.
        """
        detail = self._read_error_detail(exc)
        msg = f"HTTP 422: {exc.reason} ({method} {url})"
        error = RommUnprocessableEntityError(msg, detail=detail, url=url, method=method)
        error.phrase = exc.reason
        return error

    def _translate_with_detail(self, exc: urllib.error.HTTPError, url: str, method: str) -> RommApiError:
        """Translate an ``HTTPError`` like :meth:`translate_http_error`, with ``detail`` attached.

        Same status → type mapping as :meth:`translate_http_error` (422 keeps its
        own structured path), but the FastAPI ``detail`` string is read once and
        attached to the typed error, so a caller can branch on reasons that share
        a status code (two 404s that differ only by ``detail``). The error's
        text names *url* without its user name and password.
        """
        url = without_userinfo(url)
        if exc.code == 422:
            return self._translate_unprocessable(exc, url, method)
        if exc.code >= 500:
            return self._translate_server_error(exc, url, method)
        detail = self._read_error_detail(exc)
        msg = f"HTTP {exc.code}: {exc.reason} ({method} {url})"
        if exc.code == 404:
            error = self._translate_not_found(exc, url, method, detail=detail)
        else:
            error = self._translate_http_status(exc.code, msg, url, method, phrase=exc.reason)
        error.detail = detail
        return error

    @staticmethod
    def _translate_unwrapped(exc: Exception, url: str, method: str) -> RommApiError:
        """Translate non-HTTP exceptions (ssl, timeout, connection) to typed errors.

        A request that could not be built (:func:`_could_not_be_built`) keeps
        only its exception's type; anything else keeps its text.
        """
        if isinstance(exc, ssl.SSLError):
            return RommSSLError(str(exc), url=url, method=method)
        if isinstance(exc, socket.timeout | TimeoutError):
            return RommTimeoutError(str(exc), url=url, method=method)
        if isinstance(exc, ConnectionError | OSError):
            return RommConnectionError(str(exc), url=url, method=method)
        if _could_not_be_built(exc):
            return RommApiError(f"Unexpected error: {type(exc).__name__}", url=url, method=method)
        return RommApiError(f"Unexpected error: {exc}", url=url, method=method)

    def _raise_translated(
        self, exc: Exception, url: str, method: str = "GET", *, asset_route: bool = False, romm_origin: bool = True
    ) -> NoReturn:
        """Raise :meth:`translate_http_error`'s answer for *exc*, chained to *exc*.

        A request that could not be built is raised ``from None`` instead, which
        keeps the refused request material out of every traceback of the
        translated error; Python still sets ``__context__``, which the
        traceback suppresses.
        """
        error = self.translate_http_error(exc, url, method, asset_route=asset_route, romm_origin=romm_origin)
        if _could_not_be_built(exc):
            raise error from None
        raise error from exc

    def translate_http_error(
        self, exc: Exception, url: str, method: str = "GET", *, asset_route: bool = False, romm_origin: bool = True
    ) -> RommApiError:
        """Translate urllib/socket exceptions into RommApiError subclasses.

        On an API route a 404 must prove it came from RomM's entity layer before
        it becomes a :class:`RommNotFoundError` (see :meth:`_translate_not_found`).
        *asset_route* opts the byte-stream fetches out of that proof: they answer
        about a FILE rather than an entity, so their 404 is never
        deletion-authority grade. It also has to keep raising
        :class:`RommNotFoundError` — RomM serves its cover resources from a
        static mount whose miss is indistinguishable from a generic route-404,
        and the sole consumer answers that 404 by refetching the cover from the
        ROM's external ``url_cover``, a non-destructive and self-correcting
        reaction.

        *romm_origin* is ``False`` for the third-party cover CDN: its 5xx is
        never RomM reporting an error, whatever its body says.

        The error's text names *url* without its user name and password.
        """
        url = without_userinfo(url)
        if isinstance(exc, urllib.error.HTTPError):
            if exc.code == 422:
                # A 422 carries a structured validation body (FastAPI's
                # ``{"detail": [...]}``). Reading it lets the caller act on WHICH
                # entries a batch endpoint rejected (#1312) instead of collapsing
                # the whole request to a generic error.
                return self._translate_unprocessable(exc, url, method)
            if exc.code == 404 and not asset_route:
                return self._translate_not_found(exc, url, method, detail=self._read_error_detail(exc))
            if exc.code >= 500 and romm_origin:
                return self._translate_server_error(exc, url, method)
            msg = f"HTTP {exc.code}: {exc.reason} ({method} {url})"
            return self._translate_http_status(exc.code, msg, url, method, phrase=exc.reason)
        if isinstance(exc, urllib.error.URLError):
            return (
                self._translate_unwrapped(exc.reason, url, method)
                if isinstance(exc.reason, ssl.SSLError | socket.timeout | TimeoutError)
                else RommConnectionError(str(exc), url=url, method=method)
            )
        return self._translate_unwrapped(exc, url, method)

    @staticmethod
    def is_retryable(exc: Exception) -> bool:
        """Check if an exception is a transient error worth retrying — :meth:`RetryLadder.is_retryable`."""
        return RetryLadder.is_retryable(exc)

    def with_retry(self, fn, *args, max_attempts: int = 3, base_delay: int = 1, **kwargs):
        """Call fn(*args, **kwargs) on this adapter's ladder — :meth:`RetryLadder.with_retry`.

        Together with :meth:`is_retryable` this is the ``RetryStrategy`` protocol
        services program against; the attempt policy behind it (one ladder per
        call stack, the degraded ladder while the server is known unreachable)
        belongs to :class:`RetryLadder`.
        """
        return self._retry.with_retry(fn, *args, max_attempts=max_attempts, base_delay=base_delay, **kwargs)

    # ------------------------------------------------------------------
    # HTTP request methods
    # ------------------------------------------------------------------

    @classmethod
    def _new_request(cls, url: str, *, method: str, data: bytes | None = None) -> urllib.request.Request:
        """A request for *url*; an address ``urllib`` cannot read raises a :class:`RommApiError` naming only its type.

        ``urllib.request.Request`` raises ``ValueError`` with the whole address
        in its text for one without a scheme, a stored ``//user:pw@host`` among
        them, and each request method builds its request outside the ``try``
        that translates the rest.
        """
        try:
            return urllib.request.Request(url, data=data, method=method)
        except ValueError as exc:
            raise cls._translate_unwrapped(exc, url, method) from None

    def _urlopen(self, req: urllib.request.Request, *, timeout: int, romm_origin: bool = True):
        """Send *req*, clearing the known-unreachable state the moment RomM answers.

        Every request path in this class goes out through here — the ones that
        deliberately skip :meth:`with_retry` included, so the reachability probe
        and the 30s heartbeat clear the state without needing a path of their
        own. Adding a request method that calls ``urlopen`` itself would
        silently stop clearing it (``.claude/rules/romm-http.md``,
        ``scripts/check_urlopen_choke_point.py``).

        *romm_origin* is ``False`` for the third-party cover CDN, whose reply
        proves nothing about RomM. An ``HTTPError`` clears nothing either: a 5xx
        answered by a proxy in front of a dead origin is one of the things
        ``classify_error`` calls unreachable in the first place.
        """
        resp = urllib.request.urlopen(req, context=self.ssl_context(), timeout=timeout)
        if romm_origin:
            self._retry.note_reachable()
        return resp

    def request(self, path: str):
        """GET a JSON resource from the RomM API (with retry)."""
        return self.with_retry(self._build_get(path))

    def request_once(self, path: str, *, timeout: int):
        """GET a JSON resource in a SINGLE attempt with a SHORT *timeout*.

        Deliberately bypasses :meth:`with_retry` and the 30s urlopen timeout used
        by :meth:`request`. Point probes need a fast verdict (~3s, one shot)
        instead of waiting through 3 retry attempts and up to ~90s of accumulated
        remote timeouts. The real sync paths keep the retrying :meth:`request`.
        """
        return self._build_get(path, timeout=timeout)()

    @staticmethod
    def _decoded_body(raw: bytes, headers) -> bytes:
        """*raw* un-gzipped when *headers* carry ``Content-Encoding: gzip``, else *raw* as it came."""
        encoding = headers.get("Content-Encoding", "") if headers else ""
        return gzip.decompress(raw) if encoding.strip().lower() == "gzip" else raw

    @classmethod
    def _read_body(cls, resp, url: str, method: str) -> bytes:
        """Read *resp*'s body, un-gzipped when it was sent compressed.

        A body that claims gzip and does not decompress raises a plain
        :class:`RommApiError`, the class an unparseable JSON body already
        reaches: not retried, never a 404 verdict, and — like every plain
        ``RommApiError`` a ladder gives up on — recorded as known-unreachable
        and classified ``server_unreachable``.
        """
        raw = resp.read()
        try:
            return cls._decoded_body(raw, resp.headers)
        except (OSError, EOFError, zlib.error) as exc:
            raise RommApiError(f"Undecodable gzip body: {exc}", url=url, method=method) from exc

    def _build_get(self, path: str, *, timeout: int = 30):
        """Build the GET worker closure shared by :meth:`request` / :meth:`request_once`."""
        url = self._settings["romm_url"].rstrip("/") + path

        def _do_request():
            req = self._new_request(url, method="GET")
            self._apply_default_headers(req)
            # Only the JSON reads ask for gzip: ``download`` resumes with
            # ``Range``, which a compressed response defeats.
            req.add_header("Accept-Encoding", "gzip")
            try:
                with self._urlopen(req, timeout=timeout) as resp:
                    return json.loads(self._read_body(resp, url, "GET").decode())
            except RommApiError:
                raise
            except Exception as exc:
                self._raise_translated(exc, url, "GET")

        return _do_request

    @staticmethod
    def _is_cloudflare(headers) -> bool:
        """True when the response was served through a Cloudflare edge.

        Cloudflare Tunnel strips ``Range`` from the request (the origin then
        returns a plain 200) and stamps ``cf-ray`` / ``server: cloudflare`` on
        the response, so a download routed through it can NEVER be resumed even
        if the origin itself supports ranges. Detecting the edge lets the
        service surface "not resumable" honestly instead of attempting a resume
        that silently restarts from byte 0.
        """
        if headers.get("cf-ray"):
            return True
        return "cloudflare" in (headers.get("server") or "").lower()

    @classmethod
    def _range_supported(cls, status: int, headers) -> bool:
        """Whether the live response proves byte-range resumption is available.

        A ``206 Partial Content`` proves range support even without an
        ``Accept-Ranges`` header (RomM's single-file 206 may omit it); a plain
        ``200`` carrying ``Accept-Ranges: bytes`` advertises it. Either way a
        Cloudflare edge vetoes resumability (it discards ``Range``), so the
        edge check overrides both.
        """
        ranged = status == 206 or (headers.get("Accept-Ranges", "").lower() == "bytes")
        return ranged and not cls._is_cloudflare(headers)

    @staticmethod
    def _stream_to_file(
        resp,
        dest_path: Path,
        progress_callback=None,
        block_size: int = 65536,
        url: str = "",
        *,
        mode: str = "wb",
        downloaded: int = 0,
        total: int | None = None,
    ) -> tuple[int, int]:
        """Read *resp* into *dest_path* and return ``(total, downloaded)``.

        A destination this device cannot open, write or close raises
        :class:`DeviceWriteError`; a failure reading *resp* is left to the
        caller's translation, like every other failure of the transfer.

        ``mode`` is ``"ab"`` for a resumed transfer (append onto the existing
        partial file) or ``"wb"`` for a fresh one. ``downloaded`` seeds the running
        byte count with the bytes already on disk so progress + validation count
        against the FULL file. ``total`` overrides the ``Content-Length``-derived
        total — required on a 206, whose ``Content-Length`` is only the REMAINING
        byte count, not the whole file (the full size comes from ``Content-Range``).
        """
        if total is None:
            total = RommHttpAdapter._content_length(resp.headers)
        f = _on_device(open, dest_path, mode)
        try:
            while True:
                try:
                    chunk = resp.read(block_size)
                except TimeoutError as exc:
                    raise RommTimeoutError(
                        "Download stalled: no data received within read timeout",
                        url=url,
                        method="GET",
                    ) from exc
                if not chunk:
                    break
                _on_device(f.write, chunk)
                downloaded += len(chunk)
                if progress_callback and total:
                    progress_callback(downloaded, total)
        except BaseException:
            # Closing flushes what the buffer still holds, so after a failed
            # write it fails the same way; the error already raised is the one
            # to report.
            with contextlib.suppress(OSError):
                f.close()
            raise
        # Not a ``with`` block, whose close would raise a plain ``OSError``: a
        # file smaller than the write buffer first reaches the disk at this
        # close, so a full disk shows here rather than in a write.
        _on_device(f.close)
        return total, downloaded

    @staticmethod
    def _content_length(headers) -> int:
        """The announced ``Content-Length``, or 0 where there is none or it is not a positive number."""
        raw = headers.get("Content-Length")
        try:
            length = int(raw) if raw else 0
        except ValueError:
            return 0
        return length if length > 0 else 0

    @staticmethod
    def _validate_download(total: int, downloaded: int) -> None:
        """Raise if the download was incomplete or empty."""
        if total > 0 and downloaded != total:
            raise OSError(f"Download incomplete: got {downloaded} bytes, expected {total}")
        if total == 0 and downloaded == 0:
            raise OSError("Download produced 0 bytes (no Content-Length header and no data received)")

    @staticmethod
    def _parse_content_range(header: str | None) -> tuple[int, int] | None:
        """Parse ``Content-Range: bytes start-end/total`` → ``(start, total)``.

        Returns ``None`` for a missing/malformed header or an unknown total
        (``*``), so the caller falls back to a fresh transfer rather than
        trusting a bad range.
        """
        if not header:
            return None
        try:
            unit, _, spec = header.strip().partition(" ")
            if unit.lower() != "bytes":
                return None
            range_part, _, total_part = spec.partition("/")
            start_str, _, _end = range_part.partition("-")
            if total_part == "*":
                return None
            return int(start_str), int(total_part)
        except (ValueError, AttributeError):
            return None

    def url_for(self, path: str) -> str:
        """The URL a request for the percent-encoded *path* goes to, under the configured RomM address."""
        return self._settings["romm_url"].rstrip("/") + path

    def download(self, path: str, dest: str, progress_callback=None, *, resume=False, on_meta=None):
        """Download a file from the RomM API to a local path.

        When ``resume`` is set and ``dest`` already holds a partial transfer, the
        request carries a ``Range`` header and the server's actual response status
        decides the branch: a ``206 Partial Content`` appends onto the existing
        bytes; a plain ``200`` (Range ignored — Cloudflare, compression, or a
        non-range server) restarts from scratch. ``on_meta``, when given, is
        invoked exactly once with ``range_supported: bool`` the moment the
        response headers arrive (before the body streams), so the caller can
        surface resumability live during the download.

        *path* arrives percent-encoded: each caller quotes the segments it builds
        (a ROM's or firmware's file name, a device id), because only the caller
        knows which characters are data. Quoting it again here would turn every
        ``%20`` into ``%2520``.
        """
        url = self.url_for(path)
        dest_path = Path(dest)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        # One-shot guard: ``on_meta`` fires once even across a ``with_retry`` retry.
        meta_sent = [False]

        def _do_download():
            req = self._new_request(url, method="GET")
            self._apply_default_headers(req)
            # Re-evaluated on every retry attempt from the CURRENT partial size, so a
            # retried resume picks up wherever the previous attempt left the file.
            existing_size = dest_path.stat().st_size if (resume and dest_path.exists()) else 0
            if existing_size > 0:
                req.add_header("Range", f"bytes={existing_size}-")
            try:
                with self._urlopen(req, timeout=self._CONNECT_TIMEOUT) as resp:
                    raw_sock = getattr(getattr(getattr(resp, "fp", None), "raw", None), "_sock", None)
                    if raw_sock is not None:
                        raw_sock.settimeout(self._READ_TIMEOUT)
                    status = getattr(resp, "status", None) or resp.getcode()
                    if on_meta is not None and not meta_sent[0]:
                        meta_sent[0] = True
                        on_meta(self._range_supported(status, resp.headers))
                    mode, seed, total = self._resume_branch(resp, status, existing_size)
                    total, downloaded = self._stream_to_file(
                        resp,
                        dest_path,
                        progress_callback,
                        block_size=self._DOWNLOAD_BLOCK_SIZE,
                        url=url,
                        mode=mode,
                        downloaded=seed,
                        total=total,
                    )
                self._validate_download(total, downloaded)
            except (RommApiError, DeviceWriteError):
                raise
            except Exception as exc:
                # Asset-level 404: a byte fetch answers about a FILE, never about an
                # entity, so this 404 is never deletion-authority grade and keeps the
                # plain status mapping. Do not unify it with the API routes' proof.
                self._raise_translated(exc, url, "GET", asset_route=True)

        return self.with_retry(_do_download)

    def _cover_url(self, path: str) -> str:
        """The address of the cover at *path* on the configured server.

        Raises :class:`RommApiError` where *path* does not begin with a single
        ``/``, or where its address is off that server.
        """
        url = self.url_for(urllib.parse.quote(path, safe="/:?=&@"))
        if not path.startswith("/") or path.startswith("//") or not same_origin(url, self._settings["romm_url"]):
            raise RommApiError("Refusing a cover path that is no path on the RomM server", url=url, method="GET")
        return url

    def download_conditional(
        self, path: str, dest: str, *, etag: str | None = None, last_modified: str | None = None
    ) -> CoverRevalidation:
        """GET *path* into *dest*, revalidating with a conditional request when a validator is given (#1454).

        An authenticated RomM-origin GET (bearer + UA, same as :meth:`download`)
        that attaches ``If-None-Match: <etag>`` (preferred) or, failing that,
        ``If-Modified-Since: <last_modified>`` when a validator is supplied:

        - **304 Not Modified** → *dest* is left untouched (the cached bytes are
          still current); returns ``not_modified=True`` with whatever validators
          the 304 carried.
        - **200 OK** → streams the fresh bytes into *dest*; returns
          ``not_modified=False`` with the response's validators.

        With no validator supplied it is a plain unconditional GET that always
        returns ``not_modified=False`` plus the response validators — the seed
        path that records a validator for the *next* sync to revalidate against.
        No ``Range``/resume (covers are small); transient errors retry through
        :meth:`with_retry`, a 404 raises ``RommNotFoundError`` without retry.

        *path* is RomM's own statement, checked by :meth:`_cover_url` before any
        request.
        """
        url = self._cover_url(path)
        dest_path = Path(dest)
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        def _do_conditional():
            req = self._new_request(url, method="GET")
            self._apply_default_headers(req)
            if etag:
                req.add_header("If-None-Match", etag)
            elif last_modified:
                req.add_header("If-Modified-Since", last_modified)
            try:
                with self._urlopen(req, timeout=self._CONNECT_TIMEOUT) as resp:
                    raw_sock = getattr(getattr(getattr(resp, "fp", None), "raw", None), "_sock", None)
                    if raw_sock is not None:
                        raw_sock.settimeout(self._READ_TIMEOUT)
                    new_etag = resp.headers.get("ETag")
                    new_last_modified = resp.headers.get("Last-Modified")
                    total, downloaded = self._stream_to_file(
                        resp, dest_path, block_size=self._DOWNLOAD_BLOCK_SIZE, url=url
                    )
                self._validate_download(total, downloaded)
                return CoverRevalidation(not_modified=False, etag=new_etag, last_modified=new_last_modified)
            except urllib.error.HTTPError as exc:
                if exc.code == 304:
                    return CoverRevalidation(
                        not_modified=True,
                        etag=exc.headers.get("ETag"),
                        last_modified=exc.headers.get("Last-Modified"),
                    )
                # Asset-level 404: a byte fetch answers about a FILE, never about an
                # entity, so this 404 is never deletion-authority grade and keeps the
                # plain status mapping — which is what arms the ``url_cover`` fallback
                # on a static-mount cover miss. Do not unify it with the API routes.
                self._raise_translated(exc, url, "GET", asset_route=True)
            except (RommApiError, DeviceWriteError):
                raise
            except Exception as exc:
                self._raise_translated(exc, url, "GET")

        return self.with_retry(_do_conditional)

    # Schemes an external ``url_cover`` fetch may use. A server-supplied
    # ``url_cover`` is untrusted input, so anything else (``file:``, ``ftp:``,
    # ``data:``, scheme-relative, …) is refused before any request — a
    # ``file:///etc/passwd`` must never reach ``urlopen`` (#1450). stdlib's
    # ``HTTPRedirectHandler`` already refuses redirects to non-http(s) schemes,
    # so this allowlist closes the ``file:`` primitive on its own. It is not a
    # general SSRF guard: what it leaves open is stated beside the ``url_cover``
    # fallback in docs/architecture/backend-architecture.md.
    _EXTERNAL_URL_SCHEMES = ("http", "https")

    def download_external(self, url: str, dest: str) -> None:
        """Download from an ARBITRARY absolute *url* — ``User-Agent`` only, never the bearer.

        For a ROM's ``url_cover`` (an external metadata-provider CDN such as
        SteamGridDB / IGDB) used as the fallback when the RomM-local cover asset
        404s (#1450): neither the host-bound RomM bearer nor the user's
        configured proxy headers may reach a third-party origin, so only
        Tender's ``User-Agent`` is attached — no
        ``Authorization`` header is ever built here (the CDN behind Cloudflare
        Bot Fight Mode also 403s the default ``Python-urllib`` UA). The *url*
        scheme is validated against :attr:`_EXTERNAL_URL_SCHEMES` first and a
        non-http(s) scheme is rejected with a :class:`RommApiError` before any
        request. Spaces in *url* are URL-encoded (RomM cover URLs carry them
        raw). Single-shot streaming — no ``Range``/resume, covers are small;
        transient errors retry on the same 3-attempt ladder as every other
        download, a 404 raises ``RommNotFoundError`` without retry. That ladder
        stays out of the known-unreachable state in both directions: a dead
        cover CDN must not degrade every RomM call, and reaching the CDN is no
        evidence that RomM came back.
        """
        scheme = urllib.parse.urlsplit(url).scheme.lower()
        if scheme not in self._EXTERNAL_URL_SCHEMES:
            raise RommApiError(f"Refusing url_cover with non-http(s) scheme {scheme!r}", url=url, method="GET")
        encoded_url = urllib.parse.quote(url, safe="/:?=&@")
        dest_path = Path(dest)
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        def _do_download():
            req = self._new_request(encoded_url, method="GET")
            # Not ``_apply_origin_headers``: this host is a third-party CDN, and
            # the configured proxy headers are credentials for the user's own
            # RomM front door. Only the UA goes out.
            req.add_header("User-Agent", self._user_agent)
            try:
                with self._urlopen(req, timeout=self._CONNECT_TIMEOUT, romm_origin=False) as resp:
                    raw_sock = getattr(getattr(getattr(resp, "fp", None), "raw", None), "_sock", None)
                    if raw_sock is not None:
                        raw_sock.settimeout(self._READ_TIMEOUT)
                    total, downloaded = self._stream_to_file(
                        resp,
                        dest_path,
                        block_size=self._DOWNLOAD_BLOCK_SIZE,
                        url=encoded_url,
                    )
                self._validate_download(total, downloaded)
            except (RommApiError, DeviceWriteError):
                raise
            except Exception as exc:
                # Asset-level 404: a byte fetch answers about a FILE, never about an
                # entity — and this one is a third-party CDN, which has no entity
                # layer at all. Never deletion-authority grade; keeps the plain
                # status mapping. Do not unify it with the API routes.
                self._raise_translated(exc, encoded_url, "GET", asset_route=True, romm_origin=False)

        return self._retry.enter(_do_download, (), {}, romm_origin=False)

    def _resume_branch(self, resp, status: int, existing_size: int) -> tuple[str, int, int]:
        """Decide ``(open_mode, seed_bytes, total)`` from the live response.

        A stale partial must never be appended onto a mismatched offset.
        """
        if status == 206:
            parsed = self._parse_content_range(resp.headers.get("Content-Range"))
            if parsed is not None and parsed[0] == existing_size and existing_size > 0:
                return ("ab", existing_size, parsed[1])
            if parsed is not None:
                # A 206 whose range start we did NOT ask for (only a non-compliant
                # server does this — a compliant one honours the Range or returns
                # 200/416). Restart from byte 0, but validate against the FULL
                # Content-Range total so the server's partial body fails the
                # completeness check loudly instead of silently passing as a
                # short/corrupt file.
                return ("wb", 0, parsed[1])
        # 200 (server ignored Range — safe full re-download) → restart from byte 0.
        return ("wb", 0, self._content_length(resp.headers))

    def json_request(self, path: str, data, method: str = "POST"):
        """Send a JSON request (POST/PUT) to RomM API, return parsed response."""
        url = self._settings["romm_url"].rstrip("/") + path

        def _do_json_request():
            body = json.dumps(data).encode("utf-8")
            req = self._new_request(url, data=body, method=method)
            self._apply_default_headers(req)
            req.add_header("Content-Type", _CONTENT_TYPE_JSON)
            try:
                with self._urlopen(req, timeout=30) as resp:
                    return json.loads(resp.read().decode())
            except RommApiError:
                raise
            except urllib.error.HTTPError as exc:
                # Attach the FastAPI ``detail`` so a caller can branch on two
                # responses that share a status code (the negotiate 400 that
                # carries the per-device sync-disabled detail, #1489).
                raise self._translate_with_detail(exc, url, method) from exc
            except Exception as exc:
                self._raise_translated(exc, url, method)

        return self.with_retry(_do_json_request)

    def post_json(self, path: str, data):
        """POST JSON to RomM API, return parsed response."""
        return self.json_request(path, data, method="POST")

    def put_json(self, path: str, data):
        """PUT JSON to RomM API, return parsed response."""
        return self.json_request(path, data, method="PUT")

    # Intentionally skips with_retry: POST uploads may not be idempotent.
    # (RomM saves endpoint upserts by filename, but we err on the side of caution.)
    def upload_multipart(self, path: str, file_path: str, method: str = "POST"):
        """Upload a file via multipart/form-data to RomM API."""
        boundary = uuid.uuid4().hex
        filename = os.path.basename(file_path)
        safe_filename = filename.replace("\r", "").replace("\n", "").replace("\0", "").replace('"', '\\"')

        with open(file_path, "rb") as f:
            file_data = f.read()

        body = b""
        body += f"--{boundary}\r\n".encode()
        body += f'Content-Disposition: form-data; name="saveFile"; filename="{safe_filename}"\r\n'.encode()
        body += b"Content-Type: application/octet-stream\r\n\r\n"
        body += file_data
        body += f"\r\n--{boundary}--\r\n".encode()

        url = self._settings["romm_url"].rstrip("/") + path
        req = self._new_request(url, data=body, method=method)
        self._apply_default_headers(req)
        req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        try:
            with self._urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except RommApiError:
            raise
        except Exception as exc:
            self._raise_translated(exc, url, method)

    # Intentionally skips with_retry: a public single-use credential (the pairing
    # code) must not be replayed — a retry burns the one-time code and the
    # server-side rate limit.
    def unauthenticated_post_json(self, path: str, data: dict[str, Any]) -> dict[str, Any]:
        """POST JSON to a PUBLIC RomM endpoint — no ``Authorization`` header, no retry.

        For endpoints whose credential is the request body itself (the
        pairing-code exchange, whose one-time code IS the credential): a stored
        bearer must never be attached, but the request still goes to the RomM
        origin, so it carries the origin headers. On an
        HTTP error the response ``detail`` is attached to the raised typed error
        so the caller can branch on the server's specific reason. Returns ``{}``
        on a 204 No Content, parsed JSON otherwise.
        """
        url = self._settings["romm_url"].rstrip("/") + path
        body = json.dumps(data).encode("utf-8")
        req = self._new_request(url, data=body, method="POST")
        self._apply_origin_headers(req)
        req.add_header("Content-Type", _CONTENT_TYPE_JSON)
        try:
            with self._urlopen(req, timeout=30) as resp:
                if resp.status == 204:
                    return {}
                raw = resp.read().decode()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raise self._translate_with_detail(exc, url, "POST") from exc
        except Exception as exc:
            self._raise_translated(exc, url, "POST")

    # Intentionally skips with_retry: token mint/delete are not idempotent
    # and must not be retried (a duplicate mint would orphan a token).
    def basic_auth_request(
        self,
        path: str,
        username: str,
        password: str,
        *,
        method: str = "GET",
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send a one-off Basic-authenticated request from the passed credentials.

        Used for the Client API Token mint/delete flow, where the runtime
        Bearer token deliberately lacks ``me.write`` and so cannot manage
        tokens itself. The ``username`` / ``password`` are taken straight
        from the caller — never from ``self._settings`` — so credentials
        stay transient. Sends a JSON body when ``data`` is given. Returns
        ``{}`` on a 204 No Content, parsed JSON otherwise.
        """
        url = self._settings["romm_url"].rstrip("/") + path
        body = json.dumps(data).encode("utf-8") if data is not None else None
        req = self._new_request(url, data=body, method=method)
        self._apply_origin_headers(req)
        if body is not None:
            req.add_header("Content-Type", _CONTENT_TYPE_JSON)
        req.add_header("Authorization", self._basic_auth_header(username, password))
        try:
            with self._urlopen(req, timeout=30) as resp:
                if resp.status == 204:
                    return {}
                raw = resp.read().decode()
                return json.loads(raw) if raw else {}
        except RommApiError:
            raise
        except Exception as exc:
            self._raise_translated(exc, url, method)
