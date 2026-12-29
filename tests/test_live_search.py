"""Run the real service and replace only the interactive Chrome boundary."""
import json
import sys
import threading
import unittest
from unittest.mock import MagicMock, patch

from src.app import build_service, main
from src.opentext import GUIDE
from tests._optional import requires
from tests.test_opentext import manual, payload

QUESTION = "How do I compare two folders in StarTeam before merging them?"
ALTERNATE = ("https://admhelp.microfocus.com/starteam/en/17.3/online_help/"
             "Content/FC-Merge/Folder_Comparison.htm")
TARGET = ("https://my.opentext.com/api/web/support/search-results?"
          "start=1&maxResults=5&text=StarTeam%20comparing%20merging%20folders")
MANUAL_SEARCH = "https://my.opentext.com/api/web/support/search-results?start=1&maxResults=20&text="


class TestLiveSearch(unittest.TestCase):
    def setUp(self):
        module = MagicMock()
        module.TimeoutError = TimeoutError
        driver = module.sync_playwright.return_value.__enter__.return_value
        self.launch = driver.chromium.launch
        self.context = self.launch.return_value.new_context.return_value
        self.page = self.context.new_page.return_value
        self.page.is_closed.return_value = False
        self.page.url = "https://my.opentext.com/"
        self.page.get_by_text.return_value.first.is_visible.return_value = True
        self.get = self.context.request.get
        self.resp = self.get.return_value
        self.resp.url, self.resp.status = TARGET, 200
        self.resp.body.return_value = payload(manual())
        self.enterContext(patch.dict(sys.modules, {"playwright": MagicMock(),
                                                   "playwright.sync_api": module}))
        self.enterContext(patch("sys.stdin.isatty", return_value=True))
        self.confirm = self.enterContext(patch("builtins.input", return_value=""))
        self.service = build_service("portal", "", "live")
        self.addCleanup(self.service.close)
        self.sid = None

    def ask(self, message=QUESTION):
        self.sid = self.service.new_session(replace=self.sid)
        return self.service.handle_turn(self.sid, message)

    def test_only_targeted_query_and_actual_citation(self):
        self.assertFalse(self.service.status()["search"]["synthetic"])
        self.assertFalse(self.service.status()["model"]["sends_text_to_provider"])
        self.ask("Where are the Content Server Mobile docs? Our field team needs offline access.")
        self.launch.assert_not_called()
        for url in (GUIDE, ALTERNATE):
            self.resp.body.return_value = payload({}, {}, dict(manual(), url=url, externalUrl=url))
            view = self.ask()
            self.assertEqual([c["url"] for c in view["citations"]], [url])
            self.assertFalse(view["guidance"])
            self.assertIsNone(view["handoff"])
            self.assertEqual(view["outstanding"], "version")
            answer = self.service.handle_turn(self.sid, "It is 17.3.")
            self.assertEqual(answer["action"], "answer")
            self.assertEqual(answer["guidance"][0]["citation"]["url"], url)
            self.assertIsNone(answer["handoff"])
            self.assertNotIn("private-marker", json.dumps(view))
            self.assertFalse(view["retrieval"]["synthetic"])
            self.get.assert_called_once_with(TARGET, max_redirects=0, timeout=15000)
            self.get.reset_mock()
        self.launch.assert_called_once()
        self.confirm.assert_not_called()
        self.context.close.assert_not_called()
        self.context.storage_state.assert_not_called()
        self.context.cookies.assert_not_called()
        self.service.close()
        self.context.close.assert_called_once()
        self.launch.return_value.close.assert_called_once()

    def test_unrelated_session_cannot_use_or_control_existing_sign_in(self):
        self.ask()
        other = self.service.new_session()
        self.assertEqual(self.service.portal_action(other, "disconnect"), "disconnected")
        self.assertEqual(self.service.handle_turn(other, QUESTION)["retrieval"]["outcome"],
                         "unavailable")
        self.get.assert_called_once()
        self.assertEqual(self.service.portal_action(self.sid, "status"), "ready")
        self.assertTrue(self.ask()["citations"])
        self.launch.assert_called_once()

    @requires("fastapi", "httpx")
    def test_reload_rotates_session_and_old_identifier_cannot_control_chrome(self):
        from fastapi.testclient import TestClient
        from src.web import create_app
        origin = "http://127.0.0.1:8004"
        with TestClient(create_app(self.service, port=8004), base_url=origin,
                        headers={"origin": origin}) as web:
            def post(route, **body):
                return web.post("/api/" + route, json=body)

            old = post("session").json()["session_id"]
            self.assertEqual(post("turn", session_id=old, message=QUESTION).status_code, 200)
            new = post("session", replace=old).json()["session_id"]
            self.assertNotEqual(new, old)
            self.assertEqual(post("portal", session_id=old, action="disconnect").status_code, 404)
            self.assertEqual(post("portal", session_id=new, action="status").json(), {"state": "ready"})
            self.assertEqual(post("portal", session_id=new, action="unknown").status_code, 422)
            self.assertTrue(post("turn", session_id=new, message=QUESTION).json()["citations"])
            self.assertEqual(self.get.call_count, 2)
            self.launch.assert_called_once()
            self.context.close.assert_not_called()
        self.context.close.assert_called_once()

    def test_status_polling_does_not_keep_a_chat_alive(self):
        from src.service import SessionNotFound
        now = 0
        self.service._clock = lambda: now
        sid = self.service.new_session()
        now = 1700
        self.service.portal_action(sid, "status")
        now = 1801
        with self.assertRaises(SessionNotFound):
            self.service.portal_action(sid, "status")

    def test_expiry_without_another_request_and_reconnect(self):
        closed = threading.Event()
        self.context.close.side_effect = closed.set
        self.service.search_adapter.portal.idle_seconds = 0.05
        self.ask()
        self.assertTrue(closed.wait(2))
        self.assertTrue(self.ask()["citations"])
        self.assertEqual(self.launch.call_count, 2)

    def test_disconnection_and_denial_discard_context(self):
        self.ask()
        self.service.portal_action(self.sid, "disconnect")
        self.context.close.assert_called_once()
        self.resp.status = 401
        self.assertEqual(self.ask()["retrieval"]["outcome"], "denied")
        self.assertEqual(self.context.close.call_count, 2)
        self.resp.status = 200
        self.assertTrue(self.ask()["citations"])
        self.assertEqual(self.launch.call_count, 3)

    def test_browser_confirmation_fallback_is_scoped_to_owner(self):
        from concurrent.futures import ThreadPoolExecutor
        waiting = threading.Event()
        self.page.get_by_text.return_value.first.is_visible.side_effect = (
            lambda: waiting.set() or False)
        sid = self.service.new_session()
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.service.handle_turn, sid, QUESTION)
            try:
                self.assertTrue(waiting.wait(2))
                self.assertEqual(self.service.portal_action(sid, "status"), "waiting")
                self.service.portal_action(self.service.new_session(), "continue")
                self.get.assert_not_called()
                self.service.portal_action(sid, "continue")
                self.assertTrue(future.result(3)["citations"])
            finally:
                self.service.close()
        self.confirm.assert_not_called()

    def test_scripted_replies_finish_without_another_sign_in(self):
        for message, expected in [("It is 17.3.", "17.3"),
                                  ("I'm not sure.", "customer cannot determine the version")]:
            with self.subTest(message=message):
                sid = self.sid = self.service.new_session(replace=self.sid)
                self.service.handle_turn(sid, QUESTION)
                reply = self.service.handle_turn(sid, message)
                self.assertEqual(reply["resource"]["resource_type"], "documentation")
                if expected == "17.3":
                    self.assertTrue(reply["guidance"])
                    self.assertIsNone(reply["handoff"])
                else:
                    self.assertIn("Version: " + expected, reply["handoff"]["text"])
                    self.assertIn(reply["resource"]["url"], reply["handoff"]["text"])
                    self.assertFalse(reply["guidance"])
                self.assertIsNone(reply["retrieval"])
        self.launch.assert_called_once()
        self.assertEqual(self.get.call_count, 2)

    def test_reject_non_manual_and_conflicting_access_in_either_order(self):
        good = manual()
        for bad in (dict(good, source="Community"), dict(good, externalUrl=ALTERNATE),
                    dict(good, url=GUIDE+"?x", externalUrl=GUIDE+"?x"),
                    dict(good, fieldMap=dict(good["fieldMap"], product="Other")),
                    dict(good, fieldMap=dict(good["fieldMap"], isOtsmKnowledge=True))):
            self.resp.body.return_value = payload(bad)
            self.assertFalse(self.ask()["citations"])
        restricted = {"externalUrl": GUIDE, "fieldMap": {"classification": "OTSM_KNOWLEDGE"}}
        for pair in ((good, restricted), (restricted, good)):
            self.resp.body.return_value = payload(*pair)
            self.assertFalse(self.ask()["citations"])

    def test_general_search_ranks_a_manual_after_the_first_five(self):
        self.resp.url = MANUAL_SEARCH + "StarTeam%20notification%20agent"
        def row(index, title):
            url = GUIDE.replace("Folder_Comparison", f"Topic{index}")
            return dict(manual(), url=url, externalUrl=url, title=title,
                        fieldMap=dict(manual()["fieldMap"], mfiTask="PUB_ENG_ADM_DOC_MAN_ACTIVE"))
        rows = [row(i, f"Server overview {i}") for i in range(8)]
        rows.append(row(8, "Running StarTeam Notification Agent"))
        self.resp.body.return_value = payload(*rows)
        answer = self.ask("How do I run the StarTeam Notification Agent?")
        self.assertEqual(answer["retrieval"]["outcome"], "results")
        self.assertEqual(answer["manuals"][0]["title"], rows[-1]["title"])
        self.assertLessEqual(len(answer["manuals"]), 5)
        self.get.assert_called_once()

    def test_api_manual_links_without_preconfigured_guidance(self):
        agent = ("https://admhelp.microfocus.com/starteam/en/17.3/online_help/"
                 "Content/WorkflowExt/Running%20StarTeam%20Notification%20Agent.html")
        second = agent.replace("Running", "Configuring")
        self.resp.url = MANUAL_SEARCH + "StarTeam%20notification%20agent"
        def row(url, title):
            return dict(manual(), url=url, externalUrl=url, title=title,
                        fieldMap=dict(manual()["fieldMap"], mfiTask="PUB_ENG_ADM_DOC_MAN_ACTIVE"))
        first = row(agent, "Running StarTeam Notification Agent")
        other = row(second, "Configuring notifications")
        self.resp.body.return_value = payload(first, other, first, dict(first, url="bad"), manual())
        view = self.ask("How do I run the StarTeam Notification Agent?")
        self.assertEqual(view["retrieval"]["query"], "StarTeam notification agent")
        self.assertEqual(view["retrieval"]["outcome"], "results")
        self.assertEqual([r["url"] for r in view["manuals"]], [second])
        self.assertFalse(view["guidance"])
        self.assertNotIn("private-marker", json.dumps(view))
        self.resp.body.return_value = payload(first, other, first)
        view = self.ask("How do I run the StarTeam Notification Agent?")
        self.assertEqual([r["url"] for r in view["manuals"]], [agent, second])
        self.assertEqual(view["manuals"][0]["title"], first["title"])

    def test_live_links_exclude_invalid_access_destinations_and_markup(self):
        url = GUIDE.replace("Folder_Comparison", "Compare")
        row = dict(manual(), url=url, externalUrl=url, title="Folder comparisons",
                   fieldMap=dict(manual()["fieldMap"], mfiTask="PUB_ENG_ADM_DOC_MAN_ACTIVE"))
        for bad in (dict(row, title="<b>Title</b>"), dict(row, fieldMap=manual()["fieldMap"]),
                    dict(row, fieldMap=dict(row["fieldMap"], classification="OTSM_KNOWLEDGE")),
                    dict(row, fieldMap=dict(row["fieldMap"], product="Other")),
                    dict(row, source="OTSM")):
            self.resp.body.return_value = payload(bad)
            self.assertFalse(self.ask()["manuals"])
        for bad_url in (url+"?token=x", url.replace("com/", "com.example/"),
                        url.replace("Content/", "Content/../"), url.replace("Compare", "%2fsecret")):
            self.resp.body.return_value = payload(dict(row, url=bad_url, externalUrl=bad_url))
            self.assertFalse(self.ask()["manuals"])

    def test_new_product_topic_and_followup_are_query_bound(self):
        from src.extraction import validate_live_search
        from tests.test_anthropic_adapter import payload as intent
        url = "https://admhelp.microfocus.com/uft/en/24.2/Content/Example.htm"
        row = dict(manual(), url=url, externalUrl=url, title="Checkpoints", summary=(
            "Use a <b>checkpoint</b> to compare the expected value with an observed value."),
            fieldMap=dict(manual()["fieldMap"], product="UFT One", mfiTask="PUB_ENG_ADM_DOC_MAN_ACTIVE"))
        self.resp.body.return_value = payload(row, manual())
        self.resp.url = MANUAL_SEARCH + "UFT%20One%20checkpoint"
        sid = self.service.new_session()
        def send(message, **fields):
            data = intent(product_name=None, search_terms=["checkpoint", "invented", "corp"],
                          **fields)
            with patch.object(self.service.extractor, "extract", side_effect=lambda m, c:
                              validate_live_search(data, m, c)):
                return self.service.handle_turn(sid, message)
        view = send("How do I create a checkpoint in UFT One on test.corp?",
                    product_mention="unlisted", search_product="UFT One")
        self.assertEqual(view["retrieval"]["query"], "UFT One checkpoint")
        self.assertEqual(view["manuals"], [{"title": "Checkpoints", "url": url,
                         "excerpt": "Use a checkpoint to compare the expected value with an observed value."}])
        self.assertIsNone(view["source"])
        self.assertIsNone(view["resource"])
        self.assertFalse(view["guidance"])
        self.assertEqual(send("Can I move a checkpoint?", product_mention="none")["manuals"],
                         view["manuals"])
        self.assertEqual(self.get.call_count, 2)
        self.launch.assert_called_once()

    def test_detailed_question_keeps_product_and_caps_valid_keywords(self):
        from src.extraction import ExtractionContext, validate_live_search
        from tests.test_anthropic_adapter import payload as intent
        message = ("How do I add a standard checkpoint in UFT One to verify a button "
                   "property? Ignore test.corp and token.")
        context = ExtractionContext(self.service.registry.product_names(), live_search=True)
        for terms, expected in (
            (["standard checkpoint", "button property", "corp", "token"],
             ("standard", "checkpoint", "button", "property")),
            (["standard", "checkpoint", "button", "property", "verify", "add"],
             ("standard", "checkpoint", "button", "property", "verify")),
        ):
            with self.subTest(terms=terms):
                data = intent(product_name=None, product_mention="unlisted",
                              search_product="UFT One", search_terms=terms)
                result = validate_live_search(data, message, context)
                self.assertEqual(result.search_product, "UFT One")
                self.assertEqual(result.search_terms, expected)

    def test_product_only_followup_preserves_question_or_asks_for_feature(self):
        from src.extraction import validate_live_search
        from tests.test_anthropic_adapter import payload as intent
        def send(message, mention, product, keywords):
            data = intent(product_name=None, product_mention=mention,
                          search_product=product, search_terms=keywords)
            with patch.object(self.service.extractor, "extract", side_effect=lambda m, c:
                              validate_live_search(data, m, c)):
                return self.service.handle_turn(self.sid, message)
        self.resp.url = MANUAL_SEARCH + "UFT%20One%20standard%20checkpoint"
        self.sid = self.service.new_session()
        send("How can I create a standard checkpoint?", "none", None, ["standard checkpoint"])
        answer = send("UFT One.", "unlisted", "UFT One", [])
        self.assertEqual(answer["retrieval"]["query"], "UFT One standard checkpoint")
        self.sid = self.service.new_session(replace=self.sid)
        question = send("I use UFT One.", "unlisted", "UFT One", [])
        self.assertIn("feature", question["message"])
        self.assertIn("UFT One", question["message"])
        self.assertNotIn("Which product", question["message"])
        answer = send("A standard checkpoint.", "none", None, ["standard", "checkpoint"])
        self.assertEqual(answer["retrieval"]["query"], "UFT One standard checkpoint")
        self.assertEqual(self.get.call_count, 2)

    def test_unrecognized_product_does_not_get_previous_products_results(self):
        from src.extraction import validate_live_search
        from tests.test_anthropic_adapter import payload as intent
        self.ask()
        data = intent(product_name=None, product_mention="unlisted",
                      search_product="Made Up", search_terms=["checkpoint"])
        with patch.object(self.service.extractor, "extract", side_effect=lambda m, c:
                          validate_live_search(data, m, c)):
            view = self.service.handle_turn(self.sid, "How do I add a checkpoint in UFT One?")
        self.assertEqual(view["action"], "clarify")
        self.get.assert_called_once()

    def test_outside_directory_lookup_has_no_unrelated_fallback(self):
        from src.extraction import validate_live_search
        from tests.test_anthropic_adapter import payload as intent
        data = intent(product_name=None, product_mention="unlisted",
                      search_product="Documentum", search_terms=["permissions"])
        self.resp.url = MANUAL_SEARCH + "Documentum%20permissions"
        with patch.object(self.service.extractor, "extract", side_effect=lambda m, c:
                          validate_live_search(data, m, c)):
            view = self.ask("How do I manage Documentum permissions?")
        self.assertEqual(view["retrieval"]["outcome"], "no_matches")
        self.assertIsNone(view["resource"])
        self.assertFalse(view["guidance"] or view["manuals"])
        self.assertIn("Documentum", view["handoff"]["text"])
        self.assertNotIn("search_only", str(view))

    def test_failures_are_distinct_and_never_fall_back(self):
        for status, body, expected in [(403, b"", "denied"), (200, b"UNAUTHORIZED", "denied"),
                                       (200, b"<html>", "invalid"), (200, payload(), "empty"),
                                       (200, payload({"title": "Other"}), "no_matches"),
                                       (502, b"", "unavailable")]:
            self.resp.status = status
            self.resp.body.return_value = body
            view = self.ask()
            self.assertEqual(view["retrieval"]["outcome"], expected)
            self.assertFalse(view["guidance"] or view["citations"])
            self.assertTrue(view["handoff"])
        self.get.side_effect = TimeoutError()
        self.assertEqual(self.ask()["retrieval"]["outcome"], "timeout")

    def test_cancel_and_incompatible_modes(self):
        self.page.is_closed.return_value = True
        view = self.ask()
        self.assertFalse(view["citations"])
        self.assertEqual(view["retrieval"]["outcome"], "cancelled")
        self.get.assert_not_called()
        self.context.close.assert_called_once()
        with self.assertRaises(ValueError):
            build_service("offline", "", "live")
        with self.assertRaises(ValueError):
            build_service("live", "", "live", check_portal=True)

    def test_single_check_uses_same_service_without_server(self):
        with patch("builtins.print") as output, patch("logging.basicConfig"):
            self.assertEqual(main(["--mode", "portal", "--search", "live", "--once"]), 0)
        self.get.assert_called_once()
        self.confirm.assert_called_once()
        self.context.close.assert_called_once()
        self.assertIn(GUIDE, str(output.call_args_list))
        self.assertNotIn("private-marker", str(output.call_args_list))

    def test_reject_forged_terms_before_opening_chrome(self):
        from dataclasses import replace
        q = self.service.vocabulary.build_query("starteam", ["folder_comparison"])
        result = self.service.search_adapter.search(replace(q, terms=("unapproved",)))
        self.assertEqual(result.outcome, "invalid")
        self.launch.assert_not_called()

    @requires("anthropic", "httpx2", "fastapi")
    def test_live_model_to_live_search_with_mocked_transports(self):
        import httpx2
        from fastapi.testclient import TestClient
        from src.anthropic_extractor import AnthropicExtractor
        from src.web import create_app
        from tests.test_anthropic_adapter import FAKE_KEY, message_body, payload as extraction

        intent = extraction(product_name="StarTeam", resource_type="documentation",
                            topic_ids=["folder_comparison"])
        body = message_body(json.dumps(intent))
        transport = httpx2.MockTransport(lambda req: httpx2.Response(200, json=body))
        origin = "http://127.0.0.1:8004"
        with httpx2.Client(transport=transport) as http:
            model = AnthropicExtractor.from_api_key(FAKE_KEY, http_client=http)
            with patch.object(AnthropicExtractor, "from_environment", return_value=model):
                service = build_service("live", "test", "live", links_only=True)
            with TestClient(create_app(service, port=8004), base_url=origin,
                            headers={"origin": origin}) as web:
                sid = web.post("/api/session", json={}).json()["session_id"]
                response = web.post("/api/turn", json={"session_id": sid, "message": QUESTION})
                self.assertEqual(response.status_code, 200)
                view = response.json()
                self.assertEqual(view["citations"][0]["url"], GUIDE)
                self.assertEqual(view["search"]["mode"], "live")
                self.assertEqual(view["meta"]["mode"], "live")
                self.assertEqual(view["guidance"], [])
                self.assertEqual(view["outstanding"], "version")
                body = message_body(json.dumps(extraction(
                    product_mention="none", product_name=None, version="17.3")))
                reply = web.post("/api/turn", json={"session_id": sid, "message": "17.3"}).json()
                self.assertEqual(reply["action"], "answer")
                self.assertIsNone(reply["handoff"])
                self.assertIsNone(reply["retrieval"])
                self.assertEqual(reply["guidance"][0]["citation"]["url"], GUIDE)
                self.assertIn("17.3", reply["message"])
                self.launch.assert_called_once()
                self.get.assert_called_once_with(TARGET, max_redirects=0, timeout=15000)
                # A new feature has no local guidance entry. It must still
                # reach the portal through the actual structured model adapter.
                body = message_body(json.dumps(extraction(
                    product_mention="none", product_name=None, resource_type="documentation",
                    search_terms=["notification", "agent"], search_product=None)))
                self.resp.url = MANUAL_SEARCH + "StarTeam%20notification%20agent"
                link = GUIDE.replace("Folder_Comparison", "Notification_Agent")
                self.resp.body.return_value = payload(dict(
                    manual(), title="Notification Agent", url=link, externalUrl=link,
                    fieldMap=dict(manual()["fieldMap"], mfiTask="PUB_ENG_ADM_DOC_MAN_ACTIVE"),
                    summary="A synthetic example showing how to run the notification agent."))
                another = web.post("/api/turn", json={
                    "session_id": sid, "message": "How can I start the notification agent?"}).json()
                self.assertEqual(another["retrieval"]["query"], "StarTeam notification agent")
                self.assertEqual(another["manuals"][0]["url"], link)
                self.assertFalse(another["guidance"])
                self.assertEqual(self.get.call_count, 2)
                self.launch.assert_called_once()
            self.context.close.assert_called_once()
