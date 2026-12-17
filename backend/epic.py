"""Read-only Epic account access using a configured device-flow client."""
import base64
from configparser import ConfigParser, Error
import os
import stat
import threading
import time
from urllib.parse import urlencode

import requests
from backend import ROOT, epic_changes, epic_hotfix, epic_views
from backend.dashboard import service as dashboard

ACCOUNT = epic_views.ACCOUNT
_AGENT = "FNLeak"
_CONFIG = ROOT / "epic.local.ini"


class SignInError(ValueError):
    pass


def _credentials():
    client, secret = (os.getenv(key, "").strip() for key in ("FNLEAK_EPIC_CLIENT_ID", "FNLEAK_EPIC_CLIENT_SECRET"))
    if client or secret:
        return client, secret
    config = ConfigParser(interpolation=None)
    try:
        with _CONFIG.open(encoding="utf-8") as stream:
            if os.name == "posix" and stat.S_IMODE(os.fstat(stream.fileno()).st_mode) & 0o077:
                return "", ""
            config.read_file(stream)
        return config.get("epic", "client_id", fallback="").strip(), config.get("epic", "client_secret", fallback="").strip()
    except (OSError, ValueError, Error):
        return "", ""


def _basic():
    client, secret = _credentials()
    if not client or not secret:
        raise SignInError("Configure an authorized Epic device-flow client first.")
    return "Basic " + base64.b64encode(f"{client}:{secret}".encode()).decode()


class Session:
    """A device-code sign-in held in memory."""

    def __init__(self):
        self._token = self._refresh = None
        self._expires = 0.0
        self._lock = threading.RLock()
        self.trace = threading.local()
        self.account_id = ""
        self.name = ""
        self.poll_delay = 5

    @property
    def signed_in(self) -> bool:
        return bool(self._token)

    # ── sign in ───────────────────────────────────────────────────────────
    @staticmethod
    def start() -> dict:
        """Ask Epic for a code. Returns user_code, device_code, the activate links,
        and how long it is good for (expires_in) and how often to poll (interval)."""
        client = None
        try:
            client = requests.post(f"{ACCOUNT}/token", timeout=20,
                                   headers={"Authorization": _basic(), "User-Agent": _AGENT},
                                   data={"grant_type": "client_credentials"}, allow_redirects=False)
            client.raise_for_status()
            r = requests.post(f"{ACCOUNT}/deviceAuthorization", timeout=20,
                              headers={"Authorization": "Bearer " + client.json()["access_token"],
                                       "User-Agent": _AGENT},
                              data={"prompt": "login"}, allow_redirects=False)
            r.raise_for_status()
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code in (400, 401, 403):
                if client is None or exc.response is client:
                    raise SignInError("Epic rejected the client credentials. Check the client ID and secret.") from None
                raise SignInError("Epic refused a device code for this client. Check that it is authorized for device sign-in.") from None
            raise SignInError("Epic sign-in is temporarily unavailable.") from None
        except (requests.RequestException, KeyError, ValueError):
            raise SignInError("Couldn't reach Epic. Check your connection and try again.") from None
        try:
            code = r.json()
            if code.get("device_code") and code.get("user_code"):
                return code
        except (ValueError, AttributeError):
            pass
        raise SignInError("Epic returned an incomplete sign-in code.")

    def poll(self, device_code: str) -> bool:
        """True once the code was approved. False while it is still waiting."""
        try:
            r = requests.post(f"{ACCOUNT}/token", timeout=20,
                              headers={"Authorization": _basic(), "User-Agent": _AGENT},
                              data={"grant_type": "device_code", "device_code": device_code,
                                    "token_type": "eg1"}, allow_redirects=False)
        except requests.RequestException:
            self.poll_delay *= 2
            return False
        if r.status_code == 429 or r.status_code >= 500:
            self.poll_delay *= 2
            return False
        try:
            body = r.json() if r.content else {}
        except ValueError:
            raise SignInError("Epic returned an unreadable sign-in response.") from None
        if not isinstance(body, dict):
            raise SignInError("Epic returned an unreadable sign-in response.")
        if r.ok:
            if not body.get("account_id"):
                raise SignInError("Epic did not identify the signed-in account.")
            self._take(body)
            self.account_id = body["account_id"]
            self.name = body.get("displayName", "") or "Signed in"
            return True
        reason = body.get("errorCode") or body.get("error") or ""
        if "slow_down" in reason:
            self.poll_delay += 5
            return False
        if "authorization_pending" in reason:
            return False
        raise SignInError("That code expired or was declined. Start again.")

    def _take(self, body: dict):
        with self._lock:
            if not body.get("access_token"):
                raise SignInError("Epic returned an incomplete session.")
            self._token = body["access_token"]
            self._refresh = body.get("refresh_token") or self._refresh
            self._expires = time.time() + int(body.get("expires_in", 7200)) - 90

    def _renew(self) -> bool:
        if not self._refresh:
            return False
        r = requests.post(f"{ACCOUNT}/token", timeout=20,
                          headers={"Authorization": _basic(), "User-Agent": _AGENT},
                          data={"grant_type": "refresh_token", "refresh_token": self._refresh,
                                "token_type": "eg1"}, allow_redirects=False)
        if r.status_code == 429 or r.status_code >= 500:
            r.raise_for_status()
        if not r.ok:
            return False
        self._take(r.json())
        return True

    def sign_out(self):
        with self._lock:
            token, self._token, self._refresh = self._token, None, None
        self.account_id = self.name = ""
        if token:
            try:
                requests.delete(f"{ACCOUNT}/sessions/kill/{token}", timeout=10,
                                headers={"Authorization": "Bearer " + token,
                                         "User-Agent": _AGENT}, allow_redirects=False)
            except requests.RequestException:
                pass

    # ── requests ──────────────────────────────────────────────────────────
    def account_token(self):
        with self._lock:
            if not self._token:
                raise SignInError("Sign in first.")
            if time.time() >= self._expires and not self._renew():
                raise SignInError("Session expired.")
            return self._token

    def call(self, method: str, url: str, **kw) -> requests.Response:
        extra = kw.pop("headers", {})
        for attempt in range(2):
            token = self.account_token()
            headers = {**extra, "Authorization": "Bearer " + token, "User-Agent": _AGENT}
            r = requests.request(method, url, headers=headers, timeout=25, allow_redirects=False, **kw)
            self.trace.status = r.status_code
            # A service can deny an otherwise valid, freshly renewed session.
            if r.status_code != 401 or attempt:
                return r
            with self._lock:
                if token == self._token and not self._renew():
                    return r

    def get_json(self, url: str, **kw):
        r = self.call("GET", url, **kw)
        r.raise_for_status()
        return r.json()

