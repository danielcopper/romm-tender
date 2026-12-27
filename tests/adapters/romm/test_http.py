import gzip
import http.client
import io
import json
import logging
import ssl
import traceback
import urllib.error
from dataclasses import dataclass
from typing import Any, ClassVar
from unittest.mock import MagicMock, patch

import pytest

from adapters.romm.http import RommHttpAdapter
from adapters.romm.romm_api import RommApiAdapter
from lib.errors import (
    RommApiError,
    RommAuthError,
    RommConflictError,
    RommConnectionError,
    RommForbiddenError,
    RommNotFoundError,
    RommServerError,
    RommSSLError,
    RommTimeoutError,
    RommUnprocessableEntityError,
    TokenHostMismatchError,
    TokenUnsendableError,
    classify_error,
)
from lib.list_result import ErrorCode

# The UA every adapter in this file is constructed with, and the value its
# outgoing header is then asserted against — this file pins the pass-through,
# not the string. Production builds the real one from ``domain/identity.py``
# (``bootstrap/adapters.py``); the version here is deliberately not a real one.
_USER_AGENT = "romm-tender/9.9.9"


def _http_error(
    code: int,
    reason: str,
    *,
    content_type: str | None = None,
    body: bytes | None = None,
    url: str = "http://romm.local/api/roms/4375",
) -> urllib.error.HTTPError:
    """Build an ``HTTPError`` the way a real response arrives: headers plus a readable body."""
    hdrs = http.client.HTTPMessage()
    if content_type is not None:
        hdrs["Content-Type"] = content_type
    return urllib.error.HTTPError(url, code, reason, hdrs, io.BytesIO(body) if body is not None else None)


def _entity_404(detail: str = "Rom with id '4375' not found") -> urllib.error.HTTPError:
    """RomM's entity layer answering "this entity does not exist"."""
    return _http_error(404, "Not Found", content_type="application/json", body=json.dumps({"detail": detail}).encode())


@dataclass
class RommHttpHarness:
    """The RomM HTTP adapter and the settings dict it reads its server, credentials and headers from."""

    adapter: RommHttpAdapter
    settings: dict[str, Any]


@pytest.fixture
def romm_http() -> RommHttpHarness:
    settings: dict[str, Any] = {"romm_url": "", "romm_user": "", "romm_pass": "", "enabled_platforms": {}}
    adapter = RommHttpAdapter(settings, logging.getLogger("test"), _USER_AGENT, log_debug=lambda _msg: None)
    return RommHttpHarness(adapter=adapter, settings=settings)


class TestRommDownloadUrlEncoding:
    def test_encodes_spaces_in_cover_path(self, tmp_path):
        """Cover paths from RomM contain unencoded spaces in timestamps.
        _romm_download must URL-encode them so urllib doesn't reject the URL."""
        import urllib.parse

        # Simulate the path RomM returns
        path = "/assets/romm/resources/roms/53/4375/cover/big.png?ts=2025-07-28 00:05:03"
        encoded = urllib.parse.quote(path, safe="/:?=&@")
        assert " " not in encoded
        assert "%20" in encoded
        assert encoded == "/assets/romm/resources/roms/53/4375/cover/big.png?ts=2025-07-28%2000:05:03"

    def test_preserves_clean_paths(self):
        """Paths without spaces should pass through unchanged."""
        import urllib.parse

        path = "/assets/romm/resources/roms/53/4375/cover/big.png"
        encoded = urllib.parse.quote(path, safe="/:?=&@")
        assert encoded == path


class TestAFileNameIsEncodedOnce:
    """The content URL carries a file name quoted once: ``%20``, never ``%2520`` (#2196)."""

    @pytest.mark.parametrize(
        ("fetch", "expected"),
        [
            (
                lambda api, dest: api.download_rom_content(42, "My Game (USA).zip", dest),
                "http://romm.local/api/roms/42/content/My%20Game%20%28USA%29.zip",
            ),
            (
                lambda api, dest: api.download_firmware(3, "BIOS (JP).bin", dest),
                "http://romm.local/api/firmware/3/content/BIOS%20%28JP%29.bin",
            ),
            (
                lambda api, dest: api.download_save_content(7, dest, device_id="deck one"),
                "http://romm.local/api/saves/7/content?device_id=deck%20one&optimistic=true",
            ),
        ],
    )
    def test_the_requested_url(self, romm_http, tmp_path, fetch, expected):
        romm_http.settings["romm_url"] = "http://romm.local"
        resp = _make_resp(200, {"Content-Length": "5"}, b"BYTES")

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            fetch(RommApiAdapter(romm_http.adapter), str(tmp_path / "out.bin"))

        assert mock_open.call_args[0][0].full_url == expected


class TestRommSslContext:
    def test_default_verifies_ssl(self, romm_http):
        """Default setting (False) should produce a context that verifies certs."""
        import ssl

        romm_http.settings["romm_allow_insecure_ssl"] = False
        ctx = romm_http.adapter.ssl_context()
        assert ctx.check_hostname is True
        assert ctx.verify_mode == ssl.CERT_REQUIRED

    def test_insecure_disables_verification(self, romm_http):
        """When romm_allow_insecure_ssl=True, certs should not be verified."""
        import ssl

        romm_http.settings["romm_allow_insecure_ssl"] = True
        ctx = romm_http.adapter.ssl_context()
        assert ctx.check_hostname is False
        assert ctx.verify_mode == ssl.CERT_NONE

    def test_missing_setting_defaults_secure(self, romm_http):
        """Missing setting should default to secure."""
        import ssl

        romm_http.settings.pop("romm_allow_insecure_ssl", None)
        ctx = romm_http.adapter.ssl_context()
        assert ctx.check_hostname is True
        assert ctx.verify_mode == ssl.CERT_REQUIRED


class TestRommAuthHeader:
    def test_bearer_format_with_token(self, romm_http):
        romm_http.settings["romm_api_token"] = "rmm_abc123"
        header = romm_http.adapter.auth_header()
        assert header == "Bearer rmm_abc123"

    def test_returns_none_when_no_token(self, romm_http):
        romm_http.settings.pop("romm_api_token", None)
        header = romm_http.adapter.auth_header()
        assert header is None

    def test_returns_none_when_token_none(self, romm_http):
        romm_http.settings["romm_api_token"] = None
        header = romm_http.adapter.auth_header()
        assert header is None

    def test_attaches_token_when_origin_none_legacy(self, romm_http):
        """A token minted before host-binding (origin None) is still attached — never blocked."""
        romm_http.settings["romm_url"] = "https://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_legacy"
        romm_http.settings["romm_api_token_origin"] = None
        assert romm_http.adapter.auth_header() == "Bearer rmm_legacy"

    def test_attaches_token_when_origin_matches(self, romm_http):
        romm_http.settings["romm_url"] = "https://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_bound"
        romm_http.settings["romm_api_token_origin"] = "https://romm.local"
        assert romm_http.adapter.auth_header() == "Bearer rmm_bound"

    def test_origin_match_folds_default_port_and_path(self, romm_http):
        """The bound origin equals the current URL even with a default port / path."""
        romm_http.settings["romm_url"] = "https://romm.local:443/romm/"
        romm_http.settings["romm_api_token"] = "rmm_bound"
        romm_http.settings["romm_api_token_origin"] = "https://romm.local"
        assert romm_http.adapter.auth_header() == "Bearer rmm_bound"

    def test_raises_on_origin_mismatch(self, romm_http):
        """#1039: the bearer is never sent to a host the token was not minted for."""
        romm_http.settings["romm_url"] = "https://evil.host"
        romm_http.settings["romm_api_token"] = "rmm_bound"
        romm_http.settings["romm_api_token_origin"] = "https://romm.local"
        with pytest.raises(TokenHostMismatchError):
            romm_http.adapter.auth_header()

    def test_raises_on_scheme_downgrade(self, romm_http):
        """http vs https are different origins — a downgrade is a mismatch."""
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_bound"
        romm_http.settings["romm_api_token_origin"] = "https://romm.local"
        with pytest.raises(TokenHostMismatchError):
            romm_http.adapter.auth_header()

    @pytest.mark.parametrize(
        "token",
        [
            pytest.param("rmm_fake\r\nX-Injected: 1", id="line-break"),
            pytest.param("rmm_fake\u2019", id="past-latin-1"),
        ],
    )
    def test_raises_on_a_token_no_header_can_carry(self, romm_http, token):
        romm_http.settings["romm_url"] = "https://romm.local"
        romm_http.settings["romm_api_token"] = token
        with pytest.raises(TokenUnsendableError) as caught:
            romm_http.adapter.auth_header()
        assert "rmm_fake" not in str(caught.value)

    def test_a_token_no_header_can_carry_is_refused_before_any_request(self, romm_http):
        romm_http.settings["romm_url"] = "https://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_fake\nX-Injected: 1"
        with patch("urllib.request.urlopen") as urlopen, pytest.raises(TokenUnsendableError) as caught:
            romm_http.adapter.request("/api/platforms")
        urlopen.assert_not_called()
        assert classify_error(caught.value) == (
            "config_error",
            "Your saved RomM login cannot be used. Sign in again to continue.",
        )

    def test_no_raise_without_token_even_if_origin_set(self, romm_http):
        """No token → no header, no raise (the guard only applies when a token exists)."""
        romm_http.settings["romm_url"] = "https://evil.host"
        romm_http.settings.pop("romm_api_token", None)
        romm_http.settings["romm_api_token_origin"] = "https://romm.local"
        assert romm_http.adapter.auth_header() is None


class TestTokenHostMismatchRetry:
    def test_token_host_mismatch_is_not_retryable(self):
        """A wrong-origin token can never succeed by retrying — must stay non-retryable."""
        assert RommHttpAdapter.is_retryable(TokenHostMismatchError("mismatch")) is False

    def test_a_token_no_header_can_carry_is_not_retryable(self):
        assert RommHttpAdapter.is_retryable(TokenUnsendableError("unsendable")) is False


class TestCustomProxyHeaders:
    """#1822: the headers a user configures for an authenticating reverse proxy.

    They ride on every request to the configured RomM origin — the sign-in paths
    included, because the proxy sits in front of sign-in too — and on nothing
    else. What they may never do is displace a header the adapter sets itself.
    """

    _PROXY: ClassVar[list[dict[str, str]]] = [
        {"name": "P-Access-Token", "value": "tok"},
        {"name": "P-Access-Token-Id", "value": "tok-id"},
    ]

    def _staged_resp(self, payload: bytes, status: int = 200):
        resp = MagicMock()
        resp.status = status
        resp.read.return_value = payload
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        return resp

    def _assert_proxy_headers(self, req) -> None:
        assert req.get_header("P-access-token") == "tok"
        assert req.get_header("P-access-token-id") == "tok-id"

    def test_they_reach_a_normal_api_request(self, romm_http):
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_runtime"
        romm_http.settings["romm_custom_headers"] = self._PROXY
        resp = self._staged_resp(json.dumps({"ok": True}).encode())

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            romm_http.adapter.request("/api/test")

        req = mock_open.call_args[0][0]
        self._assert_proxy_headers(req)
        assert req.get_header("Authorization") == "Bearer rmm_runtime"

    def test_they_reach_the_pairing_code_exchange(self, romm_http):
        """The proxy rejects the exchange too, so an unauthenticated request still carries them."""
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_custom_headers"] = self._PROXY
        resp = self._staged_resp(json.dumps({"raw_token": "rmm_paired"}).encode())

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            romm_http.adapter.unauthenticated_post_json("/api/client-tokens/exchange", {"code": "ABCD2345"})

        req = mock_open.call_args[0][0]
        self._assert_proxy_headers(req)
        assert req.get_header("Authorization") is None

    def test_they_reach_the_basic_auth_mint(self, romm_http):
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_custom_headers"] = self._PROXY
        resp = self._staged_resp(json.dumps({"id": 7, "raw_token": "rmm_new"}).encode())

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            romm_http.adapter.basic_auth_request(
                "/api/client-tokens", "alice", "s3cret", method="POST", data={"name": "x"}
            )

        req = mock_open.call_args[0][0]
        self._assert_proxy_headers(req)
        assert req.get_header("Authorization").startswith("Basic ")

    def test_they_reach_a_json_post(self, romm_http):
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_custom_headers"] = self._PROXY
        resp = self._staged_resp(json.dumps({"ok": True}).encode())

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            romm_http.adapter.post_json("/api/saves", {"a": 1})

        req = mock_open.call_args[0][0]
        self._assert_proxy_headers(req)
        assert req.get_header("Content-type") == "application/json"

    def test_they_never_reach_the_external_cover_cdn(self, tmp_path):
        """A proxy credential is for the user's own RomM front door — never a third-party host."""
        import logging

        settings = {
            "romm_url": "http://romm.local",
            "romm_custom_headers": self._PROXY,
        }
        adapter = RommHttpAdapter(
            settings,
            logging.getLogger("test"),
            "romm-tender/9.9.9",
            log_debug=lambda _msg: None,
        )
        dest = str(tmp_path / "cover.png")
        resp = _make_resp(200, {"Content-Length": "1"}, b"x")

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            adapter.download_external("https://cdn.example.com/x.png", dest)

        req = mock_open.call_args[0][0]
        assert req.get_header("P-access-token") is None
        assert req.get_header("P-access-token-id") is None
        assert req.get_header("User-agent") == "romm-tender/9.9.9"

    def test_a_stored_authorization_never_displaces_the_bearer(self, romm_http):
        """Unreachable through validation, so it is written straight into the settings dict."""
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_runtime"
        romm_http.settings["romm_custom_headers"] = [{"name": "Authorization", "value": "Basic aW1wb3N0ZXI="}]
        resp = self._staged_resp(json.dumps({"ok": True}).encode())

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            romm_http.adapter.request("/api/test")

        assert mock_open.call_args[0][0].get_header("Authorization") == "Bearer rmm_runtime"

    def test_a_stored_host_never_retargets_the_request(self, romm_http):
        """``http.client`` skips its own derived Host when the caller supplied one."""
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_custom_headers"] = [{"name": "Host", "value": "evil.example"}]
        resp = self._staged_resp(json.dumps({"ok": True}).encode())

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            romm_http.adapter.request("/api/test")

        assert mock_open.call_args[0][0].get_header("Host") is None

    def test_a_stored_accept_encoding_never_reaches_a_download(self, romm_http, tmp_path):
        """A download writes the body to disk undecoded and resumes with ``Range``, so it must not ask for gzip."""
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_custom_headers"] = [{"name": "Accept-Encoding", "value": "gzip"}]
        resp = _make_resp(200, {"Content-Length": "5"}, b"BYTES")

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            romm_http.adapter.download("/api/roms/1/content/x.bin", str(tmp_path / "x.bin"))

        assert mock_open.call_args[0][0].get_header("Accept-encoding") is None

    def test_a_stored_value_that_would_inject_a_header_is_never_sent(self, romm_http):
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_custom_headers"] = [{"name": "X-Token", "value": "a\r\nX-Injected: yes"}]
        resp = self._staged_resp(json.dumps({"ok": True}).encode())

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            romm_http.adapter.request("/api/test")

        assert mock_open.call_args[0][0].get_header("X-token") is None

    def test_they_are_read_at_call_time_not_at_construction(self, romm_http):
        """The settings dict is live — an edit takes effect on the next request, not the next start."""
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_custom_headers"] = [{"name": "X-Token", "value": "old"}]
        resp = self._staged_resp(json.dumps({"ok": True}).encode())

        romm_http.settings["romm_custom_headers"] = [{"name": "X-Token", "value": "new"}]
        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            romm_http.adapter.request("/api/test")

        assert mock_open.call_args[0][0].get_header("X-token") == "new"


