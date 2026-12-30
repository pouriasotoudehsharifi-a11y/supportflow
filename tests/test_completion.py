"""Regression tests for the completed local workflows and standalone app profiles."""

import base64
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from PIL import Image
from portfolio import core, domain, support, shelf, vision
from portfolio.app import app, create_app

NOTES = "SKU: BAG-1\nName: Bag\nName_fr: Sac\nColor: black\nMaterial: cotton\nDimensions: 20 x 30 cm"


def image_uri(color):
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), color).save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


class Completion(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old = core.DB
        core.DB = Path(self.temp.name) / "db.sqlite3"
        core.init()
        self.client = TestClient(app)
        self.a = {"Authorization": "Bearer demo-acme"}
        self.n = {"Authorization": "Bearer demo-north"}
        self.env = patch.dict(
            os.environ,
            {
                "INTEGRATIONS_MODE": "demo",
                "TENANT_KEYS": '{"demo-acme":"acme","demo-north":"north"}',
            },
        )
        self.env.start()

    def tearDown(self):
        self.env.stop()
        core.DB = self.old
        self.temp.cleanup()

    def support(self):
        return self.client.post(
            "/api/support", headers=self.a, json={"text": "VPN down", "language": "en"}
        ).json()

    def shelf(self):
        x = self.client.post(
            "/api/shelf",
            headers=self.a,
            json={"notes": NOTES, "images": [image_uri((30, 80, 200))]},
        ).json()
        facts = {**x["payload"]["facts"], "color": "blue"}
        return self.client.post(
            "/api/proposals/" + x["id"] + "/review",
            headers=self.a,
            json={"facts": facts, "reason": "Checked image against supplier"},
        ).json()

    def deliver(self, x):
        path = "/api/proposals/" + x["id"]
        self.client.post(path + "/approve", headers=self.a)
        return self.client.post(path + "/send", headers=self.a).json()

    def test_actual_local_ticket_saved(self):
        x = self.deliver(self.support())
        rows = self.client.get("/api/records/support", headers=self.a).json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], x["remote_id"])
        self.assertIn("outage", rows[0]["payload"]["reply"])

    def test_local_product_upsert_increases_revision(self):
        first = self.deliver(self.shelf())
        second = self.deliver(self.shelf())
        rows = self.client.get("/api/records/shelf", headers=self.a).json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["revision"], 2)
        self.assertEqual(first["remote_id"], second["remote_id"])

    def test_same_operation_cannot_duplicate_local_record(self):
        x = self.deliver(self.support())
        again = self.client.post(
            "/api/proposals/" + x["id"] + "/send", headers=self.a
        ).json()
        self.assertEqual(x["remote_id"], again["remote_id"])
        self.assertEqual(len(domain.records("acme", "support")), 1)

    def test_local_records_are_customer_scoped(self):
        self.deliver(self.support())
        self.deliver(self.shelf())
        self.assertEqual(
            self.client.get("/api/records/support", headers=self.n).json(), []
        )
        self.assertEqual(
            self.client.get("/api/records/shelf", headers=self.n).json(), []
        )

    def test_real_image_analysed_without_llm(self):
        with patch(
            "portfolio.llm.generate",
            side_effect=AssertionError("Must not call live model"),
        ):
            p = shelf.prepare(NOTES, [image_uri((30, 80, 200))])
        self.assertEqual(p["observation"]["color"], "blue")
        self.assertTrue(p["blockers"])
        self.assertEqual(p["engine"], "local-colour-analysis")

    def test_white_image_requires_review(self):
        p = shelf.prepare(NOTES, [image_uri((255, 255, 255))])
        self.assertIsNone(p["observation"]["color"])
        self.assertTrue(p["blockers"])

    def test_live_image_adapter_can_be_selected(self):
        from portfolio.llm import Observation

        with patch(
            "portfolio.llm.generate",
            return_value=Observation(
                color="blue", object_name="bag", evidence="Blue bag visible"
            ),
        ) as model:
            p = shelf.prepare(NOTES, [image_uri((30, 80, 200))], live_vision=True)
        self.assertTrue(model.called)
        self.assertEqual(p["engine"], "live-vision")

    def test_copy_edit_resets_approval(self):
        x = self.shelf()
        path = "/api/proposals/" + x["id"]
        self.client.post(path + "/approve", headers=self.a)
        body = {
            **x["payload"]["copy"],
            "title_fr": "Sac bleu",
            "reason": "Improved French wording",
        }
        r = self.client.post(path + "/copy", headers=self.a, json=body)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["approved"], 0)
        self.assertEqual(r.json()["payload"]["copy"]["title_fr"], "Sac bleu")

    def test_copy_edit_requires_reviewed_facts(self):
        x = self.client.post(
            "/api/shelf", headers=self.a, json={"notes": NOTES, "demo_color": "blue"}
        ).json()
        copy = {
            "title_en": "Bag",
            "title_fr": "Sac",
            "description_en": "Description",
            "description_fr": "Description",
            "reason": "Changes",
        }
        self.assertEqual(
            self.client.post(
                "/api/proposals/" + x["id"] + "/copy", headers=self.a, json=copy
            ).status_code,
            409,
        )

    def test_runbook_persists_and_changes_retrieval(self):
        book = {
            "id": "vpn-new",
            "topic": "vpn",
            "date": "2027-01-01",
            "title": "New VPN guide",
            "text": "VPN: collect the device version and error code; contact network support.",
        }
        self.assertEqual(
            self.client.post("/api/runbooks", headers=self.a, json=book).status_code,
            200,
        )
        core.init()
        result = support.draft("acme", "VPN down", "en")
        self.assertEqual([d["id"] for d in result["sources"]], ["vpn-new"])

    def test_runbook_date_validated(self):
        book = {
            "id": "vpn-new",
            "topic": "vpn",
            "date": "not-a-date",
            "title": "New guide",
            "text": "VPN procedure text",
        }
        self.assertEqual(
            self.client.post("/api/runbooks", headers=self.a, json=book).status_code,
            422,
        )

    def test_customer_cannot_retrieve_other_runbooks(self):
        self.assertTrue(
            all(
                d["tenant"] == "north"
                for d in self.client.get("/api/runbooks", headers=self.n).json()
            )
        )

    def test_status_changes_route(self):
        self.client.post(
            "/api/status",
            headers=self.a,
            json={"service": "vpn", "status": "operational"},
        )
        self.assertEqual(support.draft("acme", "VPN down", "en")["route"], "helpdesk")
        self.assertEqual(domain.statuses("north")["vpn"], "operational")

    def test_export_is_valid_json(self):
        self.deliver(self.shelf())
        r = self.client.get("/api/export/shelf", headers=self.a)
        self.assertIn("attachment", r.headers["content-disposition"])
        self.assertEqual(len(r.json()), 1)

    def test_project_profiles_have_separate_interfaces(self):
        a = TestClient(create_app("support"))
        b = TestClient(create_app("shelf"))
        self.assertIn('data-project="support"', a.get("/").text)
        self.assertIn('data-project="shelf"', b.get("/").text)
        self.assertEqual(a.post("/api/shelf", headers=self.a, json={}).status_code, 404)
        self.assertEqual(
            b.post("/api/support", headers=self.a, json={}).status_code, 404
        )

    def test_live_missing_credentials_does_not_claim_delivery(self):
        x = self.support()
        core.approve("acme", x["id"])
        with patch.dict(
            os.environ, {"INTEGRATIONS_MODE": "live", "JIRA_API_TOKEN": ""}
        ):
            r = self.client.post("/api/proposals/" + x["id"] + "/send", headers=self.a)
        self.assertEqual(r.status_code, 503)
        self.assertEqual(core.get("acme", x["id"])["state"], "pending")

    def test_configuration_never_exposes_secrets(self):
        with patch.dict(
            os.environ,
            {"OPENAI_API_KEY": "SECRET-DO-NOT-RETURN", "OPENAI_MODEL": "test"},
        ):
            self.assertNotIn("SECRET-DO-NOT-RETURN", self.client.get("/health").text)

    def test_auth_requires_bearer_prefix(self):
        self.assertEqual(
            self.client.get(
                "/api/proposals", headers={"Authorization": "demo-acme"}
            ).status_code,
            401,
        )

    def test_local_template_translates_cotton(self):
        x = self.shelf()
        self.assertIn("coton", x["payload"]["copy"]["description_fr"])

    def test_no_invalid_remote_receipt_accepted(self):
        x = self.support()
        core.approve("acme", x["id"])
        with self.assertRaises(Exception):
            core.send("acme", x["id"], lambda p, i: None)
        self.assertEqual(core.get("acme", x["id"])["state"], "uncertain")


if __name__ == "__main__":
    unittest.main()
