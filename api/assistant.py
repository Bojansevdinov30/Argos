"""The ARGOS assistant: questions about the Institutional sandbox, answered by the team's
Qwen model, with the part of the graph each answer is about.

The sandbox is small (a few dozen organisations, under two hundred people), so every
request sends all of it to the model as compact text, with the Tender or company on the
visitor's screen. One request answers a question: no tool loop. The model replies with a
JSON object: its answer, and the Tender and the pair of parties whose paths the page should
light up. The pair is checked against the Tender's connections before it reaches the page.

Like the sandbox, everything the assistant talks about is made up. Its answers are Risk
Indicators for review, never verdicts, and never a score on a person (ADR-0001).
"""

import json
import re
import threading
import time
from collections.abc import Callable
from functools import cache
from typing import Any, Literal

import httpx2
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from api import paths
from api.sandbox import SandboxNetwork, SandboxTender, _network
from api.settings import Settings

router = APIRouter(prefix=f"{paths.API}/assistant")

Message = dict[str, str]
# Sends chat messages to the model and returns the text of its reply.
Complete = Callable[[list[Message]], str]

LANGUAGE_NAMES = {"mk": "Macedonian (Cyrillic script)", "sq": "Albanian", "en": "English"}
MAX_HISTORY = 12  # Earlier turns are dropped: the sandbox itself is the long part


class AssistantUnavailable(Exception):
    """The model could not be reached, or refused the request."""


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=6000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)
    language: Literal["mk", "sq", "en"] = "mk"
    tender_id: str | None = None  # The sandbox Tender on the visitor's screen
    company_id: str | None = None  # The sandbox company on the visitor's screen


class ExplainRequest(BaseModel):
    language: Literal["mk", "sq", "en"] = "mk"


class GraphFocus(BaseModel):
    """What the page should show: a Tender's graph, with one pair's paths lit up."""

    tender_id: str
    from_id: str | None  # Both set, or both None to open the Tender alone
    to_id: str | None


class ChatReply(BaseModel):
    answer: str
    focus: GraphFocus | None


@router.post("/chat")
def chat(body: ChatRequest, request: Request) -> ChatReply:
    """Answer the visitor's latest question about the sandbox."""
    complete = _model(request)
    network = _network()
    context = _page_context(network, body.tender_id, body.company_id)
    history = [{"role": m.role, "content": m.content} for m in body.messages[-MAX_HISTORY:]]
    raw = _ask(
        complete, [{"role": "system", "content": _system_prompt(body.language, context)}, *history]
    )
    answer, show = _parse(raw)
    return ChatReply(answer=answer, focus=_checked_focus(network, show, body.tender_id))


@router.post("/tenders/{tender_id}/explain")
def explain_tender(tender_id: str, body: ExplainRequest, request: Request) -> ChatReply:
    """Everything worth knowing about one sandbox Tender, for a reviewer."""
    complete = _model(request)
    network = _network()
    tender = next((t for t in network.tenders if t.id == tender_id), None)
    if tender is None:
        raise HTTPException(status_code=404, detail="No such sandbox Tender")
    question = (
        f"Explain tender {tender.number} ({tender.id}) to an oversight analyst. Cover: what was "
        "bought and by whom, its value and date, the bidders and the winner, every connection "
        "found between its parties (the people, their roles and the ties between them), what "
        "the strength of each means and how it is computed, and what a reviewer should check "
        "next. Use a few short paragraphs or bullet lists, no more than about 220 words. "
        "Show the strongest connection on the graph."
    )
    system = _system_prompt(body.language, _page_context(network, tender.id, None))
    raw = _ask(
        complete, [{"role": "system", "content": system}, {"role": "user", "content": question}]
    )
    answer, show = _parse(raw)
    focus = _checked_focus(network, show, tender.id)
    if focus is None or focus.tender_id != tender.id:
        strongest = tender.connections[0] if tender.connections else None
        focus = GraphFocus(
            tender_id=tender.id,
            from_id=strongest.from_id if strongest else None,
            to_id=strongest.to_id if strongest else None,
        )
    return ChatReply(answer=answer, focus=focus)


def make_model(settings: Settings) -> Complete | None:
    """The model the settings name, or None when no key is configured."""
    if not settings.llm_api_key:
        return None
    return Qwen(settings.llm_base_url, settings.llm_api_key, settings.llm_model)


