"""External adapters. Live writes are opt-in; demo writes stay local."""

import base64
import html
import os
import re
import httpx
from . import core, domain


def jira(payload, pid):
    if os.getenv("INTEGRATIONS_MODE", "demo") != "live":
        return domain.create_ticket(core.get_operation_tenant(pid), payload, pid)
    base = os.environ["JIRA_BASE_URL"].rstrip("/")
    if not re.fullmatch(r"https://[a-zA-Z0-9-]+\.atlassian\.net", base):
        raise ValueError("Use an HTTPS Atlassian Cloud tenant URL")
    body = {
        "fields": {
            "project": {"key": os.environ["JIRA_PROJECT_KEY"]},
            "issuetype": {"name": os.getenv("JIRA_ISSUE_TYPE", "Task")},
            "summary": payload["summary"],
            "labels": ["portfolio-" + pid],
            "description": {
                "type": "doc",
                "version": 1,
                "content": [
                    {
                        "type": "paragraph",
                        "content": [
                            {
                                "type": "text",
                                "text": payload["reply"]
                                + "\nSources: "
                                + ", ".join(d["id"] for d in payload["sources"]),
                            }
                        ],
                    }
                ],
            },
        }
    }
    with httpx.Client(timeout=30) as c:
        r = c.post(
            base + "/rest/api/3/issue",
            auth=(os.environ["JIRA_EMAIL"], os.environ["JIRA_API_TOKEN"]),
            json=body,
        )
        r.raise_for_status()
        return r.json()["key"]


def graphql(client, url, query, variables):
    r = client.post(url, json={"query": query, "variables": variables})
    r.raise_for_status()
    body = r.json()
    if body.get("errors"):
        raise ValueError("Shopify GraphQL errors")
    return body["data"]


def shopify(payload, pid):
    if os.getenv("INTEGRATIONS_MODE", "demo") != "live":
        return domain.upsert_product(core.get_operation_tenant(pid), payload, pid)
    shop = os.environ["SHOPIFY_SHOP"]
    if not re.fullmatch(r"[a-zA-Z0-9-]+\.myshopify\.com", shop):
        raise ValueError("SHOPIFY_SHOP must be your shop.myshopify.com hostname")
    url = f"https://{shop}/admin/api/2026-10/graphql.json"
    copy = payload["copy"]
    # French fields retained in a JSON metafield; this is not storefront localization.
    import json

    product = {
        "title": copy["title_en"],
        "descriptionHtml": "<p>" + html.escape(copy["description_en"]) + "</p>",
        "handle": "shelfsync-" + payload["sku"].lower(),
        "status": "DRAFT",
        "tags": ["shelfsync", payload["sku"], "operation-" + pid],
        "metafields": [
            {
                "namespace": "shelfsync",
                "key": "french_copy",
                "type": "json",
                "value": json.dumps(
                    {"title": copy["title_fr"], "description": copy["description_fr"]},
                    ensure_ascii=False,
                ),
            }
        ],
    }
    query = """mutation Create($product: ProductCreateInput!, $media: [CreateMediaInput!]) {
      productCreate(product: $product, media: $media) { product { id handle status } userErrors { field message } }
    }"""
    with httpx.Client(
        timeout=30,
        headers={"X-Shopify-Access-Token": os.environ["SHOPIFY_ACCESS_TOKEN"]},
    ) as c:
        # Update only drafts created by this app with the same SKU marker.
        existing = graphql(
            c,
            url,
            """query Find($query: String!) { products(first: 1, query: $query) { nodes { id status tags } } }""",
            {"query": "handle:" + product["handle"]},
        )
        matches = existing["products"]["nodes"]
        if matches:
            match = matches[0]
            if (
                match.get("status") != "DRAFT"
                or "shelfsync" not in match.get("tags", [])
                or payload["sku"] not in match.get("tags", [])
            ):
                raise ValueError("Existing product is not a matching ShelfSync draft")
            product["id"] = match["id"]
            product["tags"] = list(dict.fromkeys(match["tags"] + product["tags"]))
            query = (
                query.replace("mutation Create", "mutation Update")
                .replace("ProductCreateInput", "ProductUpdateInput")
                .replace("productCreate(", "productUpdate(")
            )
        media = []
        for index, image in enumerate(payload.get("images", [])):
            header, encoded = image.split(",", 1)
            mime = header.split(";")[0].split(":")[1]
            raw = base64.b64decode(encoded, validate=True)
            ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[mime]
            staged = graphql(
                c,
                url,
                """mutation Stage($input: [StagedUploadInput!]!) {
              stagedUploadsCreate(input: $input) { stagedTargets { url resourceUrl parameters { name value } } userErrors { message } }
            }""",
                {
                    "input": [
                        {
                            "filename": f"{pid}-{index}.{ext}",
                            "mimeType": mime,
                            "resource": "IMAGE",
                            "httpMethod": "POST",
                            "fileSize": str(len(raw)),
                        }
                    ]
                },
            )["stagedUploadsCreate"]
            if staged["userErrors"] or not staged["stagedTargets"]:
                raise ValueError("Image staging rejected")
            target = staged["stagedTargets"][0]
            # The destination is provided by Shopify's authenticated API.
            from urllib.parse import urlparse

            host = urlparse(target["url"])
            if host.scheme != "https" or not (host.hostname or "").endswith(
                (".googleapis.com", ".amazonaws.com", ".shopify.com")
            ):
                raise ValueError("Unexpected staged upload host")
            # Avoid leaking Shopify access token to object storage.
            with httpx.Client(timeout=30) as upload:
                r = upload.post(
                    target["url"],
                    data={x["name"]: x["value"] for x in target["parameters"]},
                    files={"file": (f"{pid}-{index}.{ext}", raw, mime)},
                )
                r.raise_for_status()
            media.append(
                {
                    "mediaContentType": "IMAGE",
                    "originalSource": target["resourceUrl"],
                    "alt": copy["title_en"],
                }
            )
        result_key = "productUpdate" if matches else "productCreate"
        data = graphql(c, url, query, {"product": product, "media": media})[result_key]
        if data["userErrors"] or not data["product"]:
            raise ValueError("Shopify rejected draft")
        product_id = data["product"]["id"]
        if os.getenv("SHOPIFY_SYNC_SKU", "false").lower() == "true":
            sync_sku(c, url, product_id, payload["sku"])
        if os.getenv("SHOPIFY_REGISTER_FRENCH", "false").lower() == "true":
            register_french(c, url, product_id, copy)
        return product_id


