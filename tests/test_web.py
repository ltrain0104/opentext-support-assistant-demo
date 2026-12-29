"""
HTTP interface tests.  Require fastapi and httpx (requirements.txt).

Runs the real FastAPI app in-process with the scripted offline extractor.
No network, no model, no credentials.
"""

import unittest
from pathlib import Path

from tests._optional import requires

FIXTURE_PATH = Path(__file__).parent.parent / "fixtures" / "products.json"
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
ORIGIN = {"Origin": BASE}
MOBILE_DOC_URL = (
    "https://support.opentext.com/csm?id=ot_kb_search_results"
    "&kb_category=9065f2c11b96c9109b6987b7624bcbcc"
    "&spa=1&u_application=008052801b3a891061a7a8e22a4bcbd1"
)
OPENING = "Where are the manuals for one of the Content Server add-ons?"


@requires("fastapi", "httpx")
class TestWebInterface(unittest.TestCase):

    def setUp(self):
        from fastapi.testclient import TestClient

        from src.extraction import ScriptedExtractor
        from src.registry import ResourceRegistry
        from src.service import AssistantService, SearchMode
        from src.web import create_app

        registry = ResourceRegistry.from_fixture(FIXTURE_PATH)
        self.service = AssistantService(
            registry, ScriptedExtractor(registry.product_names()),
            search_mode=SearchMode.NOT_CONFIGURED,
        )
        self.client = TestClient(create_app(self.service, port=PORT), base_url=BASE)

    def session(self):
        response = self.client.post("/api/session", json={}, headers=ORIGIN)
        self.assertEqual(response.status_code, 200)
        return response.json()["session_id"]

    def turn(self, sid, message):
        return self.client.post(
            "/api/turn", json={"session_id": sid, "message": message}, headers=ORIGIN
        )

    # --- pages and headers -------------------------------------------------

    def test_index_served_with_security_headers(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        csp = response.headers["content-security-policy"]
        self.assertIn("default-src 'self'", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")

    def test_static_script_served(self):
        response = self.client.get("/static/app.js")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("innerHTML", response.text)

    def test_api_docs_disabled(self):
        self.assertEqual(self.client.get("/docs").status_code, 404)
        self.assertEqual(self.client.get("/openapi.json").status_code, 404)

    def test_status(self):
        body = self.client.get("/api/status").json()
        self.assertIsNone(body["portal_check"])
        self.assertEqual(body["model"]["mode"], "offline")
        self.assertEqual(body["search"]["mode"], "not_configured")
        self.assertTrue(body["examples"])

    def test_portal_panel_uses_only_approved_public_metadata(self):
        from src.opentext import Check, GUIDE, TITLE

        self.service.portal_check = Check.FOUND
        self.assertIn('id="portal-panel" hidden', self.client.get("/").text)
        response = self.client.get("/api/status")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json()["portal_check"],
                         {"message": Check.FOUND.value, "url": GUIDE, "title": TITLE})
        self.service.portal_check = Check.NO_MATCH
        self.assertIsNone(self.client.get("/api/status").json()["portal_check"]["url"])

    def test_api_responses_not_cached(self):
        self.assertEqual(self.client.get("/api/status").headers["cache-control"], "no-store")

    @requires("anthropic", "httpx2")
    def test_live_task_and_starteam_http_turn(self):
        import json
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from src.app import main
        from src.opentext import Check, GUIDE
        from tests.test_anthropic_adapter import FAKE_KEY, message_body, payload
        import httpx2
        from src.anthropic_extractor import AnthropicExtractor

        workspace = FIXTURE_PATH.parents[1] / "OpenText.code-workspace"
        tasks = json.loads(workspace.read_text("utf-8"))["tasks"]["tasks"]
        args = next(t["args"] for t in tasks if t["label"] == "Start live chat with OpenText check")
        self.assertEqual(args[:2], ["-m", "src.app"])
        body = message_body(json.dumps(payload(product_name="StarTeam", resource_type="documentation")))
        transport = httpx2.MockTransport(lambda _request: httpx2.Response(200, json=body))
        with httpx2.Client(transport=transport) as client:
            adapter = AnthropicExtractor.from_api_key(FAKE_KEY, http_client=client)
            with patch("src.opentext.run_check", return_value=Check.FOUND), \
                    patch("getpass.getpass", return_value=FAKE_KEY), \
                    patch("sys.stdin.isatty", return_value=True), \
                    patch.object(AnthropicExtractor, "from_api_key", return_value=adapter), \
                    patch("uvicorn.run") as start, patch("sys.stderr"):
                self.assertEqual(main(args[2:]), 0)
            self.assertEqual(start.call_args.kwargs["port"], 8002)
            origin = "http://127.0.0.1:8002"
            with TestClient(start.call_args.args[0], base_url=origin) as web:
                self.assertIn('id="try-starteam"', web.get("/").text)
                status = web.get("/api/status").json()
                self.assertEqual(status["model"]["mode"], "live")
                self.assertEqual(status["portal_check"]["url"], GUIDE)
                headers = {"Origin": origin}
                sid = web.post("/api/session", json={}, headers=headers).json()["session_id"]
                turn = web.post("/api/turn", headers=headers, json={
                    "session_id": sid, "message": "How do I compare folders in StarTeam?"
                })
                self.assertEqual(turn.status_code, 200)
                self.assertNotIn(FAKE_KEY, turn.text)
                # Phase 1a: the keyword-selected guide summary was removed.  The
                # directory link is returned and no steps are shown.
                self.assertIsNone(turn.json()["public_reference"])
                self.assertIn("admhelp.microfocus.com/starteam/", turn.json()["resource"]["url"])
                self.assertNotIn(GUIDE, turn.text)
                self.assertEqual(turn.json()["meta"]["usage"]["input_tokens"], 321)

    # --- request guards ----------------------------------------------------

    def test_foreign_host_rejected(self):
        response = self.client.get("/api/status", headers={"Host": "attacker.example"})
        self.assertEqual(response.status_code, 400)

    def test_write_without_origin_rejected(self):
        self.assertEqual(self.client.post("/api/session", json={}).status_code, 403)

    def test_write_from_foreign_origin_rejected(self):
        response = self.client.post(
            "/api/session", json={}, headers={"Origin": "https://attacker.example"}
        )
        self.assertEqual(response.status_code, 403)

    def test_write_requires_json(self):
        response = self.client.post(
            "/api/session", content="{}", headers={**ORIGIN, "Content-Type": "text/plain"}
        )
        self.assertEqual(response.status_code, 415)

    def test_unexpected_field_rejected(self):
        sid = self.session()
        response = self.client.post(
            "/api/turn", json={"session_id": sid, "message": "hi", "url": "x"}, headers=ORIGIN
        )
        self.assertEqual(response.status_code, 422)

    def test_overlong_message_rejected(self):
        self.assertEqual(self.turn(self.session(), "x" * 1001).status_code, 422)

    def test_no_submission_route(self):
        response = self.client.post("/api/handoff", json={}, headers=ORIGIN)
        self.assertIn(response.status_code, (404, 405))

    # --- conversations -----------------------------------------------------

    def example(self, label, sid=None):
        examples = self.client.get("/api/status").json()["examples"]
        text = next(e["text"] for e in examples if e["label"] == label)
        response = self.turn(sid or self.session(), text)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_importer_downloads_are_navigation_only(self):
        view = self.example("Importer downloads")
        self.assertEqual(view["source"]["product_id"], "APP0437")
        self.assertEqual(view["resource"]["label"], "Downloads")
        self.assertIn("id=product_download", view["resource"]["url"])
        self.assertIsNone(view["public_reference"])
        self.assertIsNone(view["handoff"])

    def test_knowledge_link_is_not_a_search_result(self):
        view = self.example("Mobile knowledge base")
        self.assertEqual(view["source"]["product_id"], "APP0438")
        self.assertEqual(view["resource"]["resource_type"], "knowledge")
        self.assertEqual(view["resource"]["label"], "Knowledge")
        self.assertEqual(view["search"]["mode"], "not_configured")
        self.assertIn("not configured", view["search"]["note"])
        self.assertIsNone(view["public_reference"])

    def test_public_examples_are_separate_from_support_links(self):
        for label, pid, host, fact in [
            ("Document versions", "APP0004", "developer.opentext.com", "/versions"),
            ("Offline access", "APP0438", "blogs.opentext.com", "offline"),
        ]:
            with self.subTest(label=label):
                view = self.example(label)
                self.assertEqual(view["source"]["product_id"], pid)
                self.assertEqual(view["resource"]["resource_type"], "documentation")
                self.assertTrue(view["resource"]["url"].startswith("https://support.opentext.com/"))
                ref = view["public_reference"]
                self.assertTrue(ref["url"].startswith(f"https://{host}/"))
                self.assertIn(fact, ref["summary"])
                self.assertEqual(ref["reviewed"], "2026-12-13")

    def test_handoff_preserves_unknown_version_without_inventing_an_error(self):
        sid = self.session()
        first = self.example("Report the file problem", sid)
        self.assertEqual(first["action"], "clarify")
        self.assertIsNone(first["public_reference"])
        view = self.example("Confirm the product", sid)
        self.assertIsNone(view["public_reference"])
        draft = view["handoff"]["text"]
        for expected in ("Affected users: 6", "Sign-in: working", "Error code: not provided",
                         "cannot determine the version"):
            self.assertIn(expected, draft)

    def test_no_public_example_on_lifecycle_or_general_portal(self):
        sid = self.session()
        self.example("Ask about support status", sid)
        self.assertIsNone(self.example("Name the base product", sid)["public_reference"])
        sid = self.session()
        self.example("Offline access", sid)
        self.example("Ask for the portal instead", sid)
        view = self.example("Confirm the portal", sid)
        self.assertTrue(view["resource"]["general_support"])
        self.assertIsNone(view["public_reference"])

    def test_manuals_conversation_over_http(self):
        sid = self.session()
        first = self.turn(sid, OPENING).json()
        self.assertEqual(first["action"], "clarify")
        second = self.turn(sid, "The mobile one.").json()
        self.assertIsNone(second["public_reference"])
        self.assertEqual(second["resource"]["url"], MOBILE_DOC_URL)

        self.assertEqual(second["source"]["product_page"],
                         "https://my.opentext.com/support/products/APP0438")

    def test_switching_products_honours_the_new_explicit_destination(self):
        sid = self.session()
        self.example("Document versions", sid)
        switched = self.example("Importer downloads", sid)
        self.assertEqual(switched["source"]["product_id"], "APP0437")
        self.assertEqual(switched["resource"]["resource_type"], "downloads")
        self.assertIsNone(switched["public_reference"])
        second = self.example("Mobile knowledge base", sid)
        self.assertEqual(second["resource"]["resource_type"], "knowledge")
        self.assertEqual(second["source"]["product_page"],
                         "https://my.opentext.com/support/products/APP0438")

    def test_model_failure_returns_502_and_keeps_state(self):
        sid = self.session()
        self.turn(sid, OPENING)
        failure = self.turn(sid, "[Simulate model timeout]")
        self.assertEqual(failure.status_code, 502)
        self.assertEqual(failure.json()["error"]["kind"], "timeout")
        reply = self.turn(sid, "The mobile one.").json()
        self.assertEqual(reply["resource"]["url"], MOBILE_DOC_URL)

    def test_unscripted_message_explained(self):
        response = self.turn(self.session(), "Tell me a joke")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["kind"], "unscripted")

    def test_unknown_session_404(self):
        self.assertEqual(self.turn("not-a-session", "hello").status_code, 404)

    def test_reset_invalidates_previous_session(self):
        old = self.session()
        response = self.client.post("/api/session", json={"replace": old}, headers=ORIGIN)
        self.assertNotEqual(response.json()["session_id"], old)
        self.assertEqual(self.turn(old, OPENING).status_code, 404)

    def test_two_http_sessions_isolated(self):
        first, second = self.session(), self.session()
        self.turn(first, OPENING)
        other = self.turn(second, "The mobile one.").json()
        self.assertNotEqual(other["resource"]["url"], MOBILE_DOC_URL)
        mine = self.turn(first, "The mobile one.").json()
        self.assertEqual(mine["resource"]["url"], MOBILE_DOC_URL)