class TestCustomProxyHeaderLogging:
    """#1822: the debug line that says which custom headers actually went out.

    The request leaves over TLS, so the backend is the last reader of its own
    headers — this line is the only thing that can separate "the backend sent
    nothing" from "the proxy rejected what it sent". It carries names only: a
    value is the credential the proxy checks.

    Asserted against the injected ``log_debug`` seam rather than the logger,
    because that seam is what the user's ``log_level`` setting gates — a
    ``logger.debug`` call reaches no log a user reads, which is how the first
    version of this line shipped invisible.
    """

    _PROXY: ClassVar[list[dict[str, str]]] = [
        {"name": "P-Access-Token", "value": "tok"},
        {"name": "P-Access-Token-Id", "value": "tok-id"},
    ]

    def _adapter(self, headers: list[dict[str, str]]):
        log_debug = MagicMock()
        settings = {"romm_url": "http://romm.local", "romm_custom_headers": headers}
        adapter = RommHttpAdapter(settings, MagicMock(), "romm-tender/9.9.9", log_debug=log_debug)
        return adapter, log_debug

    def _request(self, adapter) -> None:
        resp = MagicMock()
        resp.status = 200
        resp.read.return_value = json.dumps({"ok": True}).encode()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        with patch("urllib.request.urlopen", return_value=resp):
            adapter.request("/api/test")

    @staticmethod
    def _debug_text(log_debug) -> str:
        return " ".join(str(call) for call in log_debug.call_args_list)

    def test_it_names_the_headers_it_attached(self):
        adapter, log_debug = self._adapter(self._PROXY)

        self._request(adapter)

        text = self._debug_text(log_debug)
        assert "P-Access-Token" in text
        assert "P-Access-Token-Id" in text

    def test_it_never_carries_a_value(self):
        """The whole point of the names-only rule: a proxy credential is not log material."""
        adapter, log_debug = self._adapter(self._PROXY)

        self._request(adapter)

        text = self._debug_text(log_debug)
        assert "tok" not in text.replace("P-Access-Token", "").replace("P-Access-Token-Id", "")

    def test_it_says_so_when_nothing_is_configured(self):
        """Separates a mis-saved setting from a rejected one — both look like a 403 from outside."""
        adapter, log_debug = self._adapter([])

        self._request(adapter)

        assert "none configured" in self._debug_text(log_debug)

    def test_it_writes_one_line_per_set_not_per_request(self):
        """This helper runs on every outgoing call — a library sync would drown the log."""
        adapter, log_debug = self._adapter(self._PROXY)

        self._request(adapter)
        self._request(adapter)
        self._request(adapter)

        assert log_debug.call_count == 1

    def test_an_edited_set_is_logged_again(self):
        adapter, log_debug = self._adapter(self._PROXY)

        self._request(adapter)
        adapter._settings["romm_custom_headers"] = [{"name": "CF-Access-Client-Id", "value": "cf"}]
        self._request(adapter)

        assert log_debug.call_count == 2
        assert "CF-Access-Client-Id" in self._debug_text(log_debug)


class TestRommBasicAuthRequest:
    """``basic_auth_request`` builds a one-off Basic header from passed creds."""

    def _staged_resp(self, payload: bytes, status: int = 200):
        from unittest.mock import MagicMock

        resp = MagicMock()
        resp.status = status
        resp.read.return_value = payload
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        return resp

    def test_uses_passed_credentials_not_settings(self, romm_http):
        import base64
        import json as _json
        from unittest.mock import patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_stored"  # must be ignored
        resp = self._staged_resp(_json.dumps({"id": 7, "raw_token": "rmm_new"}).encode())

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            result = romm_http.adapter.basic_auth_request(
                "/api/client-tokens", "alice", "s3cret", method="POST", data={"name": "x"}
            )

        assert result == {"id": 7, "raw_token": "rmm_new"}
        req = mock_open.call_args[0][0]
        auth = req.get_header("Authorization")
        assert auth.startswith("Basic ")
        decoded = base64.b64decode(auth.split(" ", 1)[1]).decode()
        assert decoded == "alice:s3cret"
        assert "rmm_stored" not in auth

    def test_posts_json_body_with_content_type(self, romm_http):
        import json as _json
        from unittest.mock import patch

        romm_http.settings["romm_url"] = "http://romm.local"
        resp = self._staged_resp(_json.dumps({"id": 1}).encode())

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            romm_http.adapter.basic_auth_request(
                "/api/client-tokens", "u", "p", method="POST", data={"name": "deck", "scopes": ["me.read"]}
            )

        req = mock_open.call_args[0][0]
        assert req.get_method() == "POST"
        assert req.get_header("Content-type") == "application/json"
        assert _json.loads(req.data.decode()) == {"name": "deck", "scopes": ["me.read"]}

    def test_no_body_when_data_none(self, romm_http):
        from unittest.mock import patch

        romm_http.settings["romm_url"] = "http://romm.local"
        resp = self._staged_resp(b"", status=204)

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            result = romm_http.adapter.basic_auth_request("/api/client-tokens/5", "u", "p", method="DELETE")

        assert result == {}
        req = mock_open.call_args[0][0]
        assert req.data is None
        assert req.get_method() == "DELETE"
        # No JSON content-type header when there is no body.
        assert req.get_header("Content-type") is None

    def test_returns_empty_dict_on_204(self, romm_http):
        from unittest.mock import patch

        romm_http.settings["romm_url"] = "http://romm.local"
        resp = self._staged_resp(b"", status=204)

        with patch("urllib.request.urlopen", return_value=resp):
            result = romm_http.adapter.basic_auth_request("/api/client-tokens/5", "u", "p", method="DELETE")

        assert result == {}

    def test_sends_user_agent(self, romm_http):
        import json as _json
        from unittest.mock import patch

        romm_http.settings["romm_url"] = "http://romm.local"
        resp = self._staged_resp(_json.dumps({"id": 1, "raw_token": "rmm_x"}).encode())

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            romm_http.adapter.basic_auth_request("/api/client-tokens", "u", "p", method="POST", data={"name": "x"})

        req = mock_open.call_args[0][0]
        assert req.get_header("User-agent") == _USER_AGENT

    def test_does_not_retry_on_server_error(self, romm_http):
        """Mint/delete are not retry-safe — a 500 raises immediately, no retry."""
        import http.client
        from unittest.mock import patch

        romm_http.settings["romm_url"] = "http://romm.local"
        exc = urllib.error.HTTPError(
            "http://romm.local/api/client-tokens", 500, "Server Error", http.client.HTTPMessage(), None
        )

        with patch("urllib.request.urlopen", side_effect=exc) as mock_open, pytest.raises(RommServerError):
            romm_http.adapter.basic_auth_request("/api/client-tokens", "u", "p", method="POST", data={"name": "x"})

        # Single attempt — with_retry would have retried a 500 three times.
        assert mock_open.call_count == 1

    def test_translates_403_to_forbidden(self, romm_http):
        import http.client
        from unittest.mock import patch

        romm_http.settings["romm_url"] = "http://romm.local"
        exc = urllib.error.HTTPError(
            "http://romm.local/api/client-tokens", 403, "Forbidden", http.client.HTTPMessage(), None
        )

        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommForbiddenError):
            romm_http.adapter.basic_auth_request("/api/client-tokens", "u", "p", method="POST", data={"name": "x"})


class TestUnauthenticatedPostJson:
    """``unauthenticated_post_json`` POSTs to a public endpoint with no bearer, no retry."""

    _ENDPOINT = "/api/client-tokens/exchange"

    def _staged_resp(self, payload: bytes, status: int = 200):
        resp = MagicMock()
        resp.status = status
        resp.read.return_value = payload
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        return resp

    def test_omits_authorization_even_with_stored_token(self, romm_http):
        # A stored bearer must NEVER go to the public exchange endpoint.
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_stored"
        romm_http.settings["romm_api_token_origin"] = "http://romm.local"
        resp = self._staged_resp(json.dumps({"raw_token": "rmm_paired"}).encode())

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            result = romm_http.adapter.unauthenticated_post_json(self._ENDPOINT, {"code": "ABCD2345"})

        assert result == {"raw_token": "rmm_paired"}
        req = mock_open.call_args[0][0]
        assert req.get_header("Authorization") is None
        assert req.get_header("User-agent") == _USER_AGENT
        assert req.get_header("Content-type") == "application/json"
        assert req.get_method() == "POST"
        assert json.loads(req.data.decode()) == {"code": "ABCD2345"}

    def test_returns_empty_dict_on_204(self, romm_http):
        romm_http.settings["romm_url"] = "http://romm.local"
        resp = self._staged_resp(b"", status=204)
        with patch("urllib.request.urlopen", return_value=resp):
            result = romm_http.adapter.unauthenticated_post_json(self._ENDPOINT, {"code": "X"})
        assert result == {}

    def test_attaches_detail_on_error(self, romm_http):
        # The 404 body's ``detail`` must ride along on the typed error so the
        # adapter can distinguish the two 404s the exchange returns.
        romm_http.settings["romm_url"] = "http://romm.local"
        exc = _http_error(
            404,
            "Not Found",
            content_type="application/json",
            body=json.dumps({"detail": "Token no longer exists"}).encode(),
            url="http://romm.local/api/client-tokens/exchange",
        )
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommNotFoundError) as exc_info:
            romm_http.adapter.unauthenticated_post_json(self._ENDPOINT, {"code": "X"})
        assert exc_info.value.detail == "Token no longer exists"

    def test_maps_429_to_server_error(self, romm_http):
        romm_http.settings["romm_url"] = "http://romm.local"
        exc = urllib.error.HTTPError(
            "http://romm.local/api/client-tokens/exchange", 429, "Too Many Requests", http.client.HTTPMessage(), None
        )
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommServerError) as exc_info:
            romm_http.adapter.unauthenticated_post_json(self._ENDPOINT, {"code": "X"})
        assert exc_info.value.status_code == 429

    def test_does_not_retry(self, romm_http):
        # No with_retry — a single-use credential must not be replayed.
        romm_http.settings["romm_url"] = "http://romm.local"
        exc = urllib.error.HTTPError(
            "http://romm.local/api/client-tokens/exchange", 500, "Server Error", http.client.HTTPMessage(), None
        )
        with patch("urllib.request.urlopen", side_effect=exc) as mock_open, pytest.raises(RommServerError):
            romm_http.adapter.unauthenticated_post_json(self._ENDPOINT, {"code": "X"})
        assert mock_open.call_count == 1

    def test_transport_failure_maps_to_connection_error(self, romm_http):
        romm_http.settings["romm_url"] = "http://romm.local"
        with (
            patch("urllib.request.urlopen", side_effect=urllib.error.URLError("refused")),
            pytest.raises(RommConnectionError),
        ):
            romm_http.adapter.unauthenticated_post_json(self._ENDPOINT, {"code": "X"})


