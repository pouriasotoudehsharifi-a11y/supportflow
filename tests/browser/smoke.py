"""Self-contained browser E2E. Starts a fresh local server and temporary database."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import httpx
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]


async def exercise(base):
    async with async_playwright() as p:
        options = {
            "headless": True,
            "args": [
                "--no-sandbox",
                "--no-zygote",
                "--single-process",
                "--disable-dev-shm-usage",
                "--no-proxy-server",
            ],
        }
        if os.getenv("CHROME_EXECUTABLE"):
            options["executable_path"] = os.environ["CHROME_EXECUTABLE"]
        browser = await p.chromium.launch(**options)
        try:
            page = await browser.new_page(viewport={"width": 1365, "height": 1000})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            await page.goto(base)
            await page.wait_for_function(
                "document.querySelector('#mode').textContent==='LOCAL MODE'"
            )
            for select in ["supportlive", "vision-engine", "copylive"]:
                assert (
                    await page.locator("#" + select + ' option[value="live"]').count()
                    == 1
                )
            assert (
                "Server unavailable" not in await page.locator("#message").inner_text()
            )
            # Support: current evidence, edited reply and invalidated approval.
            await page.locator("#support").click()
            await page.wait_for_function(
                "document.querySelector('#raw').textContent.includes('local-evidence-template')"
            )
            assert "acme-vpn-old" not in await page.locator("#raw").text_content()
            await page.locator("#approve").click()
            await page.wait_for_function(
                "document.querySelector('#send').disabled===false"
            )
            await page.locator("#reply").fill(
                "Un technicien vous contactera. Ne transmettez pas votre mot de passe."
            )
            await page.locator("#support-reason").fill("Clarified technician handoff.")
            await page.locator("#support-review").click()
            await page.wait_for_function(
                "document.querySelector('#raw').textContent.includes('Clarified technician')"
            )
            assert await page.locator("#send").is_disabled()
            await page.locator("#approve").click()
            await page.wait_for_function(
                "document.querySelector('#send').disabled===false"
            )
            await page.locator("#send").click()
            await page.wait_for_function(
                "document.querySelector('#raw').textContent.includes('LOCAL-JIRA-')"
            )
            await page.wait_for_function(
                "document.querySelector('#records').textContent.includes('Un technicien vous contactera')"
            )
            # User-managed knowledge and operational status.
            await page.locator("#book-id").fill("custom-vpn")
            await page.locator("#book-date").fill("2027-01-01")
            await page.locator("#book-text").fill(
                "VPN: collect the client version and escalate to the network team. Never request passwords."
            )
            await page.locator("#save-book").click()
            await page.wait_for_function(
                "document.querySelector('#message').textContent.includes('Runbook saved')"
            )
            await page.locator("#service-state").select_option("operational")
            await page.locator("#save-status").click()
            await page.wait_for_function(
                "document.querySelector('#message').textContent.includes('Service status saved')"
            )
            await page.locator("#support").click()
            await page.wait_for_function(
                "document.querySelector('#raw').textContent.includes('custom-vpn')"
            )
            assert "operational" in await page.locator("#result").inner_text()
            # Shelf: actual image bytes analysed locally, conflict then human correction.
            await page.locator("#sample-photo").click()
            await page.wait_for_function(
                "document.querySelector('#photo-label').textContent.includes('Synthetic blue')"
            )
            await page.locator("#shelf").click()
            await page.wait_for_function(
                "document.querySelector('#raw').textContent.includes('local-colour-analysis')"
            )
            assert "Color conflict" in await page.locator("#result").inner_text()
            assert await page.locator("#approve").is_disabled()
            await page.locator("#f-color").fill("blue")
            await page.locator("#reason").fill(
                "Confirmed blue using the uploaded product image."
            )
            await page.locator("#review").click()
            await page.wait_for_function(
                "document.querySelector('#copy-editor').hidden===false"
            )
            await page.locator("#copy-title_fr").fill(
                "Sac à dos bleu pour tous les jours"
            )
            await page.locator("#copy-reason").fill(
                "Reviewed French wording against supplied facts."
            )
            await page.locator("#save-copy").click()
            await page.wait_for_function(
                "document.querySelector('#raw').textContent.includes('Reviewed French wording')"
            )
            await page.locator("#approve").click()
            await page.wait_for_function(
                "document.querySelector('#send').disabled===false"
            )
            await page.locator("#send").click()
            await page.wait_for_function(
                "document.querySelector('#raw').textContent.includes('LOCAL-SHOPIFY-')"
            )
            await page.wait_for_function(
                "document.querySelector('#records').textContent.includes('Sac à dos bleu pour tous les jours')"
            )
            assert await page.locator("#send").is_disabled()
            # Export is a real JSON download.
            async with page.expect_download() as download:
                await page.locator("#export-records").click()
            path = await (await download.value).path()
            assert len(json.loads(Path(path).read_text())) == 2
            # Persistence, isolated customer view, responsive layouts.
            await page.reload()
            await page.wait_for_function(
                "document.querySelector('#history').options.length>=4"
            )
            await page.locator("#key").fill("demo-north")
            await page.locator("#key").dispatch_event("change")
            await page.wait_for_function(
                "document.querySelector('#history').options.length===1"
            )
            assert "LOCAL-" not in await page.locator("#records").inner_text()
            for width in (1365, 390):
                await page.set_viewport_size({"width": width, "height": 1000})
                assert await page.evaluate(
                    "document.documentElement.scrollWidth<=window.innerWidth"
                ), f"Overflow at {width}"
            assert not errors, errors
            print(
                "PASS: browser support review/delivery, knowledge/status updates, image analysis/conflict review, bilingual copy editing, catalogue delivery, JSON download, persistence, customer isolation, desktop/mobile widths and zero JavaScript errors."
            )
        finally:
            await browser.close()


def main():
    with tempfile.TemporaryDirectory() as temp:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {
            **os.environ,
            "PORTFOLIO_DB": str(Path(temp) / "test.sqlite3"),
            "INTEGRATIONS_MODE": "demo",
            "TENANT_KEYS": '{"demo-acme":"acme","demo-north":"north"}',
        }
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "portfolio.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            base = f"http://127.0.0.1:{port}"
            with httpx.Client(trust_env=False) as client:
                for _ in range(100):
                    if server.poll() is not None:
                        raise RuntimeError(server.stderr.read().decode())
                    try:
                        if client.get(base + "/health").status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("Local server did not start")
            asyncio.run(exercise(base))
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    main()
