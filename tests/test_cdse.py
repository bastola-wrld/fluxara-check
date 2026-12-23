"""Tests for logging in to the Copernicus Data Space and fetching files. No network."""
from datetime import UTC, datetime, timedelta

import pytest
import requests

from fluxara_check import cdse

ENV = {"CDSE_USERNAME": "someone@example.org", "CDSE_PASSWORD": "pass=word 1"}
FILE = "https://download.dataspace.copernicus.eu/odata/v1/Products(abc)/Nodes(B12.jp2)/$value"
START = datetime(2026, 12, 23, 15, 0, 0, tzinfo=UTC)


class Answer:
    """Stands in for a requests.Response."""

    def __init__(self, status=200, content=b"", payload=None, headers=None):
        self.status_code = status
        self.content = content
        self.payload = payload
        self.headers = headers or {}

    def json(self):
        if self.payload is None:
            raise ValueError("not JSON")
        return self.payload


def token(name="token-1", lasts=1800):
    # On 23 Dec 2026 the real service gave a token that lasts 1800 seconds.
    return Answer(payload={"access_token": name, "expires_in": lasts, "token_type": "Bearer"})


class Service:
    """A fake login service and download host. Remembers every question."""

    def __init__(self, logins=(), files=()):
        self.logins = list(logins)
        self.files = list(files)
        self.posts = []
        self.gets = []

    def post(self, url, **keywords):
        self.posts.append((url, keywords))
        answer = self.logins.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def get(self, url, **keywords):
        self.gets.append((url, keywords))
        answer = self.files.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class Clock:
    def __init__(self, moment=START):
        self.moment = moment

    def __call__(self):
        return self.moment


def copernicus(service, clock=None, waits=None):
    return cdse.Copernicus(service, ENV, clock or Clock(), sleep=(waits.append if waits is not None else lambda _: None))


def test_the_login_is_read_from_env_as_written(tmp_path):
    path = tmp_path / ".env"
    path.write_text("# a note\nEARTHDATA_TOKEN=abc\nCDSE_USERNAME=me@example.org\nCDSE_PASSWORD=p=a ss#1\n", encoding="utf-8")
    assert cdse.read_env(path) == {"EARTHDATA_TOKEN": "abc", "CDSE_USERNAME": "me@example.org", "CDSE_PASSWORD": "p=a ss#1"}
    assert cdse.read_env(tmp_path / "missing") == {}


def test_a_missing_login_is_named_before_anything_is_asked():
    with pytest.raises(cdse.LoginError, match="no value for CDSE_USERNAME and CDSE_PASSWORD"):
        cdse.Copernicus(Service(), {"EARTHDATA_TOKEN": "abc"}, Clock())
    with pytest.raises(cdse.LoginError, match="no value for CDSE_PASSWORD"):
        cdse.Copernicus(Service(), {"CDSE_USERNAME": "me", "CDSE_PASSWORD": ""}, Clock())


def test_a_file_is_fetched_with_the_token():
    service = Service(logins=[token()], files=[Answer(content=b"band")])
    assert copernicus(service).get(FILE) == b"band"
    (url, sent), = service.posts
    assert url == cdse.TOKEN_URL
    assert sent["data"] == {
        "client_id": "cdse-public", "grant_type": "password",
        "username": "someone@example.org", "password": "pass=word 1",
    }
    (url, asked), = service.gets
    assert url == FILE
    assert asked["headers"]["Authorization"] == "Bearer token-1"
    assert asked["allow_redirects"] is False


def test_the_token_is_never_sent_outside_the_copernicus_data_space():
    elsewhere = "https://zipper.creodias.eu/odata/v1/Assets(abc)/$value"
    service = Service(logins=[token()], files=[Answer(301, headers={"Location": elsewhere}), Answer(content=b"band")])
    assert copernicus(service).get(FILE) == b"band"
    first, second = service.gets
    assert first[1]["headers"]["Authorization"] == "Bearer token-1"
    assert second[0] == elsewhere
    assert "Authorization" not in second[1]["headers"]


@pytest.mark.parametrize(("url", "trusted"), [
    ("https://download.dataspace.copernicus.eu/x", True),
    ("https://dataspace.copernicus.eu/x", True),
    ("http://download.dataspace.copernicus.eu/x", False),
    ("https://dataspace.copernicus.eu.example.org/x", False),
    ("https://evildataspace.copernicus.eu/x", False),
])
def test_only_https_addresses_of_the_data_space_are_trusted(url, trusted):
    assert cdse.is_trusted(url) is trusted