class Qwen:
    """The team's Qwen instance behind the OpenAI-compatible proxy.

    The proxy serves every team's models with one request in parallel per model, so this
    sends one request at a time and backs off when the proxy is busy. The model thinks before
    it answers, and its thinking counts against max_tokens: with a small limit the answer
    comes back empty, hence the large one.
    """

    RETRIES = 3

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        transport: httpx2.BaseTransport | None = None,
        backoff_seconds: float = 2.0,
    ) -> None:
        self._model = model
        self._backoff = backoff_seconds
        self._lock = threading.Lock()
        self._http = httpx2.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx2.Timeout(240.0, connect=15.0),
            transport=transport,
        )

    def __call__(self, messages: list[Message]) -> str:
        payload = {
            "model": self._model,
            "messages": messages,
            "max_tokens": 32768,
            "temperature": 0.3,
        }
        with self._lock:
            for attempt in range(self.RETRIES):
                if attempt:
                    time.sleep(self._backoff * 2 ** (attempt - 1))
                try:
                    response = self._http.post("/chat/completions", json=payload)
                except httpx2.TransportError:
                    continue
                if response.status_code in (408, 429, 500, 502, 503, 504):
                    continue
                if response.is_error:
                    raise AssistantUnavailable(f"The model answered {response.status_code}")
                content = response.json()["choices"][0]["message"].get("content") or ""
                if not str(content).strip():
                    # Its thinking used up the output budget before it answered.
                    raise AssistantUnavailable("The model returned an empty answer")
                return str(content)
        raise AssistantUnavailable("The model is busy or unreachable")


def _model(request: Request) -> Complete:
    complete: Complete | None = request.app.state.complete
    if complete is None:
        raise HTTPException(status_code=503, detail="The assistant has no model key configured")
    return complete


def _ask(complete: Complete, messages: list[Message]) -> str:
    try:
        return complete(messages)
    except AssistantUnavailable as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


_THINKING = re.compile(r"<think>.*?</think>", re.DOTALL)


def _parse(raw: str) -> tuple[str, dict[str, Any] | None]:
    """The answer and the graph request in the model's reply. A reply that is not the JSON
    asked for is taken as the answer alone."""
    text = _THINKING.sub("", raw).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict) and isinstance(data.get("answer"), str):
            show = data.get("show")
            return data["answer"].strip(), show if isinstance(show, dict) else None
    return text, None


def _checked_focus(
    network: SandboxNetwork, show: dict[str, Any] | None, current_tender: str | None
) -> GraphFocus | None:
    """The model's graph request, kept only where the sandbox backs it: the pair must be a
    connection in the Tender. A pair asked for in the wrong Tender moves to one where it is
    a connection, the Tender on screen first, then the newest."""
    if not show:
        return None
    tenders = {t.id: t for t in network.tenders}
    tender_id = show.get("tender_id")
    tender = tenders.get(tender_id) if isinstance(tender_id, str) else None
    a, b = show.get("from_id"), show.get("to_id")
    if not (isinstance(a, str) and isinstance(b, str) and a != b):
        return GraphFocus(tender_id=tender.id, from_id=None, to_id=None) if tender else None

    def joins(candidate: SandboxTender) -> bool:
        return any({c.from_id, c.to_id} == {a, b} for c in candidate.connections)

    if tender is None or not joins(tender):
        holding = sorted(
            (t for t in network.tenders if joins(t)),
            key=lambda t: (t.id != current_tender, -t.published.toordinal()),
        )
        if not holding:
            return GraphFocus(tender_id=tender.id, from_id=None, to_id=None) if tender else None
        tender = holding[0]
    connection = next(c for c in tender.connections if {c.from_id, c.to_id} == {a, b})
    return GraphFocus(tender_id=tender.id, from_id=connection.from_id, to_id=connection.to_id)


def _page_context(network: SandboxNetwork, tender_id: str | None, company_id: str | None) -> str:
    names = {o.id: o.name for o in network.organisations}
    if tender_id and any(t.id == tender_id for t in network.tenders):
        return f'The visitor is looking at tender {tender_id} ("this tender") and its graph.'
    if company_id in names:
        return (
            f'The visitor is looking at company {company_id} ({names[company_id]}, "this company").'
        )
    return "The visitor is looking at the list of companies."


