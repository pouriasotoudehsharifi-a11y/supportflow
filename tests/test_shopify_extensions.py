import json
import unittest
import httpx
from portfolio.connectors import register_french, sync_sku


class ShopifyExtensions(unittest.TestCase):
    def test_french_translation_uses_resource_digests(self):
        seen = []

        def handler(request):
            body = json.loads(request.content)
            seen.append(body)
            if "TranslationSource" in body["query"]:
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "translatableResource": {
                                "translatableContent": [
                                    {"key": "title", "digest": "TITLE-DIGEST"},
                                    {"key": "body_html", "digest": "BODY-DIGEST"},
                                ]
                            }
                        }
                    },
                )
            t = body["variables"]["translations"]
            self.assertEqual(t[0]["locale"], "fr")
            self.assertEqual(t[0]["translatableContentDigest"], "TITLE-DIGEST")
            self.assertEqual(t[1]["value"], "<p>Coton &amp; nylon.</p>")
            return httpx.Response(
                200, json={"data": {"translationsRegister": {"userErrors": []}}}
            )

        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            register_french(
                c,
                "https://test.myshopify.com/api",
                "product-1",
                {"title_fr": "Sac bleu", "description_fr": "Coton & nylon."},
            )
        self.assertEqual(len(seen), 2)

    def test_single_variant_sku_assignment(self):
        def handler(request):
            body = json.loads(request.content)
            if "DefaultVariant" in body["query"]:
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "product": {"variants": {"nodes": [{"id": "variant-1"}]}}
                        }
                    },
                )
            self.assertEqual(
                body["variables"]["variants"],
                [{"id": "variant-1", "inventoryItem": {"sku": "BAG-1"}}],
            )
            return httpx.Response(
                200, json={"data": {"productVariantsBulkUpdate": {"userErrors": []}}}
            )

        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            sync_sku(c, "https://test.myshopify.com/api", "product-1", "BAG-1")

    def test_multi_variant_not_silently_overwritten(self):
        def handler(request):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "product": {"variants": {"nodes": [{"id": "a"}, {"id": "b"}]}}
                    }
                },
            )

        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            with self.assertRaises(ValueError):
                sync_sku(c, "https://test.myshopify.com/api", "product-1", "BAG-1")

    def test_localization_error_not_hidden(self):
        def handler(request):
            body = json.loads(request.content)
            if "TranslationSource" in body["query"]:
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "translatableResource": {
                                "translatableContent": [
                                    {"key": "title", "digest": "a"},
                                    {"key": "body_html", "digest": "b"},
                                ]
                            }
                        }
                    },
                )
            return httpx.Response(
                200,
                json={
                    "data": {
                        "translationsRegister": {
                            "userErrors": [{"message": "Locale disabled"}]
                        }
                    }
                },
            )

        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            with self.assertRaises(ValueError):
                register_french(
                    c,
                    "https://test.myshopify.com/api",
                    "p",
                    {"title_fr": "Sac", "description_fr": "Description"},
                )
