"""Logging in to the Copernicus Data Space and fetching files from it."""
import pathlib
import time
from datetime import timedelta
from urllib.parse import urlsplit

import requests

# The login service of the Copernicus Data Space. A token comes from the account's email
# and password, with the public client cdse-public. On 23 Dec 2026 a token lasted
# 30 minutes (expires_in 1800).
# https://documentation.dataspace.copernicus.eu/APIs/Token.html (read 23 Dec 2026)
TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
CLIENT_ID = "cdse-public"
NAMES = ("CDSE_USERNAME", "CDSE_PASSWORD")  # the names in .env
TRUSTED = "dataspace.copernicus.eu"  # the token is only ever sent to this domain
RENEW_BEFORE = timedelta(minutes=2)

# On 23 Dec 2026 the network lost the download host for a moment and found it again a
# minute later. So a failed request is tried again, a few times, after a short wait.
WAITS = (2, 5, 10)  # seconds before the first, second and third retry
TRY_AGAIN = {429, 500, 502, 503, 504}
TIMEOUT = 120  # seconds. One band is about 18.6 MB and took 8.5 s on 23 Dec 2026.
MOST_HOPS = 6
WHO = {"User-Agent": "fluxara-check"}


class LoginError(Exception):
    """The login is missing from .env, or the service refused it."""


class FetchError(Exception):
    """A file could not be fetched."""


def read_env(path=".env"):
    """The name=value lines of .env as a dict. Values are kept exactly as written."""
    values = {}
    path = pathlib.Path(path)
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            name, value = line.split("=", 1)
            values[name.strip()] = value.rstrip("\r")
    return values


def is_trusted(url):
    """True for an https address on the Copernicus Data Space. Only these get the token."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and (host == TRUSTED or host.endswith("." + TRUSTED))


def short(url):
    """An address shortened for messages: the host and the last part of the path."""
    parts = urlsplit(url)
    return f"{parts.hostname}/.../{parts.path.rsplit('/', 2)[-2]}"


class Copernicus:
    """
    Fetches files from the Copernicus Data Space with the login in .env.
    It logs in on first use and again shortly before the token runs out. The token is
    kept in memory only: it is never printed and never written to a file.
    """

    def __init__(self, http, env, clock, sleep=time.sleep):
        missing = [name for name in NAMES if not env.get(name)]
        if missing:
            raise LoginError(f".env has no value for {' and '.join(missing)}")
        self.http = http
        self.username = env["CDSE_USERNAME"]
        self.password = env["CDSE_PASSWORD"]
        self.clock = clock
        self.sleep = sleep
        self.token = None
        self.renew_at = None
        self.logins = 0
        self.retries = 0

    def send(self, method, url, **keywords):
        """One request, tried again after a short wait when the network or the service fails."""
        for attempt in range(len(WAITS) + 1):
            last = attempt == len(WAITS)
            try:
                response = method(url, timeout=TIMEOUT, **keywords)
            except (requests.ConnectionError, requests.Timeout):
                if last:
                    raise
            else:
                if response.status_code not in TRY_AGAIN or last:
                    return response
            self.retries += 1
            self.sleep(WAITS[attempt])
        raise AssertionError("not reached")

    def login(self):
        form = {
            "client_id": CLIENT_ID,
            "grant_type": "password",
            "username": self.username,
            "password": self.password,
        }
        response = self.send(self.http.post, TOKEN_URL, data=form, headers=WHO)
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if response.status_code == 200 and payload.get("access_token"):
            self.token = payload["access_token"]
        else:
            why = payload.get("error_description")
            reason = f"{response.status_code}: {why}" if why else str(response.status_code)
            raise LoginError(f"the Copernicus login was refused ({reason})")
        lasts = timedelta(seconds=int(payload.get("expires_in", 600)))
        self.renew_at = self.clock() + lasts - RENEW_BEFORE
        self.logins += 1

    def get(self, url):
        """The bytes of one file. Follows redirects itself, so the token never leaves the domain."""
        if self.token is None or self.clock() >= self.renew_at:
            self.login()
        logged_in_again = False
        for _ in range(MOST_HOPS):
            headers = dict(WHO)
            if is_trusted(url):
                headers["Authorization"] = f"Bearer {self.token}"
            response = self.send(self.http.get, url, headers=headers, allow_redirects=False)
            target = response.headers.get("Location")
            if response.status_code in (301, 302, 303, 307, 308) and target:
                url = target
                continue
            if response.status_code == 401 and not logged_in_again:
                self.login()
                logged_in_again = True
                continue
            if response.status_code == 200:
                return response.content
            raise FetchError(f"{short(url)} answered {response.status_code}")
        raise FetchError(f"more than {MOST_HOPS} redirects for {short(url)}")
