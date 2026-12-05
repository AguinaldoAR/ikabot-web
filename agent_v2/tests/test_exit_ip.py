"""N-297: the agent tells the hub by which address each account leaves."""
import hashlib
import importlib.util
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

# loaded from its file: other tests leave a stub "sessions" module behind (exit_ip only needs the standard library)
_spec = importlib.util.spec_from_file_location("n297_exit_ip", Path(__file__).resolve().parents[1] / "sessions" / "exit_ip.py")
_exit_ip = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_exit_ip)
ExitIPTracker, fingerprint = _exit_ip.ExitIPTracker, _exit_ip.fingerprint


class FakeHub:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def report_exit_ips(self, records):
        if self.fail:
            raise ConnectionError("hub away")
        self.sent.append(records)
        return {"saved": len(records)}


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


class ExitIPTrackerTests(unittest.TestCase):
    def setUp(self):
        self.measures = []
        self.clock = Clock()
        self.ips = {"http://u:p@10.0.0.1:8080": "203.0.113.118", "": "198.51.100.9"}

        def measure(proxy_url):
            self.measures.append(proxy_url)
            return self.ips.get(proxy_url, "")

        self.tracker = ExitIPTracker(measure=measure, clock=self.clock)
        self.hub = FakeHub()

    def test_the_proxy_is_named_without_its_address(self):
        self.assertEqual(fingerprint("http://user:secret@Proxy.Example:8080"),
                         hashlib.sha256(b"proxy.example:8080").hexdigest())
        self.assertEqual(fingerprint(""), "")

    def test_measured_at_login_then_each_job_counts_and_goes_in_batches(self):
        proxy = "http://u:p@10.0.0.1:8080"
        self.tracker.note(self.hub, "ga1", proxy, fresh_login=True)
        self.assertEqual(len(self.hub.sent), 1)                      # a new account on an address: right away
        first = self.hub.sent[0][0]
        self.assertEqual((first["exit_ip"], first["uses"], first["proxy_fingerprint"]), ("203.0.113.118", 1, fingerprint(proxy)))
        self.assertNotIn("10.0.0.1", str(self.hub.sent))                # the proxy's own address never goes
        for _ in range(3):
            self.clock.now += timedelta(minutes=2)
            self.tracker.note(self.hub, "ga1", proxy, fresh_login=False)
        self.assertEqual((len(self.hub.sent), len(self.measures)), (1, 1))   # reused session: no new measure, no post
        self.clock.now += timedelta(minutes=5)
        self.tracker.note(self.hub, "ga1", proxy, fresh_login=False)
        self.assertEqual(len(self.hub.sent), 2)
        self.assertEqual(self.hub.sent[1][0]["uses"], 4)

    def test_a_new_login_measures_again_and_a_changed_address_shows(self):
        proxy = "http://u:p@10.0.0.1:8080"
        self.tracker.note(self.hub, "ga1", proxy, fresh_login=True)
        self.ips[proxy] = "203.0.113.200"
        self.tracker.note(self.hub, "ga1", proxy, fresh_login=True)
        self.assertEqual([batch[0]["exit_ip"] for batch in self.hub.sent], ["203.0.113.118", "203.0.113.200"])

    def test_nothing_measured_nothing_sent_and_the_hub_away_keeps_the_uses(self):
        self.ips[""] = ""
        self.tracker.note(self.hub, "ga1", "", fresh_login=True)
        self.assertEqual(self.hub.sent, [])
        self.ips[""] = "198.51.100.9"
        away = FakeHub(fail=True)
        self.tracker.note(away, "ga1", "", fresh_login=True)
        self.tracker.note(away, "ga1", "", fresh_login=False)
        self.tracker.note(self.hub, "ga1", "", fresh_login=False)
        self.assertEqual(self.hub.sent[0][0]["uses"], 3)


if __name__ == "__main__":
    unittest.main()
