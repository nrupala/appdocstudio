"""Standards-format packs + API + agent surfaces (owner extension, 2026-10-26).

Run: PYTHONPATH=src python3 -m unittest discover -s tests
"""

import json
import sys
import threading
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from appdocstudio.agent import run_task, tool_schemas
from appdocstudio.api import handle_post, make_server
from appdocstudio.formats import FORMAT_IDS, get_format, sentence_case, title_case
from appdocstudio.packs import build_pack
from appdocstudio.scanner import scan_project

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class FormatProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Scan the fixture project once for all tests in this class."""
        cls.project = scan_project(FIXTURES)

    def render(self, role, fmt):
        """Render one role pack for the scanned fixture project in the given format profile."""
        return build_pack(self.project, role).to_markdown(self.project, fmt)

    def test_all_profiles_render(self):
        """Every format profile renders the developer pack including its API reference section."""
        for fid in FORMAT_IDS:
            text = self.render("developers", fid)
            self.assertIn("API reference", text, fid)

    def test_base_output_unchanged(self):
        """The base Diátaxis rendering keeps the plain quadrant headings and adds no standards front matter."""
        text = self.render("users", "diataxis")
        self.assertIn("## Tutorial", text)
        self.assertNotIn("Foreword", text)

    def test_iso_numbered_clauses_and_foreword(self):
        """The ISO profile adds a Foreword, clause-numbered headings, and the shall/should verbal-forms note."""
        text = self.render("users", "iso")
        self.assertIn("## Foreword", text)
        self.assertIn("## 1 Introduction", text)  # Tutorial quadrant, clause 1
        self.assertIn("### 1.1 Getting started", text)
        self.assertIn("shall", text)  # conventions note

    def test_w3c_front_matter_and_keywords(self):
        """The W3C profile adds Abstract and Status of This Document sections, the RFC 2119 keyword note, and the not-a-W3C-publication disclaimer."""
        text = self.render("users", "w3c")
        self.assertIn("## Abstract", text)
        self.assertIn("## Status of This Document", text)
        self.assertIn("RFC 2119", text)
        self.assertIn("not a W3C publication", text)

    def test_en_european_foreword(self):
        """The EN profile adds a European foreword and clause-numbered headings."""
        text = self.render("users", "en")
        self.assertIn("## European foreword", text)
        self.assertIn("## 1 Introduction", text)

    def test_heading_cases(self):
        """Sentence case and title case transform headings as expected, and the Google and Apple profiles rename the How-to quadrant in their house styles."""
        self.assertEqual(sentence_case("Cut a Release and Ship It"), "Cut a release and ship it")
        self.assertEqual(title_case("cut a release and ship it"), "Cut a Release and Ship It")
        google = self.render("maintainers", "google")
        self.assertIn("## How-to guide", google)
        apple = self.render("maintainers", "apple")
        self.assertIn("## How-To", apple)

    def test_unknown_format_rejected(self):
        """Looking up an unknown format id raises ValueError."""
        with self.assertRaises(ValueError):
            get_format("klingon")


class ApiTests(unittest.TestCase):
    def test_handle_post_role_pack_iso(self):
        """POST /v1/role-pack in the ISO profile returns 200 with content carrying the ISO front matter."""
        status, body = handle_post("/v1/role-pack",
                                   {"path": str(FIXTURES), "role": "users",
                                    "doc_format": "iso"})
        self.assertEqual(status, 200)
        self.assertIn("## Foreword", body["content"])

    def test_handle_post_errors(self):
        """A scan POST missing its path field returns 400, and an unknown POST route returns 404."""
        status, _ = handle_post("/v1/scan", {})
        self.assertEqual(status, 400)
        status, _ = handle_post("/v1/nope", {"path": str(FIXTURES)})
        self.assertEqual(status, 404)

    def test_http_round_trip(self):
        """A live server answers /health and serves /v1/formats with one entry per format profile."""
        server = make_server("127.0.0.1", 0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as r:
                self.assertEqual(json.loads(r.read())["status"], "ok")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/formats", timeout=5) as r:
                formats = json.loads(r.read())["formats"]
            self.assertEqual(len(formats), len(FORMAT_IDS))
        finally:
            server.shutdown()


class AgentTests(unittest.TestCase):
    def test_schemas_cover_all_tools(self):
        """The agent tool schemas name exactly the four agent-callable tools."""
        names = {s["name"] for s in tool_schemas()}
        self.assertEqual(names, {"scan_project", "generate_docs", "role_pack", "list_formats"})

    def test_run_task_list_formats(self):
        """The agent list_formats task succeeds and its result names the ISO format."""
        result = run_task({"task": "list_formats", "arguments": {}})
        self.assertTrue(result["ok"])
        self.assertIn("ISO format", result["result"])

    def test_run_task_role_pack_w3c(self):
        """The agent role_pack task renders the ops pack in the W3C profile, including its Status of This Document section."""
        result = run_task({"task": "role_pack",
                           "arguments": {"path": str(FIXTURES), "role": "ops",
                                         "doc_format": "w3c"}})
        self.assertTrue(result["ok"])
        self.assertIn("Status of This Document", result["result"])

    def test_run_task_unknown(self):
        """An unknown agent task returns a result flagged not-ok instead of raising."""
        result = run_task({"task": "explode", "arguments": {}})
        self.assertFalse(result["ok"])


if __name__ == "__main__":
    unittest.main()
