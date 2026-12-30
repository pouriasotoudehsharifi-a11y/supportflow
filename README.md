# SupportFlow

**A bilingual service-desk application that turns customer requests and current knowledge into reviewed support tickets.**

Built by Pouria Sotoudeh with Python, FastAPI, SQLite, Pydantic and MCP. The source includes a working local service desk plus configurable LLM and Jira integrations.

## What works

- Manage customer-specific runbooks and service statuses from the browser.
- Retrieve the current document for each topic, excluding obsolete versions before ranking.
- Prepare French or English replies from the retrieved evidence and current service status.
- Edit replies, record review reasons, approve and create persistent tickets.
- Browse and export tickets, proposal history and audit events.
- Isolate Acme and North records using server-resolved customer identities.
- Expose runbook search, service status and ticket history through actual MCP tools.
- Create Jira issues through the live adapter when your test-account credentials are configured.

## Try the main workflow

1. Start the app and keep `demo-acme` in the customer token field.
2. Prepare the sample French VPN request. The seeded outage triggers escalation and the current runbook is displayed.
3. Approve the proposal, edit the reply and save a reason. The previous approval is cleared.
4. Approve the corrected reply and create a record. A real ticket appears in the local service desk.
5. Save a newer VPN runbook and change service status to operational. Prepare a new response to see the updated evidence.
6. Switch to `demo-north` and confirm that Acme tickets and proposals are absent.

## Local and live engines

| Function | Local mode | Optional live mode |
|---|---|---|
| Knowledge/status | Editable records in SQLite | Same customer-bound evidence supplied to the model |
| Reply generation | Source-linked bilingual templates | OpenAI Responses API with strict JSON output |
| Destination | Persistent local tickets | Jira Cloud REST issue creation |
| Tools | Actual MCP stdio server | Usable from a configured MCP client |

The local template is not an LLM. Retrieval is lexical rather than vector-based. These are explicit, replaceable choices; access control and approvals stay in deterministic application code.

## Jira settings

Configure `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, `JIRA_PROJECT_KEY` and, if needed, `JIRA_ISSUE_TYPE` in `.env`. The adapter accepts an HTTPS `tenant.atlassian.net` base URL and uses Atlassian Document Format. Jira labels include `portfolio-<proposal-id>` for reconciliation.

## MCP client setup

Use the Python executable from your virtual environment and the absolute path to `scripts/run_mcp.py`:

```json
{
  "mcpServers": {
    "supportflow": {
      "command": "/absolute/path/SupportFlow/.venv/bin/python",
      "args": ["/absolute/path/SupportFlow/scripts/run_mcp.py"],
      "env": {"MCP_TENANT": "acme"}
    }
  }
}
```

The launcher sets the working directory and uses the same `data/support.sqlite3` database as the web app. On Windows, use the `.venv\Scripts\python.exe` path. Available tools: `search_runbooks`, `get_service_status`, `get_ticket_history`.

## Run locally

Use Python 3.12. Open a terminal in this project's extracted folder:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

On Windows PowerShell use `.venv\Scripts\Activate.ps1` instead of the `source` command.

Open **http://127.0.0.1:8000**. Interactive API documentation is at **http://127.0.0.1:8000/docs**. To use another port: `python run.py --port 8015`.

No API keys are needed for the full local workflow. The app creates its own SQLite database under `data/`; no database download is needed. You can run the two repositories side by side because their default ports and data folders differ.

Default local customer tokens:

| Token | Customer |
|---|---|
| `demo-acme` | Acme |
| `demo-north` | North |

These are development tokens for a localhost application. All customer reads and writes are scoped by the server-resolved customer identity.

## Configure live providers

Copy `.env.example` to `.env`, supply your own test-account settings and restart. `.env` loads automatically and is excluded from Git and Docker build context.

- Set `OPENAI_API_KEY` and `OPENAI_MODEL` to enable live language/vision generation. Choose a model supporting images and strict JSON schemas. Provider API usage is separately billed.
- Keep `INTEGRATIONS_MODE=demo` for local records. Set it to `live` only when the destination test-account credentials are configured. Approval remains required in either mode.
- The readiness indicator reports missing setting names without exposing secret values.

The local workflow is fully runnable without external services. Live adapters are implemented and covered by HTTP contract tests; no user's paid account credentials were available for real vendor-account writes during creation.

## Test the project

```bash
python -m unittest discover -s tests -v
python scripts/check_mcp.py
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python tests/browser/smoke.py
```

The browser test starts a fresh server and temporary database itself. **54 regression tests, the browser workflow and the real MCP transport check passed during creation.** Runtime dependencies were installed and tested in a fresh Python environment.

The suite also tests the shared foundation used by the companion app. The selected runtime profile exposes only this app's preparation/review routes and interface. Evidence and external-account limits are recorded in [docs/VERIFICATION.md](docs/VERIFICATION.md).

## Learn and demonstrate it

- [Learning guide with code explanations and exercises](docs/LEARNING_GUIDE.md)
- [Short interview demonstration script](docs/DEMO_SCRIPT.md)
- [API reference](docs/API.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Regression test output](docs/TEST_RESULTS.txt)
- [Browser check output](docs/BROWSER_RESULTS.txt)

## Code map

| File | Responsibility |
|---|---|
| `run.py`, `project.json` | Standalone project selection and launch |
| `portfolio/app.py` | Validated REST API and app profiles |
| `portfolio/core.py` | Customer identity, proposals, approvals, delivery state, audit |
| `portfolio/domain.py` | Persistent documents, statuses, tickets and catalogue |
| `portfolio/support.py` | Current-evidence retrieval and bilingual support drafting |
| `portfolio/shelf.py`, `portfolio/vision.py` | Product review, copy generation and local colour analysis |
| `portfolio/llm.py` | Strict model schema and response handling |
| `portfolio/connectors.py` | Jira and Shopify adapters |
| `portfolio/mcp_server.py` | Three read-only customer-bound MCP tools |
| `portfolio/index.html`, `ui.js`, `style.css` | Browser application |
| `tests/` | Regression and browser tests |

Both portfolio apps share this engine to keep the customer boundary, review rules and delivery recovery consistent. The default project is fixed in this repository's `project.json`; no companion repository is required to run it.

## Delivery behaviour

The application stores a proposal before delivery. Editing clears approval. One atomic claim prevents concurrent sends of the same proposal. Local destinations deduplicate the operation and persist real domain records.

A remote timeout is marked uncertain because the remote write may already have happened. The app blocks a blind retry; inspect the operation marker and reconcile the verified remote ID. This is conservative delivery recovery, not a claim of exactly-once execution across a network.

## Optional container

```bash
docker build -t supportflow .
docker run --rm -p 127.0.0.1:8000:8000 -v supportflow-data:/data supportflow
```

The Dockerfile is supplied but a Docker build was not run in the creation environment. The normal Python launch and automated checks were executed successfully.

## Upload to GitHub

Create a repository, unzip this archive and upload the **contents** of the `SupportFlow` folder. Include `.github/` and `.gitignore` so CI and exclusions are retained. Never upload `.env`, `.venv/` or `data/`.

If using Git locally:

```bash
git init -b main
git add .
git commit -m "Build SupportFlow application"
git remote add origin https://github.com/YOUR-USERSupportFlow/REPOSITORY.git
git push -u origin main
```

This is portfolio software built with AI assistance. It is not a representation of a previous client deployment or production business impact. It is designed for local use, not public multi-user hosting.