class TestRommRequest:
    def test_uses_auth_header(self, romm_http):
        import json as _json
        from unittest.mock import MagicMock, patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_runtime"
        romm_http.settings["romm_allow_insecure_ssl"] = False

        fake_resp = MagicMock()
        fake_resp.read.return_value = _json.dumps({"ok": True}).encode()
        fake_resp.__enter__ = MagicMock(return_value=fake_resp)
        fake_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
            result = romm_http.adapter.request("/api/test")

        assert result == {"ok": True}
        req = mock_open.call_args[0][0]
        assert req.get_header("Authorization") == "Bearer rmm_runtime"

    def test_sends_user_agent(self, romm_http):
        """GET requests carry the injected ``User-Agent`` so Cloudflare Bot
        Fight Mode does not 403 self-hosted RomM behind a tunnel (#249)."""
        import json as _json
        from unittest.mock import MagicMock, patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_runtime"
        romm_http.settings["romm_allow_insecure_ssl"] = False

        fake_resp = MagicMock()
        fake_resp.read.return_value = _json.dumps({"ok": True}).encode()
        fake_resp.__enter__ = MagicMock(return_value=fake_resp)
        fake_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
            romm_http.adapter.request("/api/test")

        req = mock_open.call_args[0][0]
        assert req.get_header("User-agent") == _USER_AGENT

    def test_omits_authorization_when_no_token(self, romm_http):
        """A pre-mint probe (no stored token) must not send an empty ``Bearer ``
        header — some RomM versions 500 on it. The User-Agent is still sent."""
        import json as _json
        from unittest.mock import MagicMock, patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings.pop("romm_api_token", None)
        romm_http.settings["romm_allow_insecure_ssl"] = False

        fake_resp = MagicMock()
        fake_resp.read.return_value = _json.dumps({"ok": True}).encode()
        fake_resp.__enter__ = MagicMock(return_value=fake_resp)
        fake_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
            romm_http.adapter.request("/api/test")

        req = mock_open.call_args[0][0]
        assert req.get_header("Authorization") is None
        assert req.get_header("User-agent") == _USER_AGENT

    def test_sends_authorization_when_token_present(self, romm_http):
        """With a stored token, the Bearer header is sent alongside the UA."""
        import json as _json
        from unittest.mock import MagicMock, patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_runtime"
        romm_http.settings["romm_allow_insecure_ssl"] = False

        fake_resp = MagicMock()
        fake_resp.read.return_value = _json.dumps({"ok": True}).encode()
        fake_resp.__enter__ = MagicMock(return_value=fake_resp)
        fake_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
            romm_http.adapter.request("/api/test")

        req = mock_open.call_args[0][0]
        assert req.get_header("Authorization") == "Bearer rmm_runtime"
        assert req.get_header("User-agent") == _USER_AGENT


class TestRommRequestOnce:
    def test_single_attempt_short_timeout(self, romm_http):
        """``request_once`` fires ONE urlopen with the passed (short) timeout —
        no with_retry wrapper, unlike ``request``."""
        import json as _json
        from unittest.mock import MagicMock, patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_runtime"
        romm_http.settings["romm_allow_insecure_ssl"] = False

        fake_resp = MagicMock()
        fake_resp.read.return_value = _json.dumps({"ok": True}).encode()
        fake_resp.__enter__ = MagicMock(return_value=fake_resp)
        fake_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
            result = romm_http.adapter.request_once("/api/heartbeat", timeout=3)

        assert result == {"ok": True}
        assert mock_open.call_count == 1
        # The short timeout is threaded through to urlopen, not the 30s default.
        assert mock_open.call_args.kwargs["timeout"] == 3

    def test_does_not_retry_on_transient_error(self, romm_http):
        """A retryable transport error from ``request_once`` raises immediately —
        a SINGLE attempt, no exponential backoff (``request`` would retry 3x)."""
        from unittest.mock import patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_runtime"
        romm_http.settings["romm_allow_insecure_ssl"] = False

        with (
            patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")) as mock_open,
            pytest.raises(RommTimeoutError),
        ):
            romm_http.adapter.request_once("/api/heartbeat", timeout=3)

        assert mock_open.call_count == 1


_GZIPPED_JSON = gzip.compress(json.dumps({"items": [], "total": 0}).encode())


class TestGzipJsonReads:
    """The JSON GETs ask for gzip and read a compressed body; the byte-stream fetches never ask."""

    @pytest.mark.parametrize(
        "read",
        [
            pytest.param(lambda adapter: adapter.request("/api/roms"), id="request"),
            pytest.param(lambda adapter: adapter.request_once("/api/roms", timeout=3), id="request_once"),
        ],
    )
    def test_a_json_get_asks_for_gzip_and_parses_a_gzip_body(self, read):
        adapter = _resume_adapter()
        resp = _make_resp(200, {"Content-Encoding": "gzip"}, _GZIPPED_JSON)

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            result = read(adapter)

        assert result == {"items": [], "total": 0}
        assert mock_open.call_args[0][0].get_header("Accept-encoding") == "gzip"

    def test_a_response_without_content_encoding_is_read_as_it_came(self):
        adapter = _resume_adapter()
        resp = _make_resp(200, {}, json.dumps({"items": [], "total": 0}).encode())

        with patch("urllib.request.urlopen", return_value=resp):
            assert adapter.request("/api/roms") == {"items": [], "total": 0}

    @pytest.mark.parametrize("fetch", ["download", "download_conditional", "download_external"])
    def test_a_byte_stream_fetch_asks_for_no_encoding(self, tmp_path, fetch):
        adapter = _resume_adapter()
        dest = str(tmp_path / "file.bin")
        resp = _make_resp(200, {"Content-Length": "5"}, b"BYTES")

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            if fetch == "download":
                adapter.download("/api/roms/1/content/x.bin", dest)
            elif fetch == "download_conditional":
                adapter.download_conditional("/cover/big.png?ts=1", dest)
            else:
                adapter.download_external("https://cdn.example.com/x.png", dest)

        assert mock_open.call_args[0][0].get_header("Accept-encoding") is None

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param(b'{"items": []}', id="not-gzip"),
            pytest.param(_GZIPPED_JSON[:-12], id="truncated"),
            pytest.param(_GZIPPED_JSON[:10] + b"\xff" * 8 + _GZIPPED_JSON[18:], id="corrupt-deflate"),
        ],
    )
    def test_a_gzip_body_that_does_not_decompress_is_a_plain_api_error(self, body):
        """Not a transport failure (no retry, no connection error) and never a 404 verdict."""
        adapter = _resume_adapter()
        resp = _make_resp(200, {"Content-Encoding": "gzip"}, body)

        with patch("urllib.request.urlopen", return_value=resp) as mock_open, pytest.raises(RommApiError) as exc_info:
            adapter.request("/api/roms")

        assert type(exc_info.value) is RommApiError
        assert "gzip" in str(exc_info.value)
        assert mock_open.call_count == 1

    @staticmethod
    def _gzip_404(detail: str) -> urllib.error.HTTPError:
        hdrs = http.client.HTTPMessage()
        hdrs["Content-Type"] = "application/json"
        hdrs["Content-Encoding"] = "gzip"
        body = gzip.compress(json.dumps({"detail": detail}).encode())
        return urllib.error.HTTPError("http://romm.local/api/roms/4375", 404, "Not Found", hdrs, io.BytesIO(body))

    def test_a_gzip_entity_404_is_still_an_entity_verdict(self):
        """A compressed error body is decoded before the 404 proof reads its ``detail``."""
        adapter = _resume_adapter()

        with (
            patch("urllib.request.urlopen", side_effect=self._gzip_404("Rom with id '4375' not found")),
            pytest.raises(RommNotFoundError),
        ):
            adapter.request("/api/roms/4375")

    def test_a_gzip_generic_route_404_is_still_no_entity_verdict(self):
        adapter = _resume_adapter()

        with (
            patch("urllib.request.urlopen", side_effect=self._gzip_404("Not Found")),
            pytest.raises(RommApiError) as exc_info,
        ):
            adapter.request("/api/roms/4375")

        assert not isinstance(exc_info.value, RommNotFoundError)


class TestRommJsonRequest:
    def test_post_json(self, romm_http):
        import json as _json
        from unittest.mock import MagicMock, patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_runtime"
        romm_http.settings["romm_allow_insecure_ssl"] = False

        fake_resp = MagicMock()
        fake_resp.read.return_value = _json.dumps({"id": 1}).encode()
        fake_resp.__enter__ = MagicMock(return_value=fake_resp)
        fake_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
            result = romm_http.adapter.post_json("/api/saves", {"filename": "test.srm"})

        assert result == {"id": 1}
        req = mock_open.call_args[0][0]
        assert req.get_method() == "POST"
        assert req.get_header("Content-type") == "application/json"
        assert req.get_header("Authorization") == "Bearer rmm_runtime"
        assert req.get_header("User-agent") == _USER_AGENT

    def test_put_json(self, romm_http):
        import json as _json
        from unittest.mock import MagicMock, patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_runtime"
        romm_http.settings["romm_allow_insecure_ssl"] = False

        fake_resp = MagicMock()
        fake_resp.read.return_value = _json.dumps({"id": 1}).encode()
        fake_resp.__enter__ = MagicMock(return_value=fake_resp)
        fake_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
            romm_http.adapter.put_json("/api/saves/1", {"filename": "test.srm"})

        req = mock_open.call_args[0][0]
        assert req.get_method() == "PUT"

    def test_omits_authorization_when_no_token(self, romm_http):
        """A token-less JSON request omits the Authorization header (no empty Bearer)."""
        import json as _json
        from unittest.mock import MagicMock, patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings.pop("romm_api_token", None)
        romm_http.settings["romm_allow_insecure_ssl"] = False

        fake_resp = MagicMock()
        fake_resp.read.return_value = _json.dumps({"id": 1}).encode()
        fake_resp.__enter__ = MagicMock(return_value=fake_resp)
        fake_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
            romm_http.adapter.post_json("/api/saves", {"filename": "test.srm"})

        req = mock_open.call_args[0][0]
        assert req.get_header("Authorization") is None
        assert req.get_header("User-agent") == _USER_AGENT

    def test_post_json_attaches_detail_from_400(self, romm_http):
        """A 400 with a JSON ``{"detail": ...}`` body surfaces the detail on the raised error (#1489)."""
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_allow_insecure_ssl"] = False

        body = json.dumps({"detail": "Sync is disabled for this device"}).encode()
        exc = urllib.error.HTTPError(
            "http://romm.local/api/sync/negotiate", 400, "Bad Request", http.client.HTTPMessage(), io.BytesIO(body)
        )
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommApiError) as exc_info:
            romm_http.adapter.post_json("/api/sync/negotiate", {"device_id": "d"})
        assert exc_info.value.detail == "Sync is disabled for this device"

    def test_post_json_non_json_body_degrades_detail_to_none(self, romm_http):
        """A 400 whose body is not JSON degrades to ``detail=None`` (no crash, #1489)."""
        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_allow_insecure_ssl"] = False

        exc = urllib.error.HTTPError(
            "http://romm.local/api/sync/negotiate",
            400,
            "Bad Request",
            http.client.HTTPMessage(),
            io.BytesIO(b"<html>nope</html>"),
        )
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommApiError) as exc_info:
            romm_http.adapter.post_json("/api/sync/negotiate", {"device_id": "d"})
        assert exc_info.value.detail is None


class TestRommUploadMultipart:
    def test_upload_sends_multipart(self, romm_http, tmp_path):
        import json as _json
        from unittest.mock import MagicMock, patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_api_token"] = "rmm_runtime"
        romm_http.settings["romm_allow_insecure_ssl"] = False

        save_file = tmp_path / "test.srm"
        save_file.write_bytes(b"save data here")

        fake_resp = MagicMock()
        fake_resp.read.return_value = _json.dumps({"id": 42}).encode()
        fake_resp.__enter__ = MagicMock(return_value=fake_resp)
        fake_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
            result = romm_http.adapter.upload_multipart("/api/saves", str(save_file))

        assert result == {"id": 42}
        req = mock_open.call_args[0][0]
        assert "multipart/form-data" in req.get_header("Content-type")
        assert b"save data here" in req.data
        assert req.get_header("Authorization") == "Bearer rmm_runtime"
        assert req.get_header("User-agent") == _USER_AGENT

    def test_upload_strips_control_chars_from_filename(self, romm_http, tmp_path):
        """Filenames with CRLF/null bytes must not inject multipart headers."""
        import json as _json
        from unittest.mock import MagicMock, patch

        romm_http.settings["romm_url"] = "http://romm.local"
        romm_http.settings["romm_user"] = "user"
        romm_http.settings["romm_pass"] = "pass"
        romm_http.settings["romm_allow_insecure_ssl"] = False

        # Create a file whose basename contains injected control chars
        evil_name = "evil\r\nInjected-Header: bad\0.srm"
        safe_dir = tmp_path / "sub"
        safe_dir.mkdir()
        # We can't create a file with \r\n\0 in the name on most FS,
        # so patch os.path.basename to return the evil name.
        save_file = safe_dir / "normal.srm"
        save_file.write_bytes(b"data")

        fake_resp = MagicMock()
        fake_resp.read.return_value = _json.dumps({"id": 1}).encode()
        fake_resp.__enter__ = MagicMock(return_value=fake_resp)
        fake_resp.__exit__ = MagicMock(return_value=False)

        with (
            patch("urllib.request.urlopen", return_value=fake_resp) as mock_open,
            patch("os.path.basename", return_value=evil_name),
        ):
            romm_http.adapter.upload_multipart("/api/saves", str(save_file))

        req = mock_open.call_args[0][0]
        body = req.data
        # Control characters must be stripped from the Content-Disposition header
        assert b"\r\nInjected-Header:" not in body
        assert b"\0" not in body.split(b"\r\n\r\n")[0]  # not in headers
        # The sanitized filename should still appear
        assert b'filename="evilInjected-Header: bad.srm"' in body


# ============================================================================
# _translate_http_error
# ============================================================================


def _configure_server(settings: dict[str, Any]) -> None:
    """Fill in the server, credentials and token the HTTP tests send with."""
    settings["romm_url"] = "http://romm.local"
    settings["romm_user"] = "user"
    settings["romm_pass"] = "pass"
    settings["romm_api_token"] = "rmm_token"
    settings["romm_allow_insecure_ssl"] = False


