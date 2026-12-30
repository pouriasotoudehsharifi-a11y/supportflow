# Understand, run and explain the projects

These applications were built with AI assistance. Use this workbook to become comfortable changing the implementation yourself. The goal is to explain the system, reproduce a failure, make a change and verify it with a test.

## 1. Start from a working application

Use Python 3.12. Open a terminal in the extracted project folder, then run:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

Windows PowerShell activation is `.venv\Scripts\Activate.ps1`. SupportFlow opens at http://127.0.0.1:8000; ShelfSync uses http://127.0.0.1:8001. The launch command reads `project.json`, loads `.env` if it exists and creates a database under `data/`. Launching one app does not require the other repository.

Start with the customer token `demo-acme`. The second example customer is `demo-north`. These are public local-development credentials. The apps bind to localhost by default.

Copy `.env.example` to `.env` when you want to configure providers. The app works locally without keys. Local support replies use evidence-based templates; local image analysis estimates colour from actual pixels. These local engines are not trained language or vision models. Select the live engine to use a configured LLM API.

**Checkpoint:** create one record, restart the server, and confirm that it remains visible. Explain why the database is persistent while a Python variable is not.

## 2. Follow a request through the code

Open `portfolio/app.py` and find `new_support` or `new_shelf`.

1. The browser sends JSON with a bearer token.
2. Pydantic validates field types, sizes and supported values.
3. `core.tenant` resolves the customer from server configuration.
4. A workflow prepares an evidence-backed proposal.
5. `core.save` persists the proposal without sending anything externally.
6. A user reviews the proposal and approves it.
7. A connector creates or updates the destination record.
8. The proposal stores the delivery receipt and an audit event.

The UI lives in `portfolio/index.html`, `portfolio/style.css` and `portfolio/ui.js`. JavaScript calls `/api/…` and renders values through `textContent`. It does not contain provider credentials.

```python
class SupportRequest(BaseModel):
    text: str = Field(min_length=3, max_length=6000)
    language: Literal['fr', 'en'] = 'fr'
    live: bool = False
```

A schema prevents malformed requests. It does not establish whether a claim is true. An inaccurate sentence can still be a valid string.

**Exercise:** use `/docs` to submit an unsupported language, an empty request and a missing bearer token. Explain the difference between HTTP 422 and HTTP 401.

## 3. Learn the shared data model

`core.py` owns proposals, authentication, approvals, delivery states and audit events. `domain.py` owns the useful application records:

| Table | Purpose |
|---|---|
| proposals | Draft payload, approval, delivery state and receipt |
| audit | What happened to a proposal and when |
| runbooks | Customer-specific support documents and version dates |
| service_status | Customer-specific operational status |
| tickets | Created local service-desk tickets |
| products | Created local catalogue products, keyed by customer and SKU |
| product_operations | Completed local product delivery operations |

```python
row = c.execute(
    'SELECT * FROM proposals WHERE id=? AND tenant=?',
    (pid, owner),
).fetchone()
```

Both the identifier and customer must match. The placeholders pass values separately from SQL syntax. The owner comes from the bearer token, not a model-generated argument.

**Exercise:** create a proposal under Acme, switch to North and try loading its identifier. Repeat for the record export and audit trail. Every data path needs the same customer boundary.

## 4. SupportFlow: retrieve current knowledge

The database is seeded with synthetic examples on its first start. You can add or replace documents through the Knowledge panel. Seeding is tracked so your edits survive restarts.

`support.search` first filters documents by customer, then selects the latest document for each topic and ranks word overlap. This is lexical retrieval, not an embedding database. The returned objects include source ID, title, date and text.

```python
for doc in domain.books(owner):
    # Current documents are chosen before ranking.
    ...
```

`support.draft` reads the service status. During a known VPN outage it prepares an escalation rather than obsolete troubleshooting instructions. Local replies include source IDs. When live drafting is selected, the model receives the chosen evidence and request. A reviewer can edit the result; saving that edit resets approval.

**Exercise:** save a newer VPN runbook, change the status from outage to operational, prepare a fresh reply and inspect the selected sources. The previous proposal remains a historical snapshot rather than changing underneath an approval.

**Interview point:** retrieval is useful because it supplies current business facts to generation. It does not automatically make every generated claim correct; reviewers and evaluations still matter.

## 5. SupportFlow: actual MCP tools

`portfolio/mcp_server.py` uses the official MCP Python SDK with stdio transport. It exposes:

- `search_runbooks(query)`
- `get_service_status(service)`
- `get_ticket_history(query)`

```python
@mcp.tool()
def get_service_status(service: str) -> str:
    return domain.statuses(OWNER).get(service, 'unknown')
```

The customer is bound by the server process's `MCP_TENANT` configuration. A model cannot pass a different customer ID to the tool. The web application uses the same domain functions; it does not secretly run a multi-agent framework or an autonomous MCP loop.

Run the protocol check:

```bash
python scripts/check_mcp.py
```

For an MCP client, configure an absolute Python executable from your environment, arguments `-m portfolio.mcp_server`, this repository as the working directory, and an absolute `PORTFOLIO_DB` pointing at the application's database. Set `MCP_TENANT` to the customer the client is allowed to access.

**Exercise:** explain why protocol messages go to stdout and diagnostic logging goes to stderr. Add a new read-only tool only after writing a customer-isolation test.

## 6. ShelfSync: analyse real image bytes

Click **Use blue sample image**. This loads the included synthetic product graphic as an actual PNG. The supplier notes say black; the analysis should flag the mismatch.

`vision.inspect` decodes the image, interprets orientation, downsizes it and estimates colour from a central crop. It ignores transparent and nearly white pixels, then compares remaining pixels with a small palette. It reports the dominant colour and its share of analysed pixels.

