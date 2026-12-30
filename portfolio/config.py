"""Environment configuration loaded from the repository's .env file."""

import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)


def mode():
    value = os.getenv("INTEGRATIONS_MODE", "demo")
    if value not in ("demo", "live"):
        raise ValueError("INTEGRATIONS_MODE must be demo or live")
    return value


def readiness():
    groups = {
        "llm": ["OPENAI_API_KEY", "OPENAI_MODEL"],
        "jira": ["JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_PROJECT_KEY"],
        "shopify": ["SHOPIFY_SHOP", "SHOPIFY_ACCESS_TOKEN"],
    }
    return {
        name: {
            "configured": all(os.getenv(k) for k in keys),
            "missing": [k for k in keys if not os.getenv(k)],
        }
        for name, keys in groups.items()
    }