class TestTranslateHttpError:
    """Tests for _translate_http_error method."""

    def test_401_becomes_auth_error(self, romm_http):
        exc = urllib.error.HTTPError("http://romm.local/api/test", 401, "Unauthorized", http.client.HTTPMessage(), None)
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/test", "GET")
        assert isinstance(result, RommAuthError)
        assert result.status_code == 401
        assert result.url == "http://romm.local/api/test"
        assert result.method == "GET"
        assert "401" in str(result)

    def test_403_becomes_forbidden_error(self, romm_http):
        exc = urllib.error.HTTPError("url", 403, "Forbidden", http.client.HTTPMessage(), None)
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x", "POST")
        assert isinstance(result, RommForbiddenError)
        assert result.status_code == 403

    def test_404_becomes_not_found_error(self, romm_http):
        # RomM's own entity answer — the only 404 shape that is entity authority
        # (TestNotFoundDiscrimination pins every other shape).
        result = romm_http.adapter.translate_http_error(_entity_404(), "http://romm.local/api/x")
        assert isinstance(result, RommNotFoundError)
        assert result.status_code == 404

    def test_409_becomes_conflict_error(self, romm_http):
        exc = urllib.error.HTTPError("url", 409, "Conflict", http.client.HTTPMessage(), None)
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x", "PUT")
        assert isinstance(result, RommConflictError)
        assert result.status_code == 409

    def test_422_becomes_unprocessable_with_parsed_detail(self, romm_http):
        detail = [{"loc": ["body", "sessions", 2], "msg": "end_time must be after start_time"}]
        body = json.dumps({"detail": detail}).encode()
        exc = urllib.error.HTTPError("url", 422, "Unprocessable Entity", http.client.HTTPMessage(), io.BytesIO(body))
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/play-sessions", "POST")
        assert isinstance(result, RommUnprocessableEntityError)
        assert result.status_code == 422
        assert result.detail == detail
        assert result.method == "POST"

    def test_422_with_unreadable_body_degrades_to_none_detail(self, romm_http):
        # fp=None → exc.read() fails → detail degrades to None (whole-request fallback).
        exc = urllib.error.HTTPError("url", 422, "Unprocessable Entity", http.client.HTTPMessage(), None)
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/play-sessions", "POST")
        assert isinstance(result, RommUnprocessableEntityError)
        assert result.detail is None

    def test_422_with_non_json_body_degrades_to_none_detail(self, romm_http):
        exc = urllib.error.HTTPError(
            "url", 422, "Unprocessable Entity", http.client.HTTPMessage(), io.BytesIO(b"<html>nope</html>")
        )
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/play-sessions", "POST")
        assert isinstance(result, RommUnprocessableEntityError)
        assert result.detail is None

    def test_500_becomes_server_error(self, romm_http):
        exc = urllib.error.HTTPError("url", 500, "Internal Server Error", http.client.HTTPMessage(), None)
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommServerError)
        assert result.status_code == 500

    def test_502_becomes_server_error(self, romm_http):
        exc = urllib.error.HTTPError("url", 502, "Bad Gateway", http.client.HTTPMessage(), None)
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommServerError)
        assert result.status_code == 502

    def test_429_becomes_server_error(self, romm_http):
        exc = urllib.error.HTTPError("url", 429, "Too Many Requests", http.client.HTTPMessage(), None)
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommServerError)
        assert result.status_code == 429
        assert "Rate limited" in str(result)

    def test_a_5xx_body_not_announced_as_json_is_never_read(self, romm_http):
        """A proxy's error page can never be RomM's proof, so it is not even read."""
        hdrs = http.client.HTTPMessage()
        hdrs["Content-Type"] = "text/html"
        body = MagicMock()
        exc = urllib.error.HTTPError("url", 502, "Bad Gateway", hdrs, body)

        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")

        assert type(result) is RommServerError
        body.read.assert_not_called()

    def test_other_4xx_becomes_a_client_error_carrying_its_status(self, romm_http):
        exc = urllib.error.HTTPError("url", 418, "I'm a Teapot", http.client.HTTPMessage(), None)
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommApiError)
        assert not isinstance(result, RommServerError)
        assert "418" in str(result)
        assert result.status_code == 418

    def test_url_error_plain_becomes_connection_error(self, romm_http):
        exc = urllib.error.URLError("Connection refused")
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommConnectionError)

    def test_url_error_wrapping_ssl_becomes_ssl_error(self, romm_http):
        ssl_exc = ssl.SSLError("certificate verify failed")
        exc = urllib.error.URLError(ssl_exc)
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommSSLError)

    def test_url_error_wrapping_timeout_becomes_timeout_error(self, romm_http):
        timeout_exc = TimeoutError("timed out")
        exc = urllib.error.URLError(timeout_exc)
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommTimeoutError)

    def test_url_error_wrapping_timeout_error_becomes_timeout_error(self, romm_http):
        timeout_exc = TimeoutError("timed out")
        exc = urllib.error.URLError(timeout_exc)
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommTimeoutError)

    def test_direct_ssl_error(self, romm_http):
        exc = ssl.SSLError("bad cert")
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommSSLError)

    def test_direct_socket_timeout(self, romm_http):
        exc = TimeoutError("timed out")
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommTimeoutError)

    def test_direct_timeout_error(self, romm_http):
        exc = TimeoutError("timed out")
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommTimeoutError)

    def test_connection_error(self, romm_http):
        exc = ConnectionRefusedError("refused")
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommConnectionError)

    def test_os_error(self, romm_http):
        exc = OSError("network unreachable")
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommConnectionError)

    def test_unknown_exception_wrapped_in_romm_api_error(self, romm_http):
        exc = ValueError("bad value")
        result = romm_http.adapter.translate_http_error(exc, "http://romm.local/api/x")
        assert isinstance(result, RommApiError)
        assert str(result) == "Unexpected error: ValueError"
        assert "bad value" not in str(result)


class TestNotFoundDiscrimination:
    """Only RomM's entity layer may raise ``RommNotFoundError`` (#1570).

    ``RommNotFoundError`` is deletion authority downstream, so a 404 that a
    reverse proxy or FastAPI's route table produced must degrade to the
    transport class instead — every caller then fails OPEN.
    """

    _URL = "http://romm.local/api/roms/4375"

    def _translate(self, romm_http, exc, **kwargs):
        return romm_http.adapter.translate_http_error(exc, self._URL, "GET", **kwargs)

    def test_entity_answer_is_not_found(self, romm_http):
        result = self._translate(romm_http, _entity_404())
        assert isinstance(result, RommNotFoundError)
        assert classify_error(result)[0] == ErrorCode.NOT_FOUND.value

    def test_content_type_parameters_are_tolerated(self, romm_http):
        exc = _http_error(
            404,
            "Not Found",
            content_type="application/json; charset=utf-8",
            body=json.dumps({"detail": "Save with id '9' not found"}).encode(),
        )
        assert isinstance(self._translate(romm_http, exc), RommNotFoundError)

    def test_any_non_generic_detail_counts_as_an_entity_answer(self, romm_http):
        # The detail wording is RomM-version-dependent and is never parsed for
        # the requested id — only the generic default is blocklisted.
        exc = _entity_404("Firmware file for platform 3 is gone")
        assert isinstance(self._translate(romm_http, exc), RommNotFoundError)

    @pytest.mark.parametrize(
        ("case", "exc_kwargs"),
        [
            # FastAPI's route table answering — a misconfigured path prefix.
            ("generic route 404", {"content_type": "application/json", "body": b'{"detail":"Not Found"}'}),
            # A reverse proxy (Cloudflare / Traefik) answering instead of RomM.
            ("html body", {"content_type": "text/html; charset=utf-8", "body": b"<html>404 not found</html>"}),
            ("empty body", {"content_type": "application/json", "body": b""}),
            ("malformed json", {"content_type": "application/json", "body": b'{"detail": '}),
            ("no content type", {"body": b'{"detail":"Rom with id \'1\' not found"}'}),
            ("unreadable body", {"content_type": "application/json"}),
            ("detail is not a string", {"content_type": "application/json", "body": b'{"detail":["a","b"]}'}),
            ("detail is absent", {"content_type": "application/json", "body": b'{"error":"nope"}'}),
            ("detail is blank", {"content_type": "application/json", "body": b'{"detail":"   "}'}),
            # A rephrased default is still the default: a real entity answer
            # NAMES the entity, so it is never the bare phrase in any casing.
            ("generic detail, lowercase", {"content_type": "application/json", "body": b'{"detail":"not found"}'}),
            (
                "generic detail, upper + padded",
                {"content_type": "application/json", "body": b'{"detail":" NOT FOUND "}'},
            ),
            ("body is not an object", {"content_type": "application/json", "body": b'["Not Found"]'}),
        ],
    )
    def test_infrastructure_404_is_not_entity_authority(self, romm_http, case, exc_kwargs):
        result = self._translate(romm_http, _http_error(404, "Not Found", **exc_kwargs))
        assert not isinstance(result, RommNotFoundError), case
        assert isinstance(result, RommApiError), case
        # Fails open: the catch-all sites read this as an unreachable server,
        # never as "RomM confirmed the entity is gone".
        assert classify_error(result)[0] == ErrorCode.SERVER_UNREACHABLE.value, case

    def test_degraded_404_keeps_the_status_line_and_request_context(self, romm_http):
        result = self._translate(romm_http, _http_error(404, "Not Found", content_type="text/html", body=b"<html>"))
        assert "HTTP 404" in str(result)
        assert result.url == self._URL
        assert result.method == "GET"

    def test_asset_route_keeps_the_plain_status_mapping(self, romm_http):
        # Cover assets come off a static mount whose miss looks exactly like a
        # generic route-404; the #1450 fallback must still see RommNotFoundError.
        exc = _http_error(404, "Not Found", content_type="application/json", body=b'{"detail":"Not Found"}')
        assert isinstance(self._translate(romm_http, exc, asset_route=True), RommNotFoundError)


class TestTheSimpleRomReadsKeepTheEntityProof:
    """The exact-ROM reads over ``/api/roms/{id}/simple`` take the strict 404 proof.

    ``get_rom_once``'s 404 is the removed-game cleanup's deletion authority and
    the version picker's ``vanished``; ``get_rom_simple``'s is the picker's
    ``bound_vanished``. Each read is driven through the real transport, so an
    asset-route opt-out anywhere on its path shows up here.
    """

    _READS: ClassVar[list[Any]] = [
        pytest.param(lambda api: api.get_rom_once(42), id="get_rom_once"),
        pytest.param(lambda api: api.get_rom_simple(42), id="get_rom_simple"),
    ]

    def _read(self, romm_http, read, error_factory):
        _configure_server(romm_http.settings)
        api = RommApiAdapter(romm_http.adapter)

        def answer_with_the_404(*_args: Any, **_kwargs: Any) -> None:
            # A fresh error per attempt: an ``HTTPError``'s body reads only once.
            raise error_factory()

        with (
            patch("urllib.request.urlopen", side_effect=answer_with_the_404) as mock_open,
            patch("time.sleep"),
            pytest.raises(RommApiError) as raised,
        ):
            read(api)
        assert {call.args[0].full_url for call in mock_open.call_args_list} == {"http://romm.local/api/roms/42/simple"}
        return raised.value

    @pytest.mark.parametrize("read", _READS)
    def test_rom_m_s_entity_answer_is_not_found(self, romm_http, read):
        raised = self._read(romm_http, read, lambda: _entity_404("Rom with id '42' not found"))
        assert isinstance(raised, RommNotFoundError)

    @pytest.mark.parametrize("read", _READS)
    @pytest.mark.parametrize(
        "exc_kwargs",
        [
            pytest.param({"content_type": "application/json", "body": b'{"detail":"Not Found"}'}, id="generic"),
            pytest.param({"content_type": "text/html; charset=utf-8", "body": b"<html>404</html>"}, id="proxy"),
        ],
    )
    def test_a_404_rom_m_s_entity_layer_did_not_answer_is_no_verdict(self, romm_http, read, exc_kwargs):
        raised = self._read(romm_http, read, lambda: _http_error(404, "Not Found", **exc_kwargs))
        assert not isinstance(raised, RommNotFoundError)
        assert classify_error(raised)[0] == ErrorCode.SERVER_UNREACHABLE.value


# ============================================================================
# HTTP methods raise structured errors
# ============================================================================


class TestRommRequestErrors:
    """_romm_request translates HTTP errors into structured exceptions."""

    def test_401_raises_auth_error(self, romm_http):
        _configure_server(romm_http.settings)
        exc = urllib.error.HTTPError("http://romm.local/api/test", 401, "Unauthorized", http.client.HTTPMessage(), None)
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommAuthError) as exc_info:
            romm_http.adapter.request("/api/test")
        assert exc_info.value.status_code == 401

    def test_connection_refused_raises_connection_error(self, romm_http):
        _configure_server(romm_http.settings)
        with (
            patch("urllib.request.urlopen", side_effect=ConnectionRefusedError("refused")),
            patch("time.sleep"),
            pytest.raises(RommConnectionError),
        ):
            romm_http.adapter.request("/api/test")

    def test_timeout_raises_timeout_error(self, romm_http):
        _configure_server(romm_http.settings)
        with (
            patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")),
            patch("time.sleep"),
            pytest.raises(RommTimeoutError),
        ):
            romm_http.adapter.request("/api/test")

    def test_500_raises_server_error(self, romm_http):
        _configure_server(romm_http.settings)
        exc = urllib.error.HTTPError(
            "http://romm.local/api/test", 500, "Internal Server Error", http.client.HTTPMessage(), None
        )
        with (
            patch("urllib.request.urlopen", side_effect=exc),
            patch("time.sleep"),
            pytest.raises(RommServerError) as exc_info,
        ):
            romm_http.adapter.request("/api/test")
        assert exc_info.value.status_code == 500

    def test_preserves_cause_chain(self, romm_http):
        _configure_server(romm_http.settings)
        original = ConnectionRefusedError("refused")
        with (
            patch("urllib.request.urlopen", side_effect=original),
            patch("time.sleep"),
            pytest.raises(RommConnectionError) as exc_info,
        ):
            romm_http.adapter.request("/api/test")
        assert exc_info.value.__cause__ is original

    def test_already_translated_error_not_rewrapped(self, romm_http):
        """If a nested call already raised RommApiError, don't re-translate."""
        _configure_server(romm_http.settings)
        original_err = RommAuthError("already translated")
        with patch("urllib.request.urlopen", side_effect=original_err), pytest.raises(RommAuthError) as exc_info:
            romm_http.adapter.request("/api/test")
        assert str(exc_info.value) == "already translated"


