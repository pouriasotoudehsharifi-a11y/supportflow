"""Cross-platform launch command. Run from an extracted project folder."""

import argparse
import os
import json
from pathlib import Path

if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    metadata = (
        json.loads((root / "project.json").read_text())
        if (root / "project.json").exists()
        else {"project": "both"}
    )
    default_project = metadata["project"]
    parser = argparse.ArgumentParser(
        description=metadata.get("name", "AI Integration Suite")
    )
    parser.add_argument(
        "--project", choices=["support", "shelf", "both"], default=default_project
    )
    parser.add_argument(
        "--port", type=int, default=8001 if default_project == "shelf" else 8000
    )
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    os.chdir(root)
    from dotenv import load_dotenv

    load_dotenv(root / ".env", override=False)
    os.environ.setdefault(
        "PORTFOLIO_DB", str(root / "data" / (args.project + ".sqlite3"))
    )
    import uvicorn
    from portfolio.app import create_app

    uvicorn.run(create_app(args.project), host=args.host, port=args.port)
