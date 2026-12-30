# Troubleshooting

## Python or dependencies

Use Python 3.12 and activate the repository's virtual environment. `python -m pip install -r requirements.txt` installs runtime dependencies. `requirements-lock.txt` records the exact tested dependency set; `requirements-dev.txt` additionally installs Playwright for browser tests.

## Port already in use

Launch with `python run.py --port 8015`. SupportFlow defaults to 8000; ShelfSync defaults to 8001. Each project uses its own `data/` folder. Stop the process with Ctrl+C.

## 401 Unauthorized

Default local tokens are `demo-acme` and `demo-north`. If you change `TENANT_KEYS` in `.env`, use the new key in the UI. The JSON maps token strings to customer names. Restart after changing configuration.

## Live AI unavailable

Set both `OPENAI_API_KEY` and `OPENAI_MODEL` in `.env`, restart, and select the live engine. Choose a model available to your account that supports images and strict structured outputs. Without these settings, local drafting/colour analysis still works. Model usage is billed separately by the provider.

## Product colour looks wrong

Local analysis is a heuristic affected by backgrounds, shadows and multiple colours. Review the actual photo, correct the facts and explain your decision. Use live vision if configured. Do not infer dimensions or material from colour analysis.

## French wording needs improvement

Provide `Name_fr` and `Material_fr` in supplier notes, or edit the reviewed listing's French title and description. Copy changes invalidate approval so the final text is reviewed before delivery.

## A created record is missing

Local mode saves records in the local service desk/catalogue; live mode sends them to the configured external account. Read the receipt and mode badge. Local history persists in SQLite; do not remove `data/` if you want to keep it.

## Delivery is uncertain or stuck on sending

Inspect the external system for the operation marker before taking another action. Jira labels use `portfolio-<proposal-id>` and Shopify tags use `operation-<proposal-id>`. If the record exists, enter its verified ID in the reconciliation panel. If it does not exist, investigate the failed request before preparing a new proposal. The app blocks blind retries to avoid duplicate writes.

## Shopify permissions and optional extensions

Use a development shop. Product sync needs product read/write access and permission to stage images. Native French localization additionally needs the translation scopes and an enabled French locale. SKU assignment supports a single default variant. An optional-step failure can occur after the product was created; inspect the product before reconciling.

## Browser tests

Install `requirements-dev.txt`, run `python -m playwright install chromium`, then `python tests/browser/smoke.py`. The script starts its own temporary app/database. On Linux CI, `python -m playwright install --with-deps chromium` also installs required system libraries. `CHROME_EXECUTABLE` can point to an existing Chromium executable.

## Public hosting

The supplied launch defaults are for localhost. These apps use simple server-configured customer tokens, not a public identity/role system. Do not treat the local configuration as a production authentication service.