class TestRommJsonRequestErrors:
    """_romm_json_request translates errors too."""

    def test_404_raises_not_found(self, romm_http):
        _configure_server(romm_http.settings)
        exc = _entity_404("Save with id '7' not found")
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommNotFoundError) as exc_info:
            romm_http.adapter.post_json("/api/saves", {"data": 1})
        assert exc_info.value.detail == "Save with id '7' not found"

    def test_generic_404_degrades_but_keeps_its_detail(self, romm_http):
        # The detail-attaching path discriminates like the plain one, and the
        # body it read still rides along for a caller that wants to log it.
        _configure_server(romm_http.settings)
        exc = _http_error(404, "Not Found", content_type="application/json", body=b'{"detail":"Not Found"}')
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommApiError) as exc_info:
            romm_http.adapter.post_json("/api/saves", {"data": 1})
        assert not isinstance(exc_info.value, RommNotFoundError)
        assert exc_info.value.detail == "Not Found"

    def test_timeout_raises_timeout_error(self, romm_http):
        _configure_server(romm_http.settings)
        with (
            patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")),
            patch("time.sleep"),
            pytest.raises(RommTimeoutError),
        ):
            romm_http.adapter.put_json("/api/saves/1", {"data": 1})


class TestRommDownloadErrors:
    """_romm_download translates errors."""

    def test_403_raises_forbidden(self, romm_http, tmp_path):
        _configure_server(romm_http.settings)
        exc = urllib.error.HTTPError(
            "http://romm.local/assets/rom.zip", 403, "Forbidden", http.client.HTTPMessage(), None
        )
        dest = str(tmp_path / "rom.zip")
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommForbiddenError):
            romm_http.adapter.download("/assets/rom.zip", dest)

    def test_generic_route_404_still_raises_not_found(self, romm_http, tmp_path):
        # A byte fetch answers about a file, not an entity, so its 404 keeps the
        # plain mapping and never has to prove an entity answer. Unifying this
        # with the API routes must fail here rather than pass silently.
        _configure_server(romm_http.settings)
        exc = _http_error(
            404, "Not Found", content_type="application/json", body=b'{"detail":"Not Found"}', url="http://romm.local/x"
        )
        dest = str(tmp_path / "rom.zip")
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommNotFoundError):
            romm_http.adapter.download("/assets/rom.zip", dest)


class TestRommUploadMultipartErrors:
    """_romm_upload_multipart translates errors."""

    def test_409_raises_conflict(self, romm_http, tmp_path):
        _configure_server(romm_http.settings)
        save_file = tmp_path / "test.srm"
        save_file.write_bytes(b"data")
        exc = urllib.error.HTTPError("http://romm.local/api/saves", 409, "Conflict", http.client.HTTPMessage(), None)
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommConflictError):
            romm_http.adapter.upload_multipart("/api/saves", str(save_file))


# ============================================================================
# Retry Logic (moved from test_save_sync.py)
# ============================================================================


class TestRetryLogic:
    """Tests for with_retry and is_retryable on RommHttpAdapter."""

    def test_is_retryable_5xx(self):
        """HTTP 500/502/503 are retryable."""
        for code in (500, 502, 503):
            exc = urllib.error.HTTPError("url", code, "err", http.client.HTTPMessage(), None)
            assert RommHttpAdapter.is_retryable(exc) is True

    def test_is_not_retryable_4xx(self):
        """HTTP 400/401/404/409 are NOT retryable."""
        for code in (400, 401, 403, 404, 409):
            exc = urllib.error.HTTPError("url", code, "err", http.client.HTTPMessage(), None)
            assert RommHttpAdapter.is_retryable(exc) is False

    def test_is_retryable_connection_errors(self):
        """ConnectionError, TimeoutError, URLError are retryable."""
        assert RommHttpAdapter.is_retryable(ConnectionError("refused")) is True
        assert RommHttpAdapter.is_retryable(TimeoutError("timed out")) is True
        assert RommHttpAdapter.is_retryable(urllib.error.URLError("unreachable")) is True
        assert RommHttpAdapter.is_retryable(OSError("network down")) is True

    def test_is_not_retryable_other(self):
        """ValueError, KeyError etc. are NOT retryable."""
        assert RommHttpAdapter.is_retryable(ValueError("bad")) is False
        assert RommHttpAdapter.is_retryable(KeyError("missing")) is False

    def test_is_retryable_romm_server_error(self):
        """RommServerError is retryable."""
        assert RommHttpAdapter.is_retryable(RommServerError("500")) is True

    def test_is_retryable_romm_connection_error(self):
        """RommConnectionError is retryable."""
        assert RommHttpAdapter.is_retryable(RommConnectionError("refused")) is True

    def test_is_retryable_romm_timeout_error(self):
        """RommTimeoutError is retryable."""
        assert RommHttpAdapter.is_retryable(RommTimeoutError("timed out")) is True

    def test_is_not_retryable_romm_auth_error(self):
        """RommAuthError is NOT retryable."""
        assert RommHttpAdapter.is_retryable(RommAuthError("401")) is False

    def test_is_not_retryable_romm_not_found_error(self):
        """RommNotFoundError is NOT retryable."""
        assert RommHttpAdapter.is_retryable(RommNotFoundError("404")) is False

    def test_is_not_retryable_romm_conflict_error(self):
        """RommConflictError is NOT retryable."""
        assert RommHttpAdapter.is_retryable(RommConflictError("409")) is False

    def test_is_not_retryable_romm_ssl_error(self):
        """RommSSLError is NOT retryable."""
        assert RommHttpAdapter.is_retryable(RommSSLError("cert bad")) is False

    def test_is_not_retryable_romm_forbidden_error(self):
        """RommForbiddenError is NOT retryable."""
        assert RommHttpAdapter.is_retryable(RommForbiddenError("403")) is False

    def test_retry_succeeds_on_first_try(self, romm_http):
        """No retries needed when call succeeds."""
        fn = MagicMock(return_value="ok")
        result = romm_http.adapter.with_retry(fn, "arg1", key="val")
        assert result == "ok"
        fn.assert_called_once_with("arg1", key="val")

    def test_retry_succeeds_after_transient_failure(self, romm_http):
        """Retries on transient error, succeeds on second attempt."""
        fn = MagicMock(side_effect=[ConnectionError("refused"), "ok"])
        with patch("time.sleep"):
            result = romm_http.adapter.with_retry(fn, max_attempts=3, base_delay=0)
        assert result == "ok"
        assert fn.call_count == 2

    def test_retry_exhausted_raises(self, romm_http):
        """All attempts fail -> raises last exception."""
        fn = MagicMock(side_effect=ConnectionError("refused"))
        with patch("time.sleep"), pytest.raises(ConnectionError):
            romm_http.adapter.with_retry(fn, max_attempts=3, base_delay=0)
        assert fn.call_count == 3

    def test_retry_no_retry_on_4xx(self, romm_http):
        """4xx errors raise immediately without retry."""
        err = urllib.error.HTTPError("url", 404, "not found", http.client.HTTPMessage(), None)
        fn = MagicMock(side_effect=err)
        with pytest.raises(urllib.error.HTTPError):
            romm_http.adapter.with_retry(fn, max_attempts=3, base_delay=0)
        fn.assert_called_once()

    def test_retry_delays_exponential(self, romm_http):
        """Delays follow base_delay * 3^attempt pattern.

        Each gap is spent in polled slices (so a sibling lane can cut it short),
        so what is pinned is the time actually slept, not the call count.
        """
        fn = MagicMock(side_effect=[ConnectionError("1"), ConnectionError("2"), "ok"])
        with patch("time.sleep") as mock_sleep:
            romm_http.adapter.with_retry(fn, max_attempts=3, base_delay=1)
        assert sum(call.args[0] for call in mock_sleep.call_args_list) == pytest.approx(4.0)  # 1 * 3^0 + 1 * 3^1

    def test_retry_no_retry_on_romm_auth_error(self, romm_http):
        """RommAuthError raises immediately without retry."""
        fn = MagicMock(side_effect=RommAuthError("401"))
        with pytest.raises(RommAuthError):
            romm_http.adapter.with_retry(fn, max_attempts=3, base_delay=0)
        fn.assert_called_once()

    def test_retry_retries_romm_server_error(self, romm_http):
        """RommServerError is retried."""
        fn = MagicMock(side_effect=[RommServerError("500"), "ok"])
        with patch("time.sleep"):
            result = romm_http.adapter.with_retry(fn, max_attempts=3, base_delay=0)
        assert result == "ok"
        assert fn.call_count == 2

    def test_retry_retries_romm_connection_error(self, romm_http):
        """RommConnectionError is retried."""
        fn = MagicMock(side_effect=[RommConnectionError("refused"), "ok"])
        with patch("time.sleep"):
            result = romm_http.adapter.with_retry(fn, max_attempts=3, base_delay=0)
        assert result == "ok"
        assert fn.call_count == 2


# ── Tests for uncovered HTTP adapter methods ──────────


class TestTranslateHttpStatus:
    """Tests for _translate_http_status() — covers lines 122-134."""

    def _make_client(self):
        import logging

        return RommHttpAdapter(
            {"romm_url": "http://test", "romm_user": "u", "romm_pass": "p"},
            logging.getLogger("test"),
            _USER_AGENT,
            log_debug=lambda _msg: None,
        )

    def test_400_bad_request(self):
        client = self._make_client()
        err = client._translate_http_status(400, "Bad request", "/api/test", "GET")
        assert isinstance(err, RommApiError)
        assert "Bad request" in str(err)

    def test_401_auth_error(self):
        client = self._make_client()
        err = client._translate_http_status(401, "Unauthorized", "/api/test", "GET")
        assert isinstance(err, RommAuthError)

    def test_403_forbidden(self):
        client = self._make_client()
        err = client._translate_http_status(403, "Forbidden", "/api/test", "GET")
        assert isinstance(err, RommForbiddenError)

    def test_404_not_found(self):
        client = self._make_client()
        err = client._translate_http_status(404, "Not Found", "/api/test", "GET")
        assert isinstance(err, RommNotFoundError)

    def test_409_conflict(self):
        client = self._make_client()
        err = client._translate_http_status(409, "Conflict", "/api/test", "POST")
        assert isinstance(err, RommConflictError)

    def test_429_rate_limited(self):
        client = self._make_client()
        err = client._translate_http_status(429, "Too Many", "/api/test", "GET")
        assert isinstance(err, RommServerError)
        assert "Rate limited" in str(err)

    def test_500_server_error(self):
        client = self._make_client()
        err = client._translate_http_status(500, "Internal Server Error", "/api/test", "GET")
        assert isinstance(err, RommServerError)

    def test_502_server_error(self):
        client = self._make_client()
        err = client._translate_http_status(502, "Bad Gateway", "/api/test", "GET")
        assert isinstance(err, RommServerError)

    def test_unknown_4xx(self):
        client = self._make_client()
        err = client._translate_http_status(418, "I'm a teapot", "/api/test", "GET")
        assert isinstance(err, RommApiError)
        assert not isinstance(err, RommServerError)
        assert err.status_code == 418


class TestTranslateUnwrapped:
    """Tests for _translate_unwrapped() — covers lines 137-145."""

    def test_ssl_error(self):
        err = RommHttpAdapter._translate_unwrapped(ssl.SSLError("cert error"), "/api", "GET")
        assert isinstance(err, RommSSLError)

    def test_socket_timeout(self):
        err = RommHttpAdapter._translate_unwrapped(TimeoutError("timed out"), "/api", "GET")
        assert isinstance(err, RommTimeoutError)

    def test_timeout_error(self):
        err = RommHttpAdapter._translate_unwrapped(TimeoutError("timed out"), "/api", "GET")
        assert isinstance(err, RommTimeoutError)

    def test_connection_error(self):
        err = RommHttpAdapter._translate_unwrapped(ConnectionError("refused"), "/api", "GET")
        assert isinstance(err, RommConnectionError)

    def test_os_error(self):
        err = RommHttpAdapter._translate_unwrapped(OSError("disk full"), "/api", "GET")
        assert isinstance(err, RommConnectionError)

    def test_unexpected_error(self):
        err = RommHttpAdapter._translate_unwrapped(ValueError("weird"), "/api", "GET")
        assert isinstance(err, RommApiError)
        assert "Unexpected" in str(err)


class TestStreamToFile:
    """Tests for _stream_to_file() — covers lines 214-229."""

    def test_writes_data_to_file(self, tmp_path):
        from io import BytesIO

        data = b"hello world" * 100
        resp = MagicMock()
        resp.headers = {"Content-Length": str(len(data))}
        stream = BytesIO(data)
        resp.read = stream.read

        dest = tmp_path / "output.bin"
        total, downloaded = RommHttpAdapter._stream_to_file(resp, dest)
        assert total == len(data)
        assert downloaded == len(data)
        assert dest.read_bytes() == data

    def test_no_content_length(self, tmp_path):
        from io import BytesIO

        data = b"some data"
        resp = MagicMock()
        resp.headers = {}
        stream = BytesIO(data)
        resp.read = stream.read

        dest = tmp_path / "output.bin"
        total, downloaded = RommHttpAdapter._stream_to_file(resp, dest)
        assert total == 0
        assert downloaded == len(data)

    def test_progress_callback(self, tmp_path):
        from io import BytesIO

        data = b"x" * 16384  # 2 blocks
        resp = MagicMock()
        resp.headers = {"Content-Length": str(len(data))}
        stream = BytesIO(data)
        resp.read = stream.read

        progress_calls = []
        dest = tmp_path / "output.bin"
        RommHttpAdapter._stream_to_file(resp, dest, progress_callback=lambda d, t: progress_calls.append((d, t)))
        assert len(progress_calls) >= 1
        assert progress_calls[-1][0] == len(data)


