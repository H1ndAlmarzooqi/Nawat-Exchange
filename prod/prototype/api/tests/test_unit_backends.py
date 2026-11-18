"""Unit tests: the GPU-then-Mac router, retries on the next server, and the checks before a row is saved."""

import pytest

from nawat import backends as be
from nawat.config import settings

MANIFEST = {"evidence_rule": True}
ROW = {"quotes": {"Q1.a": "text"}}


class Fake:
    """A model server that answers from a script: a value, or an exception to raise."""

    def __init__(self, name, step1=None, step2=None):
        self.name, self._s1, self._s2, self.calls = name, step1, step2, 0

    def step1(self, row, release):
        self.calls += 1
        if isinstance(self._s1, Exception):
            raise self._s1
        return self._s1

    def step2(self, row, release):
        self.calls += 1
        if isinstance(self._s2, Exception):
            raise self._s2
        return self._s2


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(settings, "row_backoff", 0.0)
    monkeypatch.setattr(settings, "row_tries", 2)


class Flaky(Fake):
    """Down for the first `down` calls, then answers."""

    def __init__(self, name, down, step1=None, step2=None):
        super().__init__(name, step1, step2)
        self.down = down

    def step1(self, row, release):
        if self.calls < self.down:
            self.calls += 1
            raise be.ServerDown(f"{self.name}: injected")
        return super().step1(row, release)

    def step2(self, row, release):
        if self.calls < self.down:
            self.calls += 1
            raise be.ServerDown(f"{self.name}: injected")
        return super().step2(row, release)


GOOD = ('{"label": "adaptable", "evidence": "Q1.a"}', 12)


def test_step1_uses_first_server_that_answers():
    gpu, mac = Fake("gpu", step1=be.ServerDown("gpu: ConnectError")), Fake("mac", step1=(0.8, True))
    p, keep, server, _ms = be.run_step1({}, {}, [gpu, mac])
    assert (p, keep, server) == (0.8, True, "mac")


def test_step1_all_servers_down_fails_the_row():
    with pytest.raises(be.RowFailed, match="no model server answered"):
        be.run_step1({}, {}, [Fake("gpu", step1=be.ServerDown("x")), Fake("mac", step1=be.ServerDown("y"))])


def test_step2_too_long_on_gpu_is_retried_on_mac():
    gpu, mac = Fake("gpu", step2=be.TooLong("limit")), Fake("mac", step2=GOOD)
    label, evidence, _text, tokens, server, _ms = be.run_step2({}, {}, [gpu, mac])
    assert (label, evidence, tokens, server) == ("adaptable", "Q1.a", 12, "mac")


def test_step2_too_long_everywhere_fails_with_reason():
    with pytest.raises(be.RowFailed, match="on every server"):
        be.run_step2({}, {}, [Fake("gpu", step2=be.TooLong("limit")), Fake("mac", step2=be.TooLong("limit"))])


def test_step2_broken_json_fails_the_row_not_unknown():
    with pytest.raises(be.RowFailed, match="no valid JSON"):
        be.run_step2({}, {}, [Fake("gpu", step2=("I think it is reusable", 5))])


def test_check_rejects_unknown_label():
    with pytest.raises(be.RowFailed, match="unknown label"):
        be.check(ROW, "maybe", None, MANIFEST)


def test_check_drops_a_quote_from_another_profile():
    assert be.check(ROW, "conflict", "Q9.z", {"evidence_rule": False}) == ("conflict", None)


def test_evidence_rule_downgrades_reuse_without_quote():
    assert be.check(ROW, "reusable", None, MANIFEST) == ("unknown", None)
    assert be.check(ROW, "reusable", "Q1.a", MANIFEST) == ("reusable", "Q1.a")


def test_route_auto_skips_gpu_when_its_health_check_fails(monkeypatch):
    class Health:
        def __init__(self, name, up):
            self.name, self.up = name, up

        def health(self):
            return {"up": self.up}

    gpu, mac = Health("gpu", False), Health("mac", True)
    monkeypatch.setattr(be, "backends", lambda: {"gpu": gpu, "mac": mac, "replay": None})
    monkeypatch.setattr(be.time, "sleep", lambda s: None)
    assert be.route("auto") == [mac]
    gpu.up = True
    assert be.route("auto") == [gpu, mac]
    assert be.route("mac") == [mac]


def test_a_server_down_once_is_tried_again_on_the_same_server():
    gpu, mac = Flaky("gpu", down=1, step1=(0.7, True)), Fake("mac", step1=(0.1, False))
    p, keep, server, _ms = be.run_step1({}, {}, [gpu, mac])
    assert (p, keep, server, gpu.calls, mac.calls) == (0.7, True, "gpu", 2, 0)


def test_a_server_still_down_after_its_tries_moves_on_to_the_next():
    gpu, mac = Flaky("gpu", down=5, step2=GOOD), Fake("mac", step2=GOOD)
    *_, server, _ms = be.run_step2(ROW, {}, [gpu, mac])
    assert (server, gpu.calls, mac.calls) == ("mac", 2, 1)


def test_a_refusal_is_not_retried():
    gpu = Fake("gpu", step2=be.RowFailed("gpu refused the request: HTTP 400"))
    with pytest.raises(be.RowFailed, match="refused"):
        be.run_step2(ROW, {}, [gpu])
    assert gpu.calls == 1


def test_one_failed_health_check_does_not_send_a_check_to_the_mac(monkeypatch):
    """Experiment 10: under load the tunnel refused single health checks, and whole checks went to the Mac."""
    answers = [False, True]

    class Gpu:
        name = "gpu"

        def health(self):
            return {"up": answers.pop(0) if answers else False}

    gpu, mac = Gpu(), Fake("mac")
    monkeypatch.setattr(be, "backends", lambda: {"gpu": gpu, "mac": mac, "replay": None})
    slept = []
    monkeypatch.setattr(be.time, "sleep", slept.append)
    assert be.route("auto") == [gpu, mac]  # down once, up on the second try
    assert slept == [settings.health_pause]
    slept.clear()
    assert be.route("auto") == [mac]  # down on every try: the Mac
    assert len(slept) == settings.health_tries - 1