```python
if observed and supplier_color and observed.lower() != supplier_color:
    blockers.append('Color conflict: supplier says ' + supplier_color
                    + '; image evidence says ' + observed)
```

Lighting and backgrounds can mislead this heuristic. Mixed or uninformative evidence requires review. It does not infer material, dimensions, brand or SKU from a photograph.

For live analysis, the vision LLM returns a structured observation with `color`, `object_name` and `evidence`. Supplier material and dimensions remain separate facts requiring supplied evidence.

**Exercise:** try a white image, a green image and a normal product photo. Compare the estimate with what you can actually see. Explain why the measured pixel fraction is not a calibrated model-confidence score.

## 7. ShelfSync: review facts and bilingual copy

The supplier parser accepts labelled text fields such as:

```text
SKU: PACK-001
Name: Everyday backpack
Name_fr: Sac à dos quotidien
Color: black
Material: nylon
Material_fr: nylon
Dimensions: 40 x 28 x 15 cm
```

The API validates the SKU and flags absent product facts. The review form requires corrected facts and a reason. Save facts to generate the English and French copy. The local engine uses templates and supplied French names/materials; the live engine can write richer wording from those same facts.

You can edit both language versions before approval. Saving copy changes clears the old approval. No record can be delivered while blockers remain or before product facts have been reviewed.

**Exercise:** approve a product, edit the French title, save the edit and confirm that delivery is disabled until you approve the new version.

## 8. Understand live model calls

`llm.generate` calls the OpenAI Responses API with a strict JSON schema derived from Pydantic. Credentials stay in environment variables loaded from `.env`.

```python
text_format = {
    'type': 'json_schema',
    'name': schema.__name__,
    'strict': True,
    'schema': schema.model_json_schema(),
}
```

The adapter checks response status and validates the returned JSON. Refusals, missing content, malformed output and HTTP errors do not become approved actions. The model never gets direct permission to change the destination system.

A schema enforces structure, not factual accuracy. A perfectly structured product description can still invent a benefit. This is why reviewers see the evidence and final text.

**Exercise:** read `test_invalid_model_json_fails_closed`. Add an incomplete-response case. Explain why application code should control authorization and delivery instead of trusting model instructions alone.

## 9. Delivery, concurrency and uncertain outcomes

Normal delivery states are `pending → sending → sent`. Approval is a separate flag. An edit invalidates that flag.

```python
c.execute('BEGIN IMMEDIATE')
# Check owner, state and approval, then claim the delivery.
c.execute("UPDATE proposals SET state='sending' WHERE id=?", (pid,))
```

The claim is atomic. Two simultaneous sends of one proposal cannot both start. Database locks are released before network I/O.

Local tickets have a unique operation ID. Local catalogue operations are tracked separately from the product SKU. Repeating one operation returns its original record; a newly reviewed proposal for the same customer/SKU updates the product and increases its revision.

If a remote request times out, the server may already have created the record. The app moves to `uncertain` and blocks a blind retry. Check the operation marker in the external service and record the verified ID in the reconciliation panel. A crash can leave `sending`, which requires the same investigation.

**Interview question:** why not retry every error three times? Reads and writes have different consequences. A write might already have happened. You need provider idempotency, a verified operation key or reconciliation. A local transaction cannot guarantee exactly-once execution across a network.

## 10. Jira and Shopify integrations

Jira uses REST. The connector builds Atlassian Document Format for an issue description and includes the proposal ID in a label. The required project and issue type must exist in your test account.

Shopify uses GraphQL. An HTTP 200 can still contain top-level GraphQL errors or mutation `userErrors`; the adapter checks both. Products are created as DRAFT. Existing products are updated only when the handle and tags identify the same ShelfSync SKU and the product remains a draft. Uploaded photos use staged uploads, and the access token is not forwarded to the object-storage host.

English copy becomes product content. French copy is always retained in a JSON metafield. Set `SHOPIFY_REGISTER_FRENCH=true` to additionally register native French translations after enabling French and granting translation scopes. Set `SHOPIFY_SYNC_SKU=true` to assign the SKU to the single default variant. Multi-variant pricing, inventory and public storefront publication are outside this single-product onboarding workflow.

If an optional step fails after product creation, inspect the remote product before reconciliation; a receipt does not prove every optional step completed.

**Exercise:** inspect the mocked contract tests for image upload, French translation digests and default-variant SKU assignment. Explain what these establish and what still needs a credentialed vendor-account check.

## 11. Verification you can reproduce

```bash
python -m unittest discover -s tests -v
python scripts/check_mcp.py
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python tests/browser/smoke.py
```

The browser test starts its own temporary server and database. It exercises review, approval, delivery, managed knowledge/status, actual local image analysis, bilingual copy edits, JSON download, persistence, customer switching and responsive widths. It makes no paid provider calls.

The suite contains 54 automated regression tests plus the separate browser and MCP checks. This count does not measure live-model accuracy, customer time saved or production scale. Those need separately designed datasets and measurements.

## 12. A practical learning sequence

1. Run each app and create a record without opening the source.
2. Follow one request from `ui.js` through `app.py` to a database write.
3. Prove customer isolation with a failing request.
4. Change a runbook, a service status and one product fact.
5. Explain each approval reset and delivery state.
6. Read the local colour method and describe its limitations.
7. Configure a live test integration if you have the appropriate credentials.
8. Introduce a controlled error and run the corresponding regression test.
9. Add one small feature and a meaningful test.
10. Record a short demonstration in which you explain the architecture and one failure case.

Keep your interview claims specific: distinguish implemented adapters, mocked contracts, successful local workflows and external accounts you have personally verified.