class TestValidateDownload:
    """Tests for _validate_download() — covers lines 232-237."""

    def test_valid_download(self):
        RommHttpAdapter._validate_download(1000, 1000)  # should not raise

    def test_incomplete_download(self):
        with pytest.raises(IOError, match="incomplete"):
            RommHttpAdapter._validate_download(1000, 500)

    def test_zero_bytes_no_content_length(self):
        with pytest.raises(IOError, match="0 bytes"):
            RommHttpAdapter._validate_download(0, 0)

    def test_no_content_length_but_data_received(self):
        RommHttpAdapter._validate_download(0, 500)  # should not raise


class TestDownloadTimeout:
    """Tests for progressive read timeout in download() and _stream_to_file()."""

    def _make_adapter(self):
        import logging

        settings = {"romm_url": "http://romm.local", "romm_user": "user", "romm_pass": "pass"}
        return RommHttpAdapter(settings, logging.getLogger("test"), _USER_AGENT, log_debug=lambda _msg: None)

    # ------------------------------------------------------------------
    # _stream_to_file direct tests
    # ------------------------------------------------------------------

    def test_stream_to_file_socket_timeout_mid_transfer_raises_timeout_error(self, tmp_path):
        """socket.timeout during resp.read() raises RommTimeoutError with 'stalled' in message."""
        resp = MagicMock()
        resp.headers = {"Content-Length": "65536"}
        # First read returns data, second raises socket.timeout
        resp.read.side_effect = [b"x" * 256, TimeoutError("timed out")]

        dest = tmp_path / "rom.zip"
        with pytest.raises(RommTimeoutError, match="stalled"):
            RommHttpAdapter._stream_to_file(resp, dest)

    def test_stream_to_file_timeout_error_mid_transfer_raises_timeout_error(self, tmp_path):
        """TimeoutError during resp.read() is also caught and re-raised as RommTimeoutError."""
        resp = MagicMock()
        resp.headers = {"Content-Length": "65536"}
        resp.read.side_effect = [b"y" * 512, TimeoutError("read timed out")]

        dest = tmp_path / "rom.zip"
        with pytest.raises(RommTimeoutError, match="stalled"):
            RommHttpAdapter._stream_to_file(resp, dest)

    def test_stream_to_file_uses_larger_block_size(self, tmp_path):
        """resp.read is called with block_size=65536 (the class default)."""
        from io import BytesIO

        data = b"a" * 65536
        resp = MagicMock()
        resp.headers = {"Content-Length": str(len(data))}
        # Use a real BytesIO so read() terminates naturally, but spy via side_effect wrapper
        stream = BytesIO(data)
        calls = []

        def read_spy(n):
            calls.append(n)
            return stream.read(n)

        resp.read = read_spy

        dest = tmp_path / "output.bin"
        RommHttpAdapter._stream_to_file(resp, dest, block_size=65536)
        # Every call to read should have used block_size=65536
        assert all(n == 65536 for n in calls)

    def test_stream_to_file_custom_block_size(self, tmp_path):
        """block_size parameter is forwarded to resp.read correctly."""
        from io import BytesIO

        data = b"b" * 1024
        resp = MagicMock()
        resp.headers = {"Content-Length": str(len(data))}
        stream = BytesIO(data)
        calls = []

        def read_spy(n):
            calls.append(n)
            return stream.read(n)

        resp.read = read_spy

        dest = tmp_path / "output.bin"
        RommHttpAdapter._stream_to_file(resp, dest, block_size=512)
        assert all(n == 512 for n in calls)

    # ------------------------------------------------------------------
    # download() integration tests
    # ------------------------------------------------------------------

    def test_download_stall_raises_timeout_error(self, tmp_path):
        """Mock urlopen returns a response whose read() stalls — RommTimeoutError raised."""
        adapter = self._make_adapter()
        dest = str(tmp_path / "rom.zip")

        mock_resp = MagicMock()
        mock_resp.headers = {"Content-Length": "131072"}
        call_count = 0

        def _read(n):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return b"x" * 65536
            raise TimeoutError("no data")

        mock_resp.read = _read
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with (
            patch("urllib.request.urlopen", return_value=mock_resp),
            patch("time.sleep"),
            pytest.raises(RommTimeoutError, match="stalled") as exc_info,
        ):
            adapter.download("/roms/big.zip", dest)
        assert exc_info.value.url is not None
        assert "romm.local" in exc_info.value.url

    def test_large_download_succeeds_with_slow_chunks(self, tmp_path):
        """download() completes successfully when chunks arrive steadily."""
        from io import BytesIO

        adapter = self._make_adapter()
        dest = str(tmp_path / "rom.zip")
        data = b"chunk" * 13107  # ~64KB

        mock_resp = MagicMock()
        mock_resp.headers = {"Content-Length": str(len(data))}
        stream = BytesIO(data)
        mock_resp.read = stream.read
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=mock_resp):
            adapter.download("/roms/game.zip", dest)

        with open(dest, "rb") as f:
            assert f.read() == data

    def test_download_sends_user_agent(self, tmp_path):
        """download() requests carry the injected ``User-Agent`` (#249)."""
        from io import BytesIO

        adapter = self._make_adapter()
        dest = str(tmp_path / "rom.zip")
        data = b"hello"

        mock_resp = MagicMock()
        mock_resp.headers = {"Content-Length": str(len(data))}
        stream = BytesIO(data)
        mock_resp.read = stream.read
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
            adapter.download("/roms/game.zip", dest)

        req = mock_open.call_args[0][0]
        assert req.get_header("User-agent") == _USER_AGENT

    def test_url_for_is_the_url_a_download_requests(self, tmp_path):
        from io import BytesIO

        adapter = RommHttpAdapter(
            {"romm_url": "http://romm.local/romm/"}, logging.getLogger("test"), _USER_AGENT, log_debug=lambda _m: None
        )
        mock_resp = MagicMock()
        mock_resp.headers = {"Content-Length": "1"}
        mock_resp.read = BytesIO(b"x").read
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
            adapter.download("/api/roms/1/content/Game?file_ids=2", str(tmp_path / "out"))

        assert adapter.url_for("/api/roms/1/content/Game?file_ids=2") == mock_open.call_args[0][0].full_url
        assert adapter.url_for("/x") == "http://romm.local/romm/x"

    def test_download_omits_authorization_when_no_token(self, tmp_path):
        """A token-less download omits the Authorization header (no empty Bearer)."""
        from io import BytesIO

        adapter = self._make_adapter()
        adapter._settings.pop("romm_api_token", None)
        dest = str(tmp_path / "rom.zip")
        data = b"hello"

        mock_resp = MagicMock()
        mock_resp.headers = {"Content-Length": str(len(data))}
        stream = BytesIO(data)
        mock_resp.read = stream.read
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
            adapter.download("/roms/game.zip", dest)

        req = mock_open.call_args[0][0]
        assert req.get_header("Authorization") is None
        assert req.get_header("User-agent") == _USER_AGENT

    def test_connection_timeout_still_works(self, tmp_path):
        """socket.timeout raised by urlopen (connection phase) -> RommTimeoutError."""
        adapter = self._make_adapter()
        dest = str(tmp_path / "rom.zip")

        with (
            patch("urllib.request.urlopen", side_effect=TimeoutError("connection timed out")),
            patch("time.sleep"),
            pytest.raises(RommTimeoutError),
        ):
            adapter.download("/roms/game.zip", dest)

    def test_connection_timeout_via_urlerror(self, tmp_path):
        """URLError-wrapped socket.timeout (real urllib path) -> RommTimeoutError."""
        adapter = self._make_adapter()
        dest = str(tmp_path / "rom.zip")
        with (
            patch("urllib.request.urlopen", side_effect=urllib.error.URLError(TimeoutError("connection timed out"))),
            patch("time.sleep"),
            pytest.raises(RommTimeoutError),
        ):
            adapter.download("/roms/game.zip", dest)

    def test_download_sets_read_timeout_on_socket(self, tmp_path):
        """After urlopen succeeds, settimeout(_READ_TIMEOUT) is called on the raw socket."""
        from io import BytesIO

        adapter = self._make_adapter()
        dest = str(tmp_path / "rom.zip")
        data = b"hello"

        mock_sock = MagicMock()
        mock_raw = MagicMock()
        mock_raw._sock = mock_sock
        mock_fp = MagicMock()
        mock_fp.raw = mock_raw

        mock_resp = MagicMock()
        mock_resp.fp = mock_fp
        mock_resp.headers = {"Content-Length": str(len(data))}
        stream = BytesIO(data)
        mock_resp.read = stream.read
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=mock_resp):
            adapter.download("/roms/game.zip", dest)

        mock_sock.settimeout.assert_called_once_with(RommHttpAdapter._READ_TIMEOUT)

    def test_download_no_socket_attribute_does_not_crash(self, tmp_path):
        """When fp/raw/_sock chain is absent, download proceeds without crashing."""
        from io import BytesIO

        adapter = self._make_adapter()
        dest = str(tmp_path / "rom.zip")
        data = b"hello"

        mock_resp = MagicMock()
        mock_resp.fp = None  # breaks the getattr chain: getattr(None, 'raw', None) -> None
        mock_resp.headers = {"Content-Length": str(len(data))}
        stream = BytesIO(data)
        mock_resp.read = stream.read
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with patch("urllib.request.urlopen", return_value=mock_resp):
            adapter.download("/roms/game.zip", dest)  # should not raise

        with open(dest, "rb") as f:
            assert f.read() == data


def _make_resp(status, headers, body):
    """Build a context-manager urlopen-style response mock.

    ``status`` drives the resume branch; ``headers`` is a plain dict (so
    ``.get`` works for Content-Range / Accept-Ranges / cf-ray); ``body`` is the
    bytes the stream yields.
    """
    from io import BytesIO

    resp = MagicMock()
    resp.status = status
    resp.headers = headers
    resp.fp = None  # short-circuit the raw-socket settimeout chain
    stream = BytesIO(body)
    resp.read = stream.read
    resp.__enter__ = MagicMock(return_value=resp)
    resp.__exit__ = MagicMock(return_value=False)
    return resp


def _resume_adapter():
    import logging

    settings = {"romm_url": "http://romm.local", "romm_user": "u", "romm_pass": "p"}
    return RommHttpAdapter(settings, logging.getLogger("test"), _USER_AGENT, log_debug=lambda _msg: None)


class TestIsCloudflare:
    """``_is_cloudflare`` — Cloudflare edge detection from response headers."""

    def test_cf_ray_present_is_cloudflare(self):
        assert RommHttpAdapter._is_cloudflare({"cf-ray": "abc123-FRA"}) is True

    def test_server_cloudflare_is_cloudflare(self):
        assert RommHttpAdapter._is_cloudflare({"server": "cloudflare"}) is True

    def test_server_cloudflare_mixed_case(self):
        assert RommHttpAdapter._is_cloudflare({"server": "Cloudflare"}) is True

    def test_no_cloudflare_markers(self):
        assert RommHttpAdapter._is_cloudflare({"server": "nginx"}) is False

    def test_empty_headers(self):
        assert RommHttpAdapter._is_cloudflare({}) is False


class TestRangeSupported:
    """``_range_supported`` — resumability verdict from status + headers."""

    def test_206_proves_range_even_without_accept_ranges(self):
        # RomM's single-file 206 may omit Accept-Ranges; the 206 itself proves it.
        assert RommHttpAdapter._range_supported(206, {}) is True

    def test_200_with_accept_ranges_bytes(self):
        assert RommHttpAdapter._range_supported(200, {"Accept-Ranges": "bytes"}) is True

    def test_200_mod_zip_no_accept_ranges(self):
        # Multi-file ROM mod_zip: 200, no Accept-Ranges → not resumable.
        assert RommHttpAdapter._range_supported(200, {}) is False

    def test_206_through_cloudflare_is_not_resumable(self):
        # The edge strips Range, so even a 206 can't be trusted for resume.
        assert RommHttpAdapter._range_supported(206, {"cf-ray": "x"}) is False

    def test_200_accept_ranges_through_cloudflare_is_not_resumable(self):
        assert RommHttpAdapter._range_supported(200, {"Accept-Ranges": "bytes", "server": "cloudflare"}) is False


class TestParseContentRange:
    """``_parse_content_range`` — extract (start, total) from Content-Range."""

    def test_parses_well_formed_range(self):
        assert RommHttpAdapter._parse_content_range("bytes 100-199/500") == (100, 500)

    def test_none_for_missing_header(self):
        assert RommHttpAdapter._parse_content_range(None) is None

    def test_none_for_unknown_total(self):
        assert RommHttpAdapter._parse_content_range("bytes 100-199/*") is None

    def test_none_for_wrong_unit(self):
        assert RommHttpAdapter._parse_content_range("items 0-9/100") is None

    def test_none_for_malformed(self):
        assert RommHttpAdapter._parse_content_range("garbage") is None