def test_one_login_serves_many_files_until_the_token_runs_out():
    clock = Clock()
    service = Service(logins=[token("token-1"), token("token-2")], files=[Answer(content=b"1"), Answer(content=b"2"), Answer(content=b"3")])
    fetcher = copernicus(service, clock)
    fetcher.get(FILE)
    clock.moment = START + timedelta(minutes=27)
    fetcher.get(FILE)
    clock.moment = START + timedelta(minutes=28)  # two minutes before the 30 run out
    fetcher.get(FILE)
    assert fetcher.logins == 2
    assert [asked["headers"]["Authorization"] for _, asked in service.gets] == ["Bearer token-1", "Bearer token-1", "Bearer token-2"]


def test_a_refused_token_leads_to_one_new_login():
    service = Service(logins=[token("token-1"), token("token-2")], files=[Answer(401), Answer(content=b"band")])
    fetcher = copernicus(service)
    assert fetcher.get(FILE) == b"band"
    assert fetcher.logins == 2
    service = Service(logins=[token("token-1"), token("token-2")], files=[Answer(401), Answer(401)])
    with pytest.raises(cdse.FetchError, match="answered 401"):
        copernicus(service).get(FILE)


def test_a_refused_login_says_why_and_never_holds_the_password():
    answer = Answer(400, payload={"error": "invalid_grant", "error_description": "Invalid user credentials"})
    with pytest.raises(cdse.LoginError) as refused:
        copernicus(Service(logins=[answer])).get(FILE)
    assert str(refused.value) == "the Copernicus login was refused (400: Invalid user credentials)"
    assert "pass=word" not in str(refused.value)


def test_the_network_is_tried_again_after_a_wait():
    # On 23 Dec 2026 the download host could not be found for a moment, then came back.
    waits = []
    lost = requests.ConnectionError("Failed to resolve 'download.dataspace.copernicus.eu'")
    service = Service(logins=[token()], files=[lost, Answer(503), Answer(content=b"band")])
    fetcher = copernicus(service, waits=waits)
    assert fetcher.get(FILE) == b"band"
    assert (waits, fetcher.retries) == ([2, 5], 2)


def test_after_three_retries_the_failure_is_passed_on():
    waits = []
    lost = requests.ConnectionError("gone")
    service = Service(logins=[token()], files=[lost, lost, lost, lost])
    with pytest.raises(requests.ConnectionError):
        copernicus(service, waits=waits).get(FILE)
    assert waits == [2, 5, 10]
    assert len(service.gets) == 4


def test_a_missing_file_is_not_tried_again():
    waits = []
    service = Service(logins=[token()], files=[Answer(404)])
    with pytest.raises(cdse.FetchError, match="answered 404"):
        copernicus(service, waits=waits).get(FILE)
    assert waits == []


def test_endless_redirects_stop():
    loop = Answer(302, headers={"Location": FILE})
    service = Service(logins=[token()], files=[loop] * cdse.MOST_HOPS)
    with pytest.raises(cdse.FetchError, match="more than 6 redirects"):
        copernicus(service).get(FILE)


class Status:
    def __init__(self, status, headers=None):
        self.status_code = status
        self.headers = headers or {}


class Queue:
    def __init__(self, answers):
        self.answers = list(answers)
        self.asked = 0

    def get(self, url, **keywords):
        self.asked += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def patient(answers):
    waited = []
    return cdse.Patient(Queue(answers), waited.append), waited


def test_a_busy_service_is_asked_again_after_the_waits():
    service, waited = patient([Status(429), Status(503), Status(200)])
    assert service.get("https://stac.dataspace.copernicus.eu/v1/search").status_code == 200
    assert (waited, service.retries) == ([5, 15], 2)


def test_the_wait_the_service_asks_for_is_kept_up_to_two_minutes():
    service, waited = patient([Status(429, {"Retry-After": "40"}), Status(429, {"Retry-After": "999"}), Status(429, {"Retry-After": "soon"}), Status(200)])
    assert service.get("https://x").status_code == 200
    assert waited == [40, 120, 30]


def test_a_service_that_stays_busy_gives_its_last_answer():
    service, waited = patient([Status(429)] * 5)
    assert service.get("https://x").status_code == 429
    assert (waited, service.retries, service.http.asked) == ([5, 15, 30, 60], 4, 5)


def test_a_lost_connection_is_tried_again_and_the_last_one_is_raised():
    service, waited = patient([requests.ConnectionError("gone"), Status(200)])
    assert service.get("https://x").status_code == 200
    assert waited == [5]
    service, _ = patient([requests.Timeout("slow")] * 5)
    with pytest.raises(requests.Timeout):
        service.get("https://x")


@pytest.mark.parametrize("status", [200, 400, 404])
def test_an_answer_that_is_not_busy_is_not_asked_again(status):
    service, waited = patient([Status(status)])
    assert service.get("https://x").status_code == status
    assert (waited, service.retries) == ([], 0)