def register_french(client, url, product_id, copy):
    """Optional native Shopify localization, in addition to the always-saved French metafield."""
    content = graphql(
        client,
        url,
        """query TranslationSource($id: ID!) {
      translatableResource(resourceId: $id) { translatableContent { key digest } }
    }""",
        {"id": product_id},
    )["translatableResource"]
    if not content:
        raise ValueError("Product has no translatable resource")
    digests = {x["key"]: x["digest"] for x in content["translatableContent"]}
    if not {"title", "body_html"} <= digests.keys():
        raise ValueError("Missing product translation digests")
    translations = [
        {
            "locale": "fr",
            "key": key,
            "value": value,
            "translatableContentDigest": digests[key],
        }
        for key, value in [
            ("title", copy["title_fr"]),
            ("body_html", "<p>" + html.escape(copy["description_fr"]) + "</p>"),
        ]
    ]
    data = graphql(
        client,
        url,
        """mutation French($id: ID!, $translations: [TranslationInput!]!) {
      translationsRegister(resourceId: $id, translations: $translations) { userErrors { field message } }
    }""",
        {"id": product_id, "translations": translations},
    )["translationsRegister"]
    if data["userErrors"]:
        raise ValueError(
            "French localization rejected; check enabled locale and write_translations scope"
        )


def sync_sku(client, url, product_id, sku):
    """Assign the supplier SKU to the single default variant without changing inventory or price."""
    data = graphql(
        client,
        url,
        """query DefaultVariant($id: ID!) {
      product(id: $id) { variants(first: 2) { nodes { id } } }
    }""",
        {"id": product_id},
    )["product"]
    if not data or len(data["variants"]["nodes"]) != 1:
        raise ValueError(
            "Automatic SKU assignment supports single-variant products only"
        )
    variant = data["variants"]["nodes"][0]["id"]
    result = graphql(
        client,
        url,
        """mutation SKU($id: ID!, $variants: [ProductVariantsBulkInput!]!) {
      productVariantsBulkUpdate(productId: $id, variants: $variants) { userErrors { field message } }
    }""",
        {
            "id": product_id,
            "variants": [{"id": variant, "inventoryItem": {"sku": sku}}],
        },
    )["productVariantsBulkUpdate"]
    if result["userErrors"]:
        raise ValueError("SKU assignment rejected")