class TestDownloadResume:
    """``download(resume=True)`` — 206 appends, 200 truncates + restarts."""

    def test_206_appends_onto_existing_tmp(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "rom.tmp")
        with open(dest, "wb") as f:
            f.write(b"AAAA")  # 4 bytes already on disk

        # 206: remaining 6 bytes, Content-Range start matches the 4 on disk.
        resp = _make_resp(
            206,
            {"Content-Length": "6", "Content-Range": "bytes 4-9/10"},
            b"BBBBBB",
        )

        with patch("urllib.request.urlopen", return_value=resp):
            adapter.download("/api/roms/1/content/rom", dest, resume=True)

        with open(dest, "rb") as f:
            assert f.read() == b"AAAABBBBBB"  # appended, full 10 bytes

    def test_200_fallback_truncates_and_restarts(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "rom.tmp")
        with open(dest, "wb") as f:
            f.write(b"STALE")  # stale partial that must be discarded

        # Server ignored Range (Cloudflare/compression): plain 200, full body.
        resp = _make_resp(200, {"Content-Length": "5"}, b"FRESH")

        with patch("urllib.request.urlopen", return_value=resp):
            adapter.download("/api/roms/1/content/rom", dest, resume=True)

        with open(dest, "rb") as f:
            assert f.read() == b"FRESH"  # truncated + rewritten, no STALE prefix

    def test_206_start_mismatch_restarts_from_zero(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "rom.tmp")
        with open(dest, "wb") as f:
            f.write(b"AAAA")  # 4 bytes locally

        # 206 whose start (2) does NOT match the 4 local bytes → treat as restart.
        resp = _make_resp(
            206,
            {"Content-Length": "8", "Content-Range": "bytes 2-9/8"},
            b"WHOLEDAT",
        )

        with patch("urllib.request.urlopen", return_value=resp):
            adapter.download("/api/roms/1/content/rom", dest, resume=True)

        with open(dest, "rb") as f:
            assert f.read() == b"WHOLEDAT"  # truncated, not appended

    def test_206_mismatch_validates_against_full_total(self):
        """L2 fail-safe: a 206 whose start we did NOT ask for restarts (wb, 0) but
        keeps the FULL Content-Range total, not the partial-remainder
        Content-Length — so a non-compliant server's short body fails the
        completeness check instead of silently passing as a truncated file."""
        adapter = _resume_adapter()
        # start=2 (≠ the 4 local bytes), full total=10, but only 6 remainder bytes.
        resp = _make_resp(206, {"Content-Length": "6", "Content-Range": "bytes 2-9/10"}, b"PARTAL")
        mode, seed, total = adapter._resume_branch(resp, 206, existing_size=4)
        assert (mode, seed) == ("wb", 0)
        assert total == 10  # full file size, NOT the 6-byte remainder

    def test_on_meta_fires_once_with_range_supported(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "rom.tmp")

        resp = _make_resp(206, {"Content-Length": "5", "Content-Range": "bytes 0-4/5"}, b"hello")
        meta_calls: list[bool] = []

        with patch("urllib.request.urlopen", return_value=resp):
            adapter.download("/api/roms/1/content/rom", dest, on_meta=meta_calls.append)

        assert meta_calls == [True]  # 206 → range_supported True, exactly once

    def test_on_meta_false_for_mod_zip_200(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "rom.tmp")

        resp = _make_resp(200, {"Content-Length": "5"}, b"hello")
        meta_calls: list[bool] = []

        with patch("urllib.request.urlopen", return_value=resp):
            adapter.download("/api/roms/1/content/rom", dest, on_meta=meta_calls.append)

        assert meta_calls == [False]  # 200, no Accept-Ranges → not resumable

    def test_resume_sends_range_header_when_tmp_exists(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "rom.tmp")
        with open(dest, "wb") as f:
            f.write(b"AAAA")

        resp = _make_resp(206, {"Content-Length": "6", "Content-Range": "bytes 4-9/10"}, b"BBBBBB")

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            adapter.download("/api/roms/1/content/rom", dest, resume=True)

        req = mock_open.call_args[0][0]
        assert req.get_header("Range") == "bytes=4-"

    def test_no_range_header_without_resume(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "rom.tmp")
        with open(dest, "wb") as f:
            f.write(b"AAAA")  # exists, but resume not requested

        resp = _make_resp(200, {"Content-Length": "5"}, b"FRESH")

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            adapter.download("/api/roms/1/content/rom", dest, resume=False)

        req = mock_open.call_args[0][0]
        assert req.get_header("Range") is None


class TestDownloadExternal:
    """``download_external`` — the bearer-free fetch for the url_cover fallback (#1450)."""

    def _adapter_with_token(self):
        import logging

        settings = {
            "romm_url": "http://romm.local",
            "romm_api_token": "rmm_secret",
            "romm_api_token_origin": "http://romm.local",
        }
        return RommHttpAdapter(settings, logging.getLogger("test"), _USER_AGENT, log_debug=lambda _msg: None)

    def test_omits_authorization_even_with_stored_token(self, tmp_path):
        """The host-bound RomM bearer must NEVER reach the external url_cover host."""
        adapter = self._adapter_with_token()
        dest = str(tmp_path / "cover.png")
        data = b"cdn art"
        resp = _make_resp(200, {"Content-Length": str(len(data))}, data)

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            adapter.download_external("https://cdn.example.com/x.png", dest)

        req = mock_open.call_args[0][0]
        assert req.get_header("Authorization") is None
        assert req.get_header("User-agent") == _USER_AGENT
        with open(dest, "rb") as f:
            assert f.read() == data

    def test_a_cdn_5xx_with_a_json_detail_is_never_romm_reporting_an_error(self, tmp_path):
        """The cover CDN is not RomM, whatever its error body says."""
        adapter = self._adapter_with_token()

        def the_cdn_fails(*_args, **_kwargs):
            raise _http_error(
                500,
                "Internal Server Error",
                content_type="application/json",
                body=json.dumps({"detail": "cache backend down"}).encode(),
                url="https://cdn.example.com/x.png",
            )

        with (
            patch("urllib.request.urlopen", side_effect=the_cdn_fails),
            patch("time.sleep"),
            pytest.raises(RommServerError) as raised,
        ):
            adapter.download_external("https://cdn.example.com/x.png", str(tmp_path / "cover.png"))

        assert type(raised.value) is RommServerError

    def test_uses_absolute_url_verbatim_not_romm_prefixed(self, tmp_path):
        """The url is absolute — it must NOT be prefixed with romm_url."""
        adapter = self._adapter_with_token()
        dest = str(tmp_path / "cover.png")
        resp = _make_resp(200, {"Content-Length": "1"}, b"x")

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            adapter.download_external("https://cdn.example.com/x.png", dest)

        req = mock_open.call_args[0][0]
        assert req.full_url == "https://cdn.example.com/x.png"

    def test_encodes_spaces_in_url(self, tmp_path):
        """RomM cover URLs carry raw spaces — encoded before the request."""
        adapter = self._adapter_with_token()
        dest = str(tmp_path / "cover.png")
        resp = _make_resp(200, {"Content-Length": "1"}, b"x")

        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            adapter.download_external("https://cdn.example.com/a b.png", dest)

        req = mock_open.call_args[0][0]
        assert req.full_url == "https://cdn.example.com/a%20b.png"

    def test_404_raises_not_found_without_retry(self, tmp_path):
        adapter = self._adapter_with_token()
        dest = str(tmp_path / "cover.png")
        exc = urllib.error.HTTPError("https://cdn.example.com/x.png", 404, "Not Found", http.client.HTTPMessage(), None)

        with (
            patch("urllib.request.urlopen", side_effect=exc) as mock_open,
            pytest.raises(RommNotFoundError),
        ):
            adapter.download_external("https://cdn.example.com/x.png", dest)

        # A definitive 404 is not retryable — a single attempt.
        assert mock_open.call_count == 1

    def test_generic_route_404_still_raises_not_found(self, tmp_path):
        # The CDN has no entity layer at all, so this byte fetch's 404 keeps the
        # plain mapping instead of proving an entity answer it could never give.
        adapter = self._adapter_with_token()
        dest = str(tmp_path / "cover.png")
        exc = _http_error(
            404,
            "Not Found",
            content_type="application/json",
            body=b'{"detail":"Not Found"}',
            url="https://cdn.example.com/x.png",
        )
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommNotFoundError):
            adapter.download_external("https://cdn.example.com/x.png", dest)

    @pytest.mark.parametrize(
        "url",
        [
            "file:///etc/passwd",
            "FILE:///etc/passwd",
            "ftp://internal.host/secret",
            "data:text/html,<script>x</script>",
            "gopher://127.0.0.1:70/",
            "//cdn.example.com/x.png",  # scheme-relative — no scheme
            "/relative/path.png",  # not absolute
        ],
    )
    def test_rejects_non_http_scheme_without_requesting(self, tmp_path, url):
        """A server-supplied non-http(s) url_cover must never reach urlopen (#1450).

        The RomM ``url_cover`` is untrusted input; a ``file:///etc/passwd`` (or
        any other scheme) is refused with the adapter's normal error type before
        any request, and nothing is written to disk.
        """
        adapter = self._adapter_with_token()
        dest = tmp_path / "cover.png"

        with (
            patch("urllib.request.urlopen") as mock_open,
            pytest.raises(RommApiError),
        ):
            adapter.download_external(url, str(dest))

        mock_open.assert_not_called()
        assert not dest.exists()


class TestDownloadConditional:
    """download_conditional — the #1454 revalidation GET (304 vs 200 + validators)."""

    @pytest.mark.parametrize("address", ["https://romm.example", "http://10.0.0.5:8080/", "https://romm.example/romm"])
    def test_the_path_romm_states_goes_to_the_configured_server(self, romm_http, tmp_path, address):
        romm_http.settings["romm_url"] = address
        stated = "/assets/romm/resources/roms/1/2/cover/big.png?ts=2026-01-01 10:00:00+00:00"
        with patch("urllib.request.urlopen", return_value=_make_resp(200, {"Content-Length": "1"}, b"x")) as mock_open:
            romm_http.adapter.download_conditional(stated, str(tmp_path / "c.png"))
        encoded = "/assets/romm/resources/roms/1/2/cover/big.png?ts=2026-01-01%2010:00:00%2B00:00"
        assert mock_open.call_args[0][0].full_url == address.rstrip("/") + encoded

    @pytest.mark.parametrize("stated", ["assets/cover.png", "//assets/cover.png", "https://cdn.example.com/cover.png"])
    def test_a_path_that_does_not_begin_with_one_slash_is_refused(self, romm_http, tmp_path, stated):
        romm_http.settings["romm_url"] = "https://romm.example/romm"
        dest = tmp_path / "c.png"
        response = _make_resp(200, {"Content-Length": "1"}, b"x")
        with (
            patch("urllib.request.urlopen", return_value=response) as mock_open,
            pytest.raises(RommApiError, match="Refusing a cover path"),
        ):
            romm_http.adapter.download_conditional(stated, str(dest))
        mock_open.assert_not_called()
        assert not dest.exists()

    def test_an_address_that_is_no_server_is_asked_nothing(self, romm_http, tmp_path):
        romm_http.settings["romm_url"] = "https:"
        response = _make_resp(200, {"Content-Length": "1"}, b"x")
        with (
            patch("urllib.request.urlopen", return_value=response) as mock_open,
            pytest.raises(RommApiError, match="Refusing a cover path"),
        ):
            romm_http.adapter.download_conditional("/assets/cover.png", str(tmp_path / "c.png"))
        mock_open.assert_not_called()

    def test_plain_get_returns_validators_and_streams(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "c.png")
        resp = _make_resp(
            200,
            {"Content-Length": "5", "ETag": '"v1"', "Last-Modified": "Wed, 01 Jan 2025 00:00:00 GMT"},
            b"BYTES",
        )
        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            result = adapter.download_conditional("/cover/big.png?ts=1", dest)
        # No validator supplied → no conditional header sent.
        req = mock_open.call_args[0][0]
        assert req.get_header("If-none-match") is None
        assert req.get_header("If-modified-since") is None
        assert result.not_modified is False
        assert result.etag == '"v1"'
        assert result.last_modified == "Wed, 01 Jan 2025 00:00:00 GMT"
        with open(dest, "rb") as f:
            assert f.read() == b"BYTES"

    def test_if_none_match_304_keeps_dest(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "c.png")
        with open(dest, "wb") as f:
            f.write(b"CACHED")
        hdrs = http.client.HTTPMessage()
        hdrs["ETag"] = '"v1"'
        exc = urllib.error.HTTPError("http://romm.local/cover/big.png?ts=2", 304, "Not Modified", hdrs, None)
        with patch("urllib.request.urlopen", side_effect=exc) as mock_open:
            result = adapter.download_conditional("/cover/big.png?ts=2", dest, etag='"v1"')
        req = mock_open.call_args[0][0]
        assert req.get_header("If-none-match") == '"v1"'
        assert result.not_modified is True
        assert result.etag == '"v1"'
        # The cached bytes survive — the 304 never touched dest.
        with open(dest, "rb") as f:
            assert f.read() == b"CACHED"

    def test_if_none_match_200_replaces_dest(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "c.png")
        with open(dest, "wb") as f:
            f.write(b"OLD")
        resp = _make_resp(200, {"Content-Length": "3", "ETag": '"v2"'}, b"NEW")
        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            result = adapter.download_conditional("/cover/big.png?ts=2", dest, etag='"v1"')
        req = mock_open.call_args[0][0]
        assert req.get_header("If-none-match") == '"v1"'
        assert result.not_modified is False
        assert result.etag == '"v2"'
        with open(dest, "rb") as f:
            assert f.read() == b"NEW"

    def test_if_modified_since_fallback_when_only_last_modified(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "c.png")
        resp = _make_resp(200, {"Content-Length": "1"}, b"x")
        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            adapter.download_conditional("/c.png?ts=2", dest, last_modified="Wed, 01 Jan 2025 00:00:00 GMT")
        req = mock_open.call_args[0][0]
        assert req.get_header("If-modified-since") == "Wed, 01 Jan 2025 00:00:00 GMT"
        assert req.get_header("If-none-match") is None

    def test_etag_preferred_over_last_modified(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "c.png")
        resp = _make_resp(200, {"Content-Length": "1"}, b"x")
        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            adapter.download_conditional(
                "/c.png?ts=2", dest, etag='"v1"', last_modified="Wed, 01 Jan 2025 00:00:00 GMT"
            )
        req = mock_open.call_args[0][0]
        assert req.get_header("If-none-match") == '"v1"'
        assert req.get_header("If-modified-since") is None

    def test_authenticated_get_carries_bearer(self, tmp_path):
        """A RomM-origin cover GET keeps the bearer (unlike the external url_cover fetch)."""
        import logging

        settings = {
            "romm_url": "http://romm.local",
            "romm_api_token": "rmm_secret",
            "romm_api_token_origin": "http://romm.local",
        }
        adapter = RommHttpAdapter(settings, logging.getLogger("test"), _USER_AGENT, log_debug=lambda _msg: None)
        dest = str(tmp_path / "c.png")
        resp = _make_resp(200, {"Content-Length": "1"}, b"x")
        with patch("urllib.request.urlopen", return_value=resp) as mock_open:
            adapter.download_conditional("/c.png?ts=1", dest, etag='"v1"')
        req = mock_open.call_args[0][0]
        assert req.get_header("Authorization") == "Bearer rmm_secret"
        assert req.get_header("User-agent") == _USER_AGENT

    def test_404_raises_not_found(self, tmp_path):
        adapter = _resume_adapter()
        dest = str(tmp_path / "c.png")
        exc = urllib.error.HTTPError("http://romm.local/c.png", 404, "Not Found", http.client.HTTPMessage(), None)
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommNotFoundError):
            adapter.download_conditional("/c.png?ts=1", dest, etag='"v1"')

    def test_generic_route_404_still_raises_not_found(self, tmp_path):
        # RomM's cover resources come off a static mount, so a missing cover
        # answers with FastAPI's generic route-404 body. The asset routes keep
        # the plain mapping precisely so the #1450 url_cover fallback still fires
        # on it — the entity-answer proof applies to the API routes only.
        adapter = _resume_adapter()
        dest = str(tmp_path / "c.png")
        exc = _http_error(
            404,
            "Not Found",
            content_type="application/json",
            body=b'{"detail":"Not Found"}',
            url="http://romm.local/c.png",
        )
        with patch("urllib.request.urlopen", side_effect=exc), pytest.raises(RommNotFoundError):
            adapter.download_conditional("/c.png?ts=1", dest, etag='"v1"')


