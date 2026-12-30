import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import httpx
from fastapi.testclient import TestClient
from portfolio import core, support, shelf, connectors
from portfolio.app import app

NOTES = "SKU: PACK-001\nName: Everyday backpack\nName_fr: Sac à dos quotidien\nColor: black\nMaterial: nylon\nDimensions: 40 x 28 x 15 cm"


class Workflows(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = core.DB
        core.DB = Path(self.tmp.name) / "test.sqlite3"
        core.init()
        self.client = TestClient(app)
        self.a = {"Authorization": "Bearer demo-acme"}
        self.n = {"Authorization": "Bearer demo-north"}
        self.env = patch.dict(os.environ, {"INTEGRATIONS_MODE": "demo"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        core.DB = self.old
        self.tmp.cleanup()

    def make_support(self):
        return self.client.post(
            "/api/support",
            headers=self.a,
            json={"text": "VPN inaccessible", "language": "fr"},
        ).json()

    def test_auth_required(self):
        self.assertEqual(self.client.get("/api/proposals").status_code, 401)

    def test_tenant_cannot_read_other_proposal(self):
        x = self.make_support()
        self.assertEqual(
            self.client.get("/api/proposals/" + x["id"], headers=self.n).status_code,
            404,
        )

    def test_tenant_cannot_approve_other_proposal(self):
        x = self.make_support()
        self.assertEqual(
            self.client.post(
                "/api/proposals/" + x["id"] + "/approve", headers=self.n
            ).status_code,
            404,
        )

    def test_retrieval_excludes_other_customer(self):
        docs = support.search("north", "VPN")
        self.assertTrue(docs)
        self.assertTrue(all(x["tenant"] == "north" for x in docs))

    def test_outage_overrides_obsolete_runbook(self):
        x = support.draft("acme", "VPN down", "en")
        self.assertEqual(x["route"], "network")
        self.assertIn("outage", x["reply"])
        self.assertNotIn("acme-vpn-old", [d["id"] for d in x["sources"]])

    def test_unknown_issue_escalates(self):
        x = support.draft("acme", "printer paper jam", "en")
        self.assertIn("technician", x["reply"])
        self.assertEqual(x["sources"], [])

    def test_no_send_without_approval(self):
        x = self.make_support()
        self.assertEqual(
            self.client.post(
                "/api/proposals/" + x["id"] + "/send", headers=self.a
            ).status_code,
            409,
        )

    def test_send_twice_only_calls_connector_once(self):
        x = self.make_support()
        core.approve("acme", x["id"])
        calls = []

        def remote(p, pid):
            calls.append(pid)
            return "REMOTE-1"

        self.assertEqual(core.send("acme", x["id"], remote)["remote_id"], "REMOTE-1")
        core.send("acme", x["id"], remote)
        self.assertEqual(len(calls), 1)

    def test_concurrent_send_single_claim(self):
        import threading

        x = self.make_support()
        core.approve("acme", x["id"])
        started = threading.Event()
        release = threading.Event()
        calls = []

        def remote(p, pid):
            calls.append(pid)
            started.set()
            release.wait(3)
            return "REMOTE-1"

        with ThreadPoolExecutor() as pool:
            first = pool.submit(core.send, "acme", x["id"], remote)
            self.assertTrue(started.wait(2))
            with self.assertRaises(Exception):
                core.send("acme", x["id"], remote)
            release.set()
            self.assertEqual(first.result()["state"], "sent")
        self.assertEqual(len(calls), 1)

    def test_timeout_blocks_retry_and_allows_reconcile(self):
        x = self.make_support()
        core.approve("acme", x["id"])

        def fail(p, pid):
            raise TimeoutError("remote might have succeeded")

        with self.assertRaises(Exception):
            core.send("acme", x["id"], fail)
        self.assertEqual(core.get("acme", x["id"])["state"], "uncertain")
        with self.assertRaises(Exception):
            core.send("acme", x["id"], lambda p, i: "BAD")
        r = self.client.post(
            "/api/proposals/" + x["id"] + "/reconcile",
            headers=self.a,
            json={"remote_id": "VERIFIED-1"},
        )
        self.assertEqual(r.json()["remote_id"], "VERIFIED-1")

    def test_shelf_conflict_blocks_approval(self):
        x = self.client.post(
            "/api/shelf", headers=self.a, json={"notes": NOTES, "demo_color": "blue"}
        ).json()
        self.assertTrue(x["payload"]["blockers"])
        self.assertEqual(
            self.client.post(
                "/api/proposals/" + x["id"] + "/approve", headers=self.a
            ).status_code,
            409,
        )

    def test_missing_fields_block_review(self):
        p = shelf.prepare("SKU: A-1", [], "blue")
        self.assertGreaterEqual(len(p["blockers"]), 4)
        with self.assertRaises(ValueError):
            shelf.resolve(p, {"sku": "A-1"}, "confirmed")

    def test_corrected_product_has_bilingual_copy(self):
        p = shelf.prepare(NOTES, [], "blue")
        facts = {**p["facts"], "color": "blue"}
        result = shelf.resolve(p, facts, "Confirmed blue from physical sample")
        self.assertEqual(result["blockers"], [])
        self.assertIn("bleu", result["copy"]["title_fr"])
        self.assertIn("blue", result["copy"]["title_en"])

    def test_review_resets_prior_approval(self):
        x = self.client.post(
            "/api/shelf", headers=self.a, json={"notes": NOTES, "demo_color": "black"}
        ).json()
        path = "/api/proposals/" + x["id"]
        body = {"facts": x["payload"]["facts"], "reason": "Verified physical sample"}
        self.client.post(path + "/review", headers=self.a, json=body)
        self.client.post(path + "/approve", headers=self.a)
        r = self.client.post(path + "/review", headers=self.a, json=body)
        self.assertEqual(r.json()["approved"], 0)

    def test_invalid_image_rejected(self):
        r = self.client.post(
            "/api/shelf",
            headers=self.a,
            json={"notes": NOTES, "images": ["data:image/png;base64,aGVsbG8="]},
        )
        self.assertEqual(r.status_code, 422)

    def test_remote_image_urls_not_fetched(self):
        r = self.client.post(
            "/api/shelf",
            headers=self.a,
            json={"notes": NOTES, "images": ["http://localhost/private"]},
        )
        self.assertEqual(r.status_code, 422)

    def test_audit_is_tenant_scoped(self):
        self.make_support()
        self.assertEqual(self.client.get("/api/audit", headers=self.n).json(), [])
        self.assertTrue(self.client.get("/api/audit", headers=self.a).json())

    def test_demo_shelf_complete_flow(self):
        x = self.client.post(
            "/api/shelf", headers=self.a, json={"notes": NOTES, "demo_color": "blue"}
        ).json()
        path = "/api/proposals/" + x["id"]
        facts = {**x["payload"]["facts"], "color": "blue"}
        self.client.post(
            path + "/review",
            headers=self.a,
            json={"facts": facts, "reason": "Verified blue from physical sample"},
        )
        self.assertEqual(
            self.client.post(path + "/approve", headers=self.a).status_code, 200
        )
        r = self.client.post(path + "/send", headers=self.a)
        self.assertEqual(r.json()["state"], "sent")
        self.assertTrue(r.json()["remote_id"].startswith("LOCAL-SHOPIFY-"))

    def test_live_jira_payload_contract(self):
        captured = []

        def handler(request):
            captured.append(json.loads(request.content))
            return httpx.Response(201, json={"key": "TEST-1"})

        original = httpx.Client
        with patch.dict(
            os.environ,
            {
                "INTEGRATIONS_MODE": "live",
                "JIRA_BASE_URL": "https://example.atlassian.net",
                "JIRA_EMAIL": "a@example.test",
                "JIRA_API_TOKEN": "test",
                "JIRA_PROJECT_KEY": "TEST",
            },
        ), patch(
            "portfolio.connectors.httpx.Client",
            side_effect=lambda **kw: original(
                transport=httpx.MockTransport(handler), **kw
            ),
        ):
            result = connectors.jira(support.draft("acme", "VPN down", "en"), "id-1")
        self.assertEqual(result, "TEST-1")
        self.assertEqual(captured[0]["fields"]["description"]["type"], "doc")

    def test_live_model_output_validation(self):
        from portfolio import llm

        def handler(request):
            b = json.loads(request.content)
            self.assertTrue(b["text"]["format"]["strict"])
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {
                            "content": [
                                {
                                    "type": "output_text",
                                    "text": '{"reply":"Test response"}',
                                }
                            ]
                        }
                    ],
                },
            )

        original = httpx.Client
        with patch.dict(
            os.environ, {"OPENAI_API_KEY": "test", "OPENAI_MODEL": "test"}
        ), patch(
            "portfolio.llm.httpx.Client",
            side_effect=lambda **kw: original(
                transport=httpx.MockTransport(handler), **kw
            ),
        ):
            result = llm.generate(llm.Reply, "Use evidence", [])
        self.assertEqual(result.reply, "Test response")

    def test_live_shopify_draft_contract(self):
        seen = []

        def handler(request):
            body = json.loads(request.content)
            seen.append(body)
            if "query Find" in body["query"]:
                return httpx.Response(200, json={"data": {"products": {"nodes": []}}})
            product = body["variables"]["product"]
            self.assertEqual(product["status"], "DRAFT")
            self.assertEqual(
                json.loads(product["metafields"][0]["value"])["title"],
                "Sac à dos quotidien — bleu",
            )
            return httpx.Response(
                200,
                json={
                    "data": {
                        "productCreate": {
                            "product": {"id": "gid://shopify/Product/123"},
                            "userErrors": [],
                        }
                    }
                },
            )

        p = shelf.prepare(NOTES, [], "blue")
        p = shelf.resolve(p, {**p["facts"], "color": "blue"}, "Physical sample checked")
        original = httpx.Client
        with patch.dict(
            os.environ,
            {
                "INTEGRATIONS_MODE": "live",
                "SHOPIFY_SHOP": "test.myshopify.com",
                "SHOPIFY_ACCESS_TOKEN": "test",
            },
        ), patch(
            "portfolio.connectors.httpx.Client",
            side_effect=lambda **kw: original(
                transport=httpx.MockTransport(handler), **kw
            ),
        ):
            remote = connectors.shopify(p, "operation1")
        self.assertEqual(remote, "gid://shopify/Product/123")
        self.assertEqual(len(seen), 2)

    def test_invalid_model_json_fails_closed(self):
        from portfolio import llm

        original = httpx.Client

        def handler(request):
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {
                            "content": [
                                {"type": "output_text", "text": '{"unexpected":true}'}
                            ]
                        }
                    ],
                },
            )

        with patch.dict(
            os.environ, {"OPENAI_API_KEY": "test", "OPENAI_MODEL": "test"}
        ), patch(
            "portfolio.llm.httpx.Client",
            side_effect=lambda **kw: original(
                transport=httpx.MockTransport(handler), **kw
            ),
        ):
            with self.assertRaises(Exception):
                llm.generate(llm.Reply, "Use evidence", [])

    def test_support_edit_resets_approval(self):
        x = self.make_support()
        core.approve("acme", x["id"])
        r = self.client.post(
            "/api/proposals/" + x["id"] + "/support-review",
            headers=self.a,
            json={
                "reply": "A technician will contact you.",
                "reason": "Clarified next step",
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["approved"], 0)
        self.assertEqual(r.json()["payload"]["reply"], "A technician will contact you.")

    def test_delivered_support_cannot_be_edited(self):
        x = self.make_support()
        core.approve("acme", x["id"])
        core.send("acme", x["id"], lambda p, i: "JIRA-1")
        r = self.client.post(
            "/api/proposals/" + x["id"] + "/support-review",
            headers=self.a,
            json={"reply": "Changed reply", "reason": "Try editing delivered record"},
        )
        self.assertEqual(r.status_code, 409)

    def test_mcp_shared_search_excludes_obsolete_docs(self):
        self.assertNotIn(
            "acme-vpn-old",
            [d["id"] for d in support.search("acme", "VPN restart client")],
        )

    def test_unicode_invalid_token_denied(self):
        with self.assertRaises(Exception) as result:
            core.tenant("Bearer é")
        self.assertEqual(result.exception.status_code, 401)

    def test_shopify_updates_only_matching_draft(self):
        seen = []

        def handler(request):
            body = json.loads(request.content)
            seen.append(body)
            if "query Find" in body["query"]:
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "products": {
                                "nodes": [
                                    {
                                        "id": "gid://shopify/Product/9",
                                        "status": "DRAFT",
                                        "tags": ["shelfsync", "PACK-001", "prior-tag"],
                                    }
                                ]
                            }
                        }
                    },
                )
            self.assertIn("productUpdate", body["query"])
            self.assertEqual(
                body["variables"]["product"]["id"], "gid://shopify/Product/9"
            )
            self.assertIn("prior-tag", body["variables"]["product"]["tags"])
            return httpx.Response(
                200,
                json={
                    "data": {
                        "productUpdate": {
                            "product": {"id": "gid://shopify/Product/9"},
                            "userErrors": [],
                        }
                    }
                },
            )

        p = shelf.prepare(NOTES, [], "blue")
        p = shelf.resolve(p, {**p["facts"], "color": "blue"}, "Checked physical sample")
        original = httpx.Client
        with patch.dict(
            os.environ,
            {
                "INTEGRATIONS_MODE": "live",
                "SHOPIFY_SHOP": "test.myshopify.com",
                "SHOPIFY_ACCESS_TOKEN": "test",
            },
        ), patch(
            "portfolio.connectors.httpx.Client",
            side_effect=lambda **kw: original(
                transport=httpx.MockTransport(handler), **kw
            ),
        ):
            self.assertEqual(
                connectors.shopify(p, "new-operation"), "gid://shopify/Product/9"
            )
        self.assertEqual(len(seen), 2)

    def test_shopify_refuses_active_product(self):
        def handler(request):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "products": {
                            "nodes": [
                                {
                                    "id": "9",
                                    "status": "ACTIVE",
                                    "tags": ["shelfsync", "PACK-001"],
                                }
                            ]
                        }
                    }
                },
            )

        p = shelf.prepare(NOTES, [], "blue")
        p = shelf.resolve(p, {**p["facts"], "color": "blue"}, "Checked physical sample")
        original = httpx.Client
        with patch.dict(
            os.environ,
            {
                "INTEGRATIONS_MODE": "live",
                "SHOPIFY_SHOP": "test.myshopify.com",
                "SHOPIFY_ACCESS_TOKEN": "test",
            },
        ), patch(
            "portfolio.connectors.httpx.Client",
            side_effect=lambda **kw: original(
                transport=httpx.MockTransport(handler), **kw
            ),
        ):
            with self.assertRaises(ValueError):
                connectors.shopify(p, "op")

    def test_shopify_image_staging_keeps_token_private(self):
        import base64

        upload_seen = []

        def handler(request):
            if request.url.host == "storage.googleapis.com":
                self.assertNotIn("X-Shopify-Access-Token", request.headers)
                upload_seen.append(True)
                return httpx.Response(201)
            body = json.loads(request.content)
            if "query Find" in body["query"]:
                return httpx.Response(200, json={"data": {"products": {"nodes": []}}})
            if "mutation Stage" in body["query"]:
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "stagedUploadsCreate": {
                                "stagedTargets": [
                                    {
                                        "url": "https://storage.googleapis.com/test",
                                        "resourceUrl": "https://cdn.shopify.com/test.png",
                                        "parameters": [
                                            {"name": "key", "value": "upload-key"}
                                        ],
                                    }
                                ],
                                "userErrors": [],
                            }
                        }
                    },
                )
            self.assertEqual(
                body["variables"]["media"][0]["originalSource"],
                "https://cdn.shopify.com/test.png",
            )
            return httpx.Response(
                200,
                json={
                    "data": {
                        "productCreate": {"product": {"id": "9"}, "userErrors": []}
                    }
                },
            )

        p = shelf.prepare(NOTES, [], "blue")
        p = shelf.resolve(p, {**p["facts"], "color": "blue"}, "Checked physical sample")
        p["images"] = [
            "data:image/png;base64," + base64.b64encode(b"test-image-bytes").decode()
        ]
        original = httpx.Client
        with patch.dict(
            os.environ,
            {
                "INTEGRATIONS_MODE": "live",
                "SHOPIFY_SHOP": "test.myshopify.com",
                "SHOPIFY_ACCESS_TOKEN": "PRIVATE-TOKEN",
            },
        ), patch(
            "portfolio.connectors.httpx.Client",
            side_effect=lambda **kw: original(
                transport=httpx.MockTransport(handler), **kw
            ),
        ):
            self.assertEqual(connectors.shopify(p, "op"), "9")
        self.assertEqual(upload_seen, [True])

    def test_browser_assets_served(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        js = self.client.get("/ui.js")
        self.assertEqual(js.status_code, 200)
        self.assertIn("application/javascript", js.headers["content-type"])
        self.assertIn("support-review", js.text)


if __name__ == "__main__":
    unittest.main()
