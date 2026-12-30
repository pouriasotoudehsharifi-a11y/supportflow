"""Tenant-filtered lexical retrieval, outage precedence and bilingual drafting."""

import json
import re
from . import llm, domain

# Synthetic runbooks: dates and outage state are demonstration fixtures.
DOCS = [
    {
        "id": "acme-vpn-old",
        "tenant": "acme",
        "topic": "vpn",
        "date": "2025-01-01",
        "title": "Legacy VPN guide",
        "text": "VPN: restart the client. This guide predates the service migration.",
    },
    {
        "id": "acme-vpn",
        "tenant": "acme",
        "topic": "vpn",
        "date": "2026-12-01",
        "title": "Current VPN runbook",
        "text": "VPN: first check the service status. During an outage, escalate to the network team. Do not ask for passwords.",
    },
    {
        "id": "acme-mail",
        "tenant": "acme",
        "topic": "email",
        "date": "2026-12-01",
        "title": "Email troubleshooting",
        "text": "For email or courriel problems, collect the error code and affected application. Never request a password.",
    },
    {
        "id": "north-vpn",
        "tenant": "north",
        "topic": "vpn",
        "date": "2026-12-01",
        "title": "North VPN runbook",
        "text": "North VPN: collect the client version and escalate to North IT.",
    },
]
STATUS = {
    "acme": {"vpn": "outage", "email": "operational"},
    "north": {"vpn": "operational", "email": "operational"},
}


def search(owner, query):
    words = set(re.findall(r"\w+", query.lower()))
    scored = []
    current = {}
    for doc in domain.books(owner):
        if doc["tenant"] == owner and (
            doc["topic"] not in current or doc["date"] > current[doc["topic"]]["date"]
        ):
            current[doc["topic"]] = doc
    for doc in current.values():
        if doc["tenant"] != owner:
            continue
        score = len(
            words & set(re.findall(r"\w+", (doc["title"] + " " + doc["text"]).lower()))
        )
        if score:
            scored.append((score, doc["date"], doc))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [d for _, _, d in scored[:3]]


def draft(owner, text, language, live=False):
    docs = search(owner, text)
    topic = (
        "vpn"
        if "vpn" in text.lower()
        else (
            "email"
            if any(x in text.lower() for x in ["email", "courriel", "mail"])
            else "unknown"
        )
    )
    status = domain.statuses(owner).get(topic, "unknown")
    # Keep latest runbook per topic; obsolete guidance is never sent to model.
    latest = {}
    for d in docs:
        if d["topic"] not in latest or d["date"] > latest[d["topic"]]["date"]:
            latest[d["topic"]] = d
    sources = list(latest.values())
    if status == "outage":
        reply = (
            "Un incident VPN est en cours. Votre demande sera transmise à l’équipe réseau. Quel message d’erreur voyez-vous ?"
            if language == "fr"
            else "A VPN outage is in progress. Your request will be escalated to the network team. What error message do you see?"
        )
    elif sources:
        reply = (
            "Merci. Quelle application et quel code d’erreur sont concernés ? Ne transmettez pas votre mot de passe."
            if language == "fr"
            else "Which application and error code are affected? Please do not share your password."
        )
    else:
        reply = (
            "Je manque de documentation pour ce problème. Un technicien doit examiner votre demande."
            if language == "fr"
            else "I do not have enough documentation for this issue. A technician needs to review your request."
        )
    if live:
        reply = llm.generate(
            llm.Reply,
            "Draft a short support reply in "
            + language
            + ". Cite only supplied evidence. If status is outage, prioritize escalation. Ask for missing details; no troubleshooting without evidence.",
            [
                {
                    "type": "input_text",
                    "text": json.dumps(
                        {"request": text, "status": status, "sources": sources},
                        ensure_ascii=False,
                    ),
                }
            ],
        ).reply
    if sources and not live:
        reply += (
            "\n"
            + ("Sources : " if language == "fr" else "Sources: ")
            + ", ".join(d["id"] for d in sources)
        )
    return {
        "summary": text[:120],
        "reply": reply,
        "language": language,
        "topic": topic,
        "status": status,
        "sources": sources,
        "blockers": [],
        "engine": "live-model" if live else "local-evidence-template",
        "route": "network" if status == "outage" else "helpdesk",
    }