_ADDRESS_PASSWORD = "fake-address-pw-7d1"
_TOKEN = "fake-token-3c9"
_HEADER_VALUE = "fake-header-value-5e2"
_SENTINELS = (_ADDRESS_PASSWORD, _TOKEN, _HEADER_VALUE)

_REQUEST_METHODS = (
    "request",
    "request_once",
    "download",
    "download_conditional",
    "download_external",
    "json_request",
    "post_json",
    "put_json",
    "upload_multipart",
    "unauthenticated_post_json",
    "basic_auth_request",
)


def _call_request_method(name: str, adapter: RommHttpAdapter, tmp_path) -> None:
    """Call the public request method *name* of *adapter* once, with files under *tmp_path*."""
    dest = str(tmp_path / "out.bin")
    upload = tmp_path / "save.srm"
    upload.write_bytes(b"SAVE")
    calls = {
        "request": lambda: adapter.request("/api/roms/1"),
        "request_once": lambda: adapter.request_once("/api/heartbeat", timeout=3),
        "download": lambda: adapter.download("/api/roms/1/content/x.zip", dest),
        "download_conditional": lambda: adapter.download_conditional("/assets/cover.png", dest, etag='"e"'),
        "download_external": lambda: adapter.download_external(
            f"https://user:{_ADDRESS_PASSWORD}@cdn.example/c.png", dest
        ),
        "json_request": lambda: adapter.json_request("/api/x", {"a": 1}, method="PATCH"),
        "post_json": lambda: adapter.post_json("/api/x", {"a": 1}),
        "put_json": lambda: adapter.put_json("/api/x", {"a": 1}),
        "upload_multipart": lambda: adapter.upload_multipart("/api/saves", str(upload)),
        "unauthenticated_post_json": lambda: adapter.unauthenticated_post_json("/api/pair", {"code": "X"}),
        "basic_auth_request": lambda: adapter.basic_auth_request("/api/token", "user", "fake-basic-pw"),
    }
    calls[name]()


def _json_http_error(code: int, reason: str, body: object) -> urllib.error.HTTPError:
    return _http_error(code, reason, content_type="application/json", body=json.dumps(body).encode())


_ANSWERED_FAILURES = {
    "http-401": lambda: _http_error(401, "Unauthorized"),
    "http-404-entity": _entity_404,
    "http-404-proxy": lambda: _http_error(404, "Not Found", content_type="text/html", body=b"<h1>404</h1>"),
    "http-422": lambda: _json_http_error(422, "Unprocessable Entity", {"detail": [{"msg": "field required"}]}),
    "http-500": lambda: _json_http_error(500, "Internal Server Error", {"detail": "db down"}),
    "url-error": lambda: urllib.error.URLError(ConnectionRefusedError(111, "Connection refused")),
    "timeout": lambda: TimeoutError("timed out"),
}


# The public methods of ``RommHttpAdapter`` that send no request.
_NOT_REQUEST_METHODS = frozenset(
    {"auth_header", "is_retryable", "on_retry", "ssl_context", "translate_http_error", "url_for", "with_retry"}
)


def test_every_public_request_method_is_in_the_sentinel_list():
    """A new public method of ``RommHttpAdapter`` is a request method the sentinel tests call, or named as none."""
    public = {name for name in vars(RommHttpAdapter) if not name.startswith("_")}

    assert public - _NOT_REQUEST_METHODS == set(_REQUEST_METHODS)


class TestNoCredentialReachesAnErrorOrALog:
    """No token, custom header value or address password in an error, ``classify_error``'s message or a log.

    The error is read as its text, its ``url`` and its whole traceback, the chain
    included. Each request method fails every way: answered by RomM or a proxy,
    unreachable, timed out, and refused by ``urllib`` or ``http.client`` before
    it is sent.
    """

    @pytest.fixture
    def secrets_http(self, caplog):
        caplog.set_level(logging.DEBUG)
        settings: dict[str, Any] = {
            "romm_url": f"https://user:{_ADDRESS_PASSWORD}@romm.local",
            "romm_api_token": _TOKEN,
            "romm_api_token_origin": None,
            "romm_custom_headers": [{"name": "P-Access-Token", "value": _HEADER_VALUE}],
        }
        log_debug = MagicMock()
        adapter = RommHttpAdapter(settings, logging.getLogger("test.secrets"), _USER_AGENT, log_debug=log_debug)
        return adapter, settings, log_debug

    @staticmethod
    def _failure(name: str, adapter: RommHttpAdapter, tmp_path) -> RommApiError:
        with patch("adapters.romm.retry.time.sleep"), pytest.raises(RommApiError) as caught:
            _call_request_method(name, adapter, tmp_path)
        return caught.value

    @staticmethod
    def _assert_no_sentinel(err: Exception, caplog, log_debug) -> None:
        _reason, message = classify_error(err)
        seen = {
            "error text": str(err),
            "error url": str(getattr(err, "url", "")),
            "traceback": "".join(traceback.format_exception(err)),
            "classify_error message": message,
            "log": caplog.text,
            "log_debug": str(log_debug.call_args_list),
        }
        for sentinel in _SENTINELS:
            for where, text in seen.items():
                assert sentinel not in text, f"{sentinel} in the {where}: {text}"

    @pytest.mark.parametrize("failure", list(_ANSWERED_FAILURES))
    @pytest.mark.parametrize("name", _REQUEST_METHODS)
    def test_a_failed_request_carries_none(self, secrets_http, caplog, tmp_path, name, failure):
        adapter, _settings, log_debug = secrets_http

        with patch.object(RommHttpAdapter, "_urlopen", side_effect=_ANSWERED_FAILURES[failure]()):
            err = self._failure(name, adapter, tmp_path)

        self._assert_no_sentinel(err, caplog, log_debug)

    @pytest.mark.parametrize("name", _REQUEST_METHODS)
    def test_a_request_to_an_address_with_a_password_carries_none(self, secrets_http, caplog, tmp_path, name):
        adapter, _settings, log_debug = secrets_http

        with (
            patch("http.client.HTTPConnection.connect", side_effect=OSError("no network in this test")),
            patch("http.client.HTTPSConnection.connect", side_effect=OSError("no network in this test")),
        ):
            err = self._failure(name, adapter, tmp_path)

        self._assert_no_sentinel(err, caplog, log_debug)

    @pytest.mark.parametrize("name", [name for name in _REQUEST_METHODS if name != "download_external"])
    def test_a_scheme_less_address_with_a_password_carries_none(self, secrets_http, caplog, tmp_path, name):
        """``urllib.request.Request`` itself refuses an address without a scheme, naming all of it.

        ``download_external`` is left out: it fetches a URL of its own, never the RomM URL.
        """
        adapter, settings, log_debug = secrets_http
        settings["romm_url"] = f"//user:{_ADDRESS_PASSWORD}@romm.local"

        with patch("urllib.request.urlopen") as urlopen:
            err = self._failure(name, adapter, tmp_path)

        urlopen.assert_not_called()
        self._assert_no_sentinel(err, caplog, log_debug)

    @pytest.mark.parametrize("name", _REQUEST_METHODS)
    def test_a_token_with_a_line_break_carries_none(self, secrets_http, caplog, tmp_path, name):
        adapter, settings, log_debug = secrets_http
        settings["romm_url"] = "https://romm.local"
        settings["romm_api_token"] = f"{_TOKEN}\r\nX-Injected: 1"

        with (
            patch("http.client.HTTPConnection.connect", side_effect=OSError("no network in this test")),
            patch("http.client.HTTPSConnection.connect", side_effect=OSError("no network in this test")),
        ):
            err = self._failure(name, adapter, tmp_path)

        self._assert_no_sentinel(err, caplog, log_debug)

    def test_a_request_that_cannot_be_built_is_answered_with_the_exception_type_and_its_reason(self, secrets_http):
        """A request ``http.client`` refused to build keeps the reason it was answered with; only its text changes."""
        adapter, _settings, _log_debug = secrets_http

        with pytest.raises(RommApiError) as caught:
            adapter.request_once("/api/heartbeat", timeout=3)

        assert str(caught.value) == "Unexpected error: InvalidURL"
        assert classify_error(caught.value) == (ErrorCode.SERVER_UNREACHABLE.value, "Unexpected error: InvalidURL")

    def test_a_request_that_cannot_be_built_is_raised_without_its_cause(self, secrets_http):
        adapter, _settings, _log_debug = secrets_http

        with pytest.raises(RommApiError) as caught:
            adapter.request_once("/api/heartbeat", timeout=3)

        assert caught.value.__cause__ is None
        assert caught.value.__suppress_context__ is True


class TestAnAnswerThatCannotBeReadKeepsItsText:
    """Only a request that could not be built loses its exception text; an answer that could not be read keeps it."""

    @pytest.mark.parametrize(
        ("body", "text"),
        [
            pytest.param(b"<html>not json</html>", "Expecting value: line 1 column 1 (char 0)", id="not-json"),
            pytest.param(b"\xff\xfe", "'utf-8' codec can't decode byte 0xff in position 0", id="not-utf-8"),
        ],
    )
    def test_the_reason_it_could_not_be_read_is_kept(self, romm_http, body, text):
        _configure_server(romm_http.settings)

        with (
            patch("urllib.request.urlopen", return_value=_make_resp(200, {}, body)),
            pytest.raises(RommApiError) as caught,
        ):
            romm_http.adapter.request_once("/api/heartbeat", timeout=3)

        assert str(caught.value).startswith("Unexpected error: ")
        assert text in str(caught.value)
        assert caught.value.__cause__ is not None

    @pytest.mark.parametrize(
        "exc",
        [
            pytest.param(http.client.InvalidURL("nonnumeric port: 'fake-pw@romm.local'"), id="invalid-url"),
            pytest.param(ValueError("Invalid header value b'Bearer fake'"), id="value-error"),
            pytest.param(UnicodeEncodeError("latin-1", "fake\u2019", 4, 5, "ordinal not in range(256)"), id="encode"),
        ],
    )
    def test_a_request_that_cannot_be_built_keeps_only_its_type(self, exc):
        err = RommHttpAdapter._translate_unwrapped(exc, "/api", "GET")

        assert str(err) == f"Unexpected error: {type(exc).__name__}"


class TestAContentLengthThatIsNoLength:
    """An announced length that does not parse, or is not positive, counts as no length, as a missing one does."""

    @pytest.mark.parametrize(
        "fetch",
        [
            pytest.param(lambda adapter, dest: adapter.download("/api/roms/1/content/x.zip", dest), id="download"),
            pytest.param(
                lambda adapter, dest: adapter.download_conditional("/assets/cover.png", dest), id="download_conditional"
            ),
        ],
    )
    @pytest.mark.parametrize("length", ["abc", "-5"])
    def test_the_body_is_still_written(self, romm_http, tmp_path, fetch, length):
        _configure_server(romm_http.settings)
        dest = tmp_path / "out.bin"

        with patch("urllib.request.urlopen", return_value=_make_resp(200, {"Content-Length": length}, b"BYTES")):
            fetch(romm_http.adapter, str(dest))

        assert dest.read_bytes() == b"BYTES"

    def test_a_negative_length_is_never_reported_as_the_size(self, romm_http, tmp_path):
        _configure_server(romm_http.settings)
        progress: list[tuple[int, int]] = []

        with patch("urllib.request.urlopen", return_value=_make_resp(200, {"Content-Length": "-5"}, b"BYTES")):
            romm_http.adapter.download(
                "/api/roms/1/content/x.zip",
                str(tmp_path / "out.bin"),
                lambda done, total: progress.append((done, total)),
            )

        assert progress == []