@requires("fastapi", "httpx")
class TestSyntheticRetrievalOverHttp(unittest.TestCase):
    """Phase 1b over HTTP: the synthetic demo exactly as `--search synthetic` builds it."""

    def setUp(self):
        from fastapi.testclient import TestClient

        from src.app import build_service
        from src.web import create_app

        self.service = build_service("offline", "", "synthetic")
        self.client = TestClient(create_app(self.service, port=PORT), base_url=BASE)
        response = self.client.post("/api/session", json={}, headers=ORIGIN)
        self.sid = response.json()["session_id"]

    def turn(self, message):
        response = self.client.post("/api/turn", json={"session_id": self.sid, "message": message},
                                    headers=ORIGIN)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_status_labels_synthetic_search(self):
        status = self.client.get("/api/status").json()
        self.assertEqual(status["search"]["mode"], "synthetic")
        self.assertTrue(status["search"]["synthetic"])

    def test_folder_question_shows_terms_citation_and_labels(self):
        view = self.turn("How do I compare two folders in StarTeam before merging them?")
        self.assertEqual(view["retrieval"]["query"], "StarTeam comparing merging folders")
        self.assertTrue(view["retrieval"]["synthetic"])
        [cited] = view["citations"]
        self.assertEqual(cited["evidence"], "reviewed")
        self.assertTrue(cited["url"].startswith("https://admhelp.microfocus.com/starteam/"))
        self.assertEqual(view["guidance"], [])
        self.assertNotIn("attacker.example", str(view))

    def test_version_clarification_over_http(self):
        first = self.turn("Since the upgrade I cannot open documents in Content Server Mobile.")
        self.assertEqual(first["outstanding"], "version")
        second = self.turn("It is 16.2.")
        self.assertEqual(second["guidance"][0]["evidence"], "synthetic")

    # Phase 1b review scenarios, exactly as scripted in the page.
    FOLDERS = "How do I compare two folders in StarTeam before merging them?"
    MOBILE = "Since the upgrade I cannot open documents in Content Server Mobile."

    def assertNoPreviousIssue(self, view):
        text = str(view)
        for stale in ("Opening documents", "Cannot open files", "Synthetic step",
                      "comparing merging folders", "File Compare/Merge"):
            self.assertNotIn(stale, text)
        self.assertEqual((view["guidance"], view["citations"]), ([], []))

    def test_scenario_a_confirmed_portal_replaces_the_folder_question(self):
        self.turn(self.FOLDERS)
        self.assertEqual(self.turn("Actually, I need the support portal instead.")["action"],
                         "confirm_goal")
        view = self.turn("Yes, the support portal.")
        self.assertNoPreviousIssue(view)
        self.assertIsNone(view["resource"])
        self.assertIn("lists no Support Portal for StarTeam", view["message"])
        self.assertIn("Requested: Support Portal", view["handoff"]["text"])

    def test_scenario_b_offline_access_documentation_starts_fresh(self):
        self.turn(self.MOBILE), self.turn("It is 16.2.")
        view = self.turn("Where are the Content Server Mobile docs? Our field team needs offline access.")
        self.assertNoPreviousIssue(view)
        self.assertEqual(view["resource"]["resource_type"], "documentation")
        self.assertEqual(view["public_reference"]["title"], "Offline access for field teams")
        self.assertIsNone(view["handoff"])

    def test_scenario_c_knowledge_base_starts_fresh(self):
        self.turn(self.MOBILE), self.turn("It is 16.2.")
        view = self.turn("Where can I browse knowledge articles for Content Server Mobile?")
        self.assertNoPreviousIssue(view)
        self.assertEqual(view["resource"]["resource_type"], "knowledge")
        self.assertIsNone(view["handoff"])

    def test_new_issue_while_version_question_is_outstanding(self):
        self.assertEqual(self.turn(self.MOBILE)["outstanding"], "version")
        view = self.turn("Offline content does not synchronise in Content Server Mobile.")
        self.assertIn("disagree", view["message"])
        self.assertNotIn("Cannot open files", view["handoff"]["text"])
        self.assertNotIn("Mobile client", view["handoff"]["text"])

    def test_page_script_renders_retrieval_labels_without_markup(self):
        script = self.client.get("/static/app.js").text
        for label in ("Reviewed guidance", "Synthetic guidance", "Search sent",
                      "Verified directory link", "Steps withheld"):
            self.assertIn(label, script)
        self.assertNotIn("innerHTML", script)

if __name__ == "__main__":
    unittest.main()
