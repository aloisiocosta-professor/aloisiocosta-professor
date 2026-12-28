import datetime as dt
import unittest
import xml.etree.ElementTree as ET
from scripts.dashboard import collect, markdown, svg, Unavailable

class Client:
    def pages(self, path, query=None, key=None, anonymous=False):
        if path.endswith("/repos"):
            return [{"name":"public", "private":False, "owner":{"login":"example"}, "stargazers_count":2, "forks_count":1, "language":"Python"},
                    {"name":"SECRET", "private":True, "owner":{"login":"example"}}]
        if path.endswith("projectsV2"):
            return [{"public":True}, {"public":False,"title":"SECRET"}]
        if path.endswith("/issues"):
            return [{"state":"open"},{"state":"closed"},{"state":"open","pull_request":{}}]
        if path.endswith("/milestones"):
            return [{"state":"open"},{"state":"closed"}]
        if path.endswith("/releases"):
            return [{"draft":False},{"draft":True}]
        if path.endswith("/runs"):
            return [{"conclusion":"success"},{"conclusion":"failure"},{"conclusion":None}]
        if path.endswith("/commits"):
            return [{},{}]
        if path.endswith("/workflows"):
            return [{}]
        if path.endswith("/events/public"):
            return [{"public":True,"id":"1","type":"PushEvent"},
                    {"public":True,"id":"1","type":"PushEvent"},
                    {"public":False,"id":"2","type":"PushEvent"}]
        raise AssertionError(path)
    def search(self, query):
        if "reviewed-by" in query:
            raise Unavailable("403")
        return 0

class TestDashboard(unittest.TestCase):
    def setUp(self):
        self.report = collect(Client(), "example", dt.datetime(2026,12,28,tzinfo=dt.timezone.utc))
        self.m = self.report["metrics"]
    def test_visibility(self):
        self.assertEqual(self.m["Repositórios públicos"],1)
        self.assertEqual(self.m["Projects públicos"],1)
        self.assertNotIn("SECRET", str(self.report))
    def test_distinguish_issues_prs(self):
        self.assertEqual(self.m["Issues abertas nos repos próprios"],1)
        self.assertEqual(self.m["PRs abertos nos repos próprios"],1)
    def test_ci(self):
        self.assertEqual(self.m["Execuções CI (30 dias)"],3)
        self.assertEqual(self.m["CI sucesso (30 dias)"],1)
        self.assertEqual(self.m["CI falha (30 dias)"],1)
    def test_missing_not_zero(self):
        self.assertIsNone(self.m["PRs públicos revisados pelo titular"])
        self.assertIn("N/D",markdown(self.report))
        self.assertEqual(self.m["Issues públicas abertas pelo titular"],0)
    def test_events_deduplicated(self):
        self.assertEqual(self.m["Pushes públicos observados"],1)
    def test_outputs(self):
        ET.fromstring(svg(self.report))
        self.assertIn("Observabilidade",markdown(self.report))
    def test_username_validation(self):
        with self.assertRaises(ValueError):
            collect(Client(),"../private",dt.datetime.now(dt.timezone.utc))

if __name__ == "__main__":
    unittest.main()
