"""Run: python -m uvicorn portfolio.app:app --host 127.0.0.1 --port 8000"""

import base64
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from datetime import date
from fastapi import Request
from fastapi.routing import APIRoute
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from . import core, support, shelf, connectors, domain, config


@asynccontextmanager
async def lifespan(app):
    core.init()
    yield


app = FastAPI(title="Pouria — AI Integration Portfolio", lifespan=lifespan)


class SupportRequest(BaseModel):
    text: str = Field(min_length=3, max_length=6000)
    language: Literal["fr", "en"] = "fr"
    live: bool = False


class ShelfRequest(BaseModel):
    notes: str = Field(min_length=3, max_length=12000)
    images: list[str] = Field(default_factory=list, max_length=6)
    demo_color: Literal["blue", "black", "red", "green"] | None = None
    live_vision: bool = False


class Review(BaseModel):
    facts: dict[str, str]
    reason: str = Field(min_length=3, max_length=2000)
    live: bool = False


class CopyReview(BaseModel):
    title_en: str = Field(min_length=2, max_length=200)
    title_fr: str = Field(min_length=2, max_length=200)
    description_en: str = Field(min_length=3, max_length=6000)
    description_fr: str = Field(min_length=3, max_length=6000)
    reason: str = Field(min_length=3, max_length=2000)


