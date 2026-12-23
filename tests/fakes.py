"""Stand-ins for the network, so that tests never leave the laptop."""
import json
import pathlib

import requests

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


def load_fixture(name):
    """A saved answer from NASA's search service. A fresh copy every call."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeResponse:
    """Stands in for a requests.Response."""

    def __init__(self, payload, status=200, headers=None):
        self.payload = payload
        self.status_code = status
        self.headers = headers or {}
        self.content = json.dumps(payload).encode("utf-8")

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")


class FakeHTTP:
    """Stands in for requests.Session. Hands out queued answers and remembers each question."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def get(self, url, **keywords):
        self.calls.append((url, keywords))
        assert self.answers, "the code asked more questions than the test queued answers"
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