_session = Session()
_lock = threading.RLock()
_pending = None
_next = 0
_expires = 0
_closing = False


def _end_session(*, closing=False):
    global _session, _pending, _next, _expires, _closing
    with _lock:
        _closing = _closing or closing
        _pending = None
        _next = _expires = 0
        old_session, _session = _session, Session()
    old_session.sign_out()


def shutdown():
    """Clear local sign-in state and request revocation on normal exit."""
    _end_session(closing=True)


def state():
    return {"configured": all(_credentials()), "signedIn": _session.signed_in,
            "name": _session.name, "pending": bool(_pending), "pollAfter": _session.poll_delay}


def changes():
    with _lock:
        session = _session if _session.signed_in else None

    def read(preset):
        if session is None or session is not _session:
            raise SignInError("Sign in to check this source.")
        result = epic_views.read_preset(session, preset)
        if session is not _session:
            raise SignInError("The Epic session changed. Check again.")
        return result

    result = epic_changes.check(read if session else None)
    if session is not None:
        try:
            epic_hotfix.save(session)
        except Exception:
            pass                                       # the hash/length check above still ran
    return result


def hotfix_files():
    return {"files": epic_hotfix.catalog()}


def hotfix_file(name: str, index: int = 0):
    if not isinstance(name, str) or not name:
        raise ValueError("Name a hotfix file.")
    found = epic_hotfix.versions(name)
    index = max(0, min(int(index), max(0, len(found) - 1)))
    return epic_hotfix.detail(name, index)


def public():
    result = {}
    for key, fetch in (("season", dashboard.season), ("status", dashboard.status)):
        try:
            result[key] = fetch()
        except (requests.RequestException, ValueError, KeyError):
            pass
    if not result:
        raise ValueError("Epic public data is unavailable.")
    return result


def command(action, data=None):
    global _session, _pending, _next, _expires
    data = data or {}
    if not isinstance(data, dict):
        raise ValueError("Invalid Epic Data request.")
    if action == "check-changes":
        return changes()
    if action == "hotfix-files":
        return hotfix_files()
    if action == "hotfix-file":
        return hotfix_file(data.get("name"), data.get("index", 0))
    if action == "signout":
        _end_session()
        return state()
    if action == "start":
        with _lock:
            if _closing:
                raise SignInError("FNLeak is closing.")
            if not all(_credentials()):
                raise SignInError("Configure an authorized Epic device-flow client first.")
            if _session.signed_in or _pending:
                raise SignInError("Finish or cancel the existing sign-in first.")
            _pending = None
            code = Session.start()
            _pending = code["device_code"]
            interval = max(5, int(code.get("interval", 5)))
            _session.poll_delay = interval
            _next = time.monotonic() + interval
            _expires = time.monotonic() + int(code.get("expires_in", 300))
        activation = "https://www.epicgames.com/activate?" + urlencode({"userCode": code["user_code"]})
        # The popup's own "Open Activation Page" button opens the browser; starting a
        # sign-in must not open anything on its own.
        return {"code": code["user_code"], "interval": interval, "activation": activation}
    with _lock:
        if action == "poll":
            if not _pending:
                return state()
            now = time.monotonic()
            if now >= _expires:
                _pending = None
                raise SignInError("The code expired. Start again.")
            if now < _next:
                return state()
            try:
                if _session.poll(_pending):
                    _pending = None
                _next = time.monotonic() + _session.poll_delay
            except SignInError:
                _pending = None
                raise
            return state()
        if action == "cancel":
            _pending = None
            return state()
        session = _session
        if not session.signed_in:
            raise SignInError("Sign in first.")
    elapsed = time.monotonic()
    session.trace.status = None
    try:
        if action == "inventory":
            result = epic_views.locker(session)
        elif action == "explore":
            result = epic_views.read_preset(session, data.get("preset"), data.get("region", "NAC"), data.get("query", ""))
        else:
            result = epic_views.read_preset(session, action)
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else None
        if status in (401, 403):
            raise SignInError("This Epic client is not authorized for this service.") from None
        if status == 429:
            raise ValueError("Epic is rate limiting this service. Try again shortly.") from None
        raise ValueError("The Epic service is currently unavailable.") from None
    except requests.RequestException:
        raise ValueError("Could not reach the Epic service.") from None
    if session is not _session:
        raise SignInError("The Epic session changed. Run the request again.")
    if action == "explore":
        return {"data": result, "status": session.trace.status, "ms": round((time.monotonic()-elapsed)*1000)}
    return result