class Runbook(BaseModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    topic: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    date: date
    title: str = Field(min_length=3, max_length=180)
    text: str = Field(min_length=10, max_length=16000)


class StatusUpdate(BaseModel):
    service: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    status: Literal["operational", "degraded", "outage", "unknown"]


class SupportReview(BaseModel):
    reply: str = Field(min_length=3, max_length=12000)
    reason: str = Field(min_length=3, max_length=2000)


class Reconcile(BaseModel):
    remote_id: str = Field(min_length=1, max_length=200)


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    project = getattr(request.app.state, "project", "both")
    html = Path(__file__).with_name("index.html").read_text()
    return html.replace('data-project="both"', 'data-project="' + project + '"')


@app.get("/ui.js")
def javascript():
    return Response(
        Path(__file__).with_name("ui.js").read_text(),
        media_type="application/javascript",
    )


@app.get("/style.css")
def stylesheet():
    return Response(
        Path(__file__).with_name("style.css").read_text(), media_type="text/css"
    )


@app.get("/examples/blue-product.png")
def example_image():
    return Response(
        Path(__file__)
        .parent.parent.joinpath("examples", "blue-product.png")
        .read_bytes(),
        media_type="image/png",
    )


@app.get("/health")
def health(request: Request):
    return {
        "ok": True,
        "integrations": config.mode(),
        "project": getattr(request.app.state, "project", "both"),
        "providers": config.readiness(),
    }


@app.post("/api/support")
def new_support(body: SupportRequest, owner=Depends(core.tenant)):
    try:
        payload = support.draft(owner, body.text, body.language, body.live)
    except Exception:
        raise HTTPException(
            502, "Model unavailable or output invalid; no draft created"
        )
    return core.save(owner, "support", payload)


@app.post("/api/shelf")
def new_shelf(body: ShelfRequest, owner=Depends(core.tenant)):
    for image in body.images:
        if len(image) > 7_000_000 or not image.startswith(
            (
                "data:image/jpeg;base64,",
                "data:image/png;base64,",
                "data:image/webp;base64,",
            )
        ):
            raise HTTPException(422, "Only JPEG/PNG/WebP data URIs under 5 MB each")
        try:
            raw = base64.b64decode(image.split(",", 1)[1], validate=True)
            if len(raw) > 5_000_000:
                raise ValueError()
            from PIL import Image
            import io

            with Image.open(io.BytesIO(raw)) as im:
                mime = image.split(";", 1)[0].split(":", 1)[1]
                expected = {
                    "image/png": "PNG",
                    "image/jpeg": "JPEG",
                    "image/webp": "WEBP",
                }[mime]
                if im.format != expected or im.width * im.height > 20_000_000:
                    raise ValueError("Image format mismatch or excessive dimensions")
                im.verify()
        except Exception:
            raise HTTPException(422, "Invalid image")
    try:
        payload = shelf.prepare(
            body.notes, body.images, body.demo_color, body.live_vision
        )
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception:
        raise HTTPException(502, "Vision model unavailable; no draft created")
    return core.save(owner, "shelf", payload)


@app.get("/api/proposals")
def listing(owner=Depends(core.tenant)):
    with core.connect() as c:
        rows = c.execute(
            "SELECT id,kind,state,approved,remote_id FROM proposals WHERE tenant=? ORDER BY rowid DESC",
            (owner,),
        ).fetchall()
    return [dict(x) for x in rows]


@app.get("/api/proposals/{pid}")
def proposal(pid: str, owner=Depends(core.tenant)):
    return core.get(owner, pid)


@app.post("/api/proposals/{pid}/review")
def review(pid: str, body: Review, owner=Depends(core.tenant)):
    item = core.get(owner, pid)
    if item["kind"] != "shelf" or item["state"] != "pending":
        raise HTTPException(409, "Only pending ShelfSync drafts can be reviewed")
    try:
        payload = shelf.resolve(item["payload"], body.facts, body.reason, body.live)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception:
        raise HTTPException(502, "Copy generation failed")
    with core.connect() as c:
        result = c.execute(
            "UPDATE proposals SET payload=?,approved=0 WHERE id=? AND tenant=? AND state='pending'",
            (json.dumps(payload, ensure_ascii=False), pid, owner),
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Proposal is no longer pending")
        core.log(c, pid, owner, "reviewed_approval_reset")
    return core.get(owner, pid)


@app.post("/api/proposals/{pid}/support-review")
def review_support(pid: str, body: SupportReview, owner=Depends(core.tenant)):
    item = core.get(owner, pid)
    if item["kind"] != "support" or item["state"] != "pending":
        raise HTTPException(409, "Only pending support replies can be edited")
    payload = {**item["payload"], "reply": body.reply, "review_reason": body.reason}
    with core.connect() as c:
        result = c.execute(
            "UPDATE proposals SET payload=?,approved=0 WHERE id=? AND tenant=? AND state='pending'",
            (json.dumps(payload, ensure_ascii=False), pid, owner),
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Proposal is no longer pending")
        core.log(c, pid, owner, "support_reviewed_approval_reset")
    return core.get(owner, pid)


@app.post("/api/proposals/{pid}/approve")
def approve(pid: str, owner=Depends(core.tenant)):
    item = core.get(owner, pid)
    if item["kind"] == "shelf" and not item["payload"].get("copy"):
        raise HTTPException(409, "Review product and generate copy first")
    return core.approve(owner, pid)


@app.post("/api/proposals/{pid}/send")
def send(pid: str, owner=Depends(core.tenant)):
    item = core.get(owner, pid)
    provider = "jira" if item["kind"] == "support" else "shopify"
    if config.mode() == "live" and not config.readiness()[provider]["configured"]:
        raise HTTPException(
            503,
            "Missing configuration for "
            + provider
            + ": "
            + ", ".join(config.readiness()[provider]["missing"]),
        )
    return core.send(
        owner, pid, connectors.jira if item["kind"] == "support" else connectors.shopify
    )


@app.post("/api/proposals/{pid}/reconcile")
def reconcile(pid: str, body: Reconcile, owner=Depends(core.tenant)):
    # Operator must inspect the remote system first. Never resets to retryable.
    item = core.get(owner, pid)
    if item["state"] not in ("uncertain", "sending"):
        raise HTTPException(
            409, "Only uncertain/in-flight deliveries can be reconciled"
        )
    with core.connect() as c:
        result = c.execute(
            "UPDATE proposals SET state='sent',remote_id=? WHERE id=? AND tenant=? AND state IN ('uncertain','sending')",
            (body.remote_id, pid, owner),
        )
        if result.rowcount != 1:
            raise HTTPException(
                409, "Delivery state changed; reload before reconciling"
            )
        core.log(c, pid, owner, "manually_reconciled")
    return core.get(owner, pid)


@app.get("/api/audit")
def audit(owner=Depends(core.tenant)):
    with core.connect() as c:
        rows = c.execute(
            "SELECT proposal,event,at FROM audit WHERE tenant=? ORDER BY id DESC",
            (owner,),
        ).fetchall()
    return [dict(x) for x in rows]


@app.get("/api/runbooks")
def books(owner=Depends(core.tenant)):
    return domain.books(owner)


@app.post("/api/runbooks")
def save_book(body: Runbook, owner=Depends(core.tenant)):
    return domain.put_book(owner, body.model_dump(mode="json"))


@app.get("/api/status")
def status(owner=Depends(core.tenant)):
    return domain.statuses(owner)


@app.post("/api/status")
def save_status(body: StatusUpdate, owner=Depends(core.tenant)):
    return domain.put_status(owner, body.service, body.status)


@app.get("/api/records/{kind}")
def records(kind: Literal["support", "shelf"], owner=Depends(core.tenant)):
    return domain.records(owner, kind)


@app.get("/api/export/{kind}")
def export_records(kind: Literal["support", "shelf"], owner=Depends(core.tenant)):
    return Response(
        json.dumps(domain.records(owner, kind), ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="' + kind + '-records.json"'
        },
    )


@app.post("/api/proposals/{pid}/copy")
def edit_copy(pid: str, body: CopyReview, owner=Depends(core.tenant)):
    item = core.get(owner, pid)
    if (
        item["kind"] != "shelf"
        or item["state"] != "pending"
        or not item["payload"].get("copy")
    ):
        raise HTTPException(409, "Review product facts before editing copy")
    values = body.model_dump()
    reason = values.pop("reason")
    payload = {**item["payload"], "copy": values, "copy_review_reason": reason}
    return core.revise(owner, pid, payload, "copy_reviewed_approval_reset")


def create_app(project="both"):
    """Separate application entrypoints reuse the same reviewed integration engine."""
    if project not in ("support", "shelf", "both"):
        raise ValueError("Unknown project")
    built = FastAPI(
        title=(
            "SupportFlow"
            if project == "support"
            else "ShelfSync" if project == "shelf" else "AI Integration Suite"
        ),
        lifespan=lifespan,
    )
    built.state.project = project
    support_only = {
        "/api/support",
        "/api/runbooks",
        "/api/status",
        "/api/proposals/{pid}/support-review",
    }
    shelf_only = {
        "/api/shelf",
        "/api/proposals/{pid}/review",
        "/api/proposals/{pid}/copy",
    }
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if project == "support" and route.path in shelf_only:
            continue
        if project == "shelf" and route.path in support_only:
            continue
        built.router.routes.append(route)
    return built


def supportflow():
    return create_app("support")


def shelfsync():
    return create_app("shelf")