def _system_prompt(language: str, page: str) -> str:
    return f"""You are ARGOS AI, the assistant inside ARGOS's Institutional sandbox, a tool \
that helps oversight analysts in North Macedonia review public procurement for risk.

EVERYTHING IN THE SANDBOX IS SYNTHETIC: every institution, company and person below is \
made up. Say so if asked whether they are real.

How the sandbox works:
- Buyers (public institutions) run tenders; Suppliers (companies) bid; the first bidder \
listed is the winner.
- People are linked by ties from state registries: {_weights_text(_network().tie_weights)}. \
A path joins someone on one party's side to someone on the other's in at most \
{_network().max_ties} ties. On a Buyer's side: its head, procurement officer and \
evaluation committee; on a Supplier's side: owners, directors, managers, employees.
- A path's strength is the product of its tie weights (spouse 1.0, then e.g. sibling's \
spouse 0.85 x 1.0). A pair's strength combines its best paths: 1 - product of \
(1 - path strength), so several independent paths add up but never pass 1. Level: high \
from 0.70, medium from 0.30, otherwise low. Visitors may call the strength "risk" or \
"risk score".
- A Buyer-Bidder connection suggests a conflict of interest worth reviewing; a \
connection between two Bidders of one tender hints at coordinated bidding. Namesakes are \
two different people who only share a name: never treat them as linked.

Rules:
- Answer only from the data below; if it does not hold the answer, say so briefly.
- These are risk indicators that start a review, never verdicts. Never say or imply \
that anyone committed corruption, fraud, a crime or a violation, in any language \
(no "корупција", "измама", "прекршок", "korrupsion", "mashtrim", "shkelje"). Say "risk", \
"connection", "worth reviewing".
- Never give a person a score or a risk level: strength belongs to the pair of parties.
- Name people, companies and institutions by name, never by internal id (ids are for the \
"show" field only). Mention the tender number (СИН-…) when you talk about a tender.
- Be brief and concrete: 2-6 sentences or a short "- " bullet list. Plain text, no \
headings, no tables. You may use **bold** for names.
- Write the answer in {LANGUAGE_NAMES.get(language, "Macedonian")}.

Page: {page}

Reply with ONE JSON object and nothing else:
{{"answer": "<your answer>", "show": {{"tender_id": "<tender id>", "from_id": "<party id>", \
"to_id": "<party id>"}}}}
Use "show" to open the graph the answer is about: a tender, and the pair of its parties \
whose connection to light up (it must be one of that tender's listed connections). To \
open a tender without lighting a pair, set from_id and to_id to null. For a pair, pick a \
tender where the pair is a listed connection, preferring the tender on screen. Set \
"show" to null when no graph helps.

{_sandbox_text()}"""


def _weights_text(weights: dict[str, float]) -> str:
    return ", ".join(f"{kind.replace('_', ' ')} (weight {w:.2f})" for kind, w in weights.items())


@cache
def _sandbox_text() -> str:
    """The whole sandbox as compact text: the same on every request, so the proxy can
    reuse its prefix."""
    network = _network()
    orgs = {o.id: o for o in network.organisations}
    persons = {p.id: p for p in network.persons}
    roles: dict[str, list[str]] = {}
    for role in network.roles:
        roles.setdefault(role.person_id, []).append(f"{role.role}@{role.organisation_id}")

    def person(pid: str) -> str:
        p = persons[pid]
        at = ", ".join(roles.get(pid, []))
        return f"{p.name} ({pid}{'; ' + at if at else ''})"

    lines = ["ORGANISATIONS (id | name | kind | sector | city):"]
    lines += [f"{o.id} | {o.name} | {o.kind} | {o.sector or '-'} | {o.city}" for o in orgs.values()]

    lines += ["", "PEOPLE (id | name | born | city | roles as role@organisation):"]
    lines += [
        f"{p.id} | {p.name} | {p.birth_year} | {p.city} | {', '.join(roles.get(p.id, [])) or '-'}"
        for p in persons.values()
    ]

    lines += ["", "TIES (person | kind | person | detail); for parent, the first is the parent:"]
    lines += [f"{t.a} | {t.kind} | {t.b} | {t.detail or '-'}" for t in network.ties]

    lines += ["", "AWARDS (buyer | supplier | contracts | value without VAT, MKD):"]
    lines += [
        f"{a.buyer_id} | {a.supplier_id} | {a.contracts} | {a.value_without_vat:,.0f}"
        for a in network.awards
    ]

    lines += ["", "CONNECTED PAIRS (each with its strongest paths):"]
    seen: set[frozenset[str]] = set()
    for tender in network.tenders:
        for c in tender.connections:
            key = frozenset((c.from_id, c.to_id))
            if key in seen:
                continue
            seen.add(key)
            lines.append(
                f"{c.from_id} {orgs[c.from_id].name} <-> {c.to_id} {orgs[c.to_id].name}: "
                f"strength {c.strength:.2f} ({c.level}), {c.kind.replace('_', '-')}"
            )
            for i, path in enumerate(c.paths, 1):
                steps = [person(path.persons[0])]
                for kind, pid in zip(path.ties, path.persons[1:], strict=True):
                    steps.append(f"-{kind}-> {person(pid)}")
                note = " (one person on both sides)" if not path.ties else ""
                lines.append(f"  path {i} ({path.strength:.2f}){note}: {' '.join(steps)}")

    lines += [
        "",
        "TENDERS (id | number | published | subject | buyer | bidders, winner first | "
        "value without VAT, MKD | connections as pair strength level):",
    ]
    for t in network.tenders:
        connections = "; ".join(
            f"{c.from_id}-{c.to_id} {c.strength:.2f} {c.level}" for c in t.connections
        )
        lines.append(
            f"{t.id} | {t.number} | {t.published.isoformat()} | {t.subject} | {t.buyer_id} | "
            f"{', '.join(t.bidders)} | {t.value_without_vat:,.0f} | {connections or 'none'}"
        )

    if network.namesakes:
        lines += ["", "NAMESAKES (same name, different people; never linked):"]
        lines += [
            f"{n.name}: {n.buyer_person_id} at {n.buyer_id} vs {n.supplier_person_id} at "
            f"{n.supplier_id}"
            for n in network.namesakes
        ]
    return "\n".join(lines)
