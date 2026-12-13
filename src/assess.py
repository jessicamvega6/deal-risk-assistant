# src/assess.py
# The prompt, the output schema, the Claude call, and the checks on what comes back.
import os
import re
from typing import Literal

import anthropic
from anthropic.types import ToolParam, ToolChoiceToolParam
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError

from src.entities import ALL_SIGNALS, ONTOLOGY, deal_header

load_dotenv()

# ---------- 1. The output contract ----------

Signal = Literal[tuple(ALL_SIGNALS)]  # the model may only use signal names from the ontology


class Evidence(BaseModel):
    signal: Signal
    source_id: str  # a doc id we supplied, or "computed" for a computed fact
    quote: str = Field(max_length=300)


class Assessment(BaseModel):
    risk_score: int = Field(ge=0, le=100)
    evidence: list[Evidence]
    summary: str = Field(max_length=600)
    next_step: str = Field(max_length=255)  # matches the 255-character Salesforce field


OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "risk_score": {"type": "integer"},
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "signal": {"type": "string", "enum": ALL_SIGNALS},
                    "source_id": {"type": "string"},
                    "quote": {"type": "string"},
                },
                "required": ["signal", "source_id", "quote"],
                "additionalProperties": False,
            },
        },
        "summary": {"type": "string"},
        "next_step": {"type": "string"},
    },
    "required": ["risk_score", "evidence", "summary", "next_step"],
    "additionalProperties": False,
}

# ---------- 2. The prompt ----------

SIGNAL_GUIDE = "\n".join(
    f"- {name}: {meaning}"
    for group in ONTOLOGY["risk_signals"].values()
    for name, meaning in group.items()
)

SYSTEM = f"""You are a revenue operations analyst assessing B2B deal risk.

Rules:
- Use ONLY the evidence provided. If evidence is thin, say so and score near 50.
- Every evidence item cites a source_id exactly as given in a <doc id="..."> tag,
  or "computed" when it comes from the <computed_facts> block.
- quote is copied word for word from that document (or the computed fact line).
- Label evidence with these signal names only:
{SIGNAL_GUIDE}
- risk_score: 0 = almost certain to close, 100 = almost certain to be lost.
- summary: 2 to 4 sentences naming the main risk and the strongest positive, if any.
- next_step: one concrete action a sales rep can take this week, under 200 characters.
- as_of_date in <computed_facts> is today's date. Compare dates in the notes against it.
- If a note says someone is leaving the Company and that date has passed, treat them as unlikely to answer.
- next_step must name someone the rep can actually reach: another contact on the
  deal, an executive at the account, or the person's named replacement.

Scoring guide:
- Stakeholder risks (NoEconomicBuyer, ChampionLeft) weigh the most.
- Positive signals lower the score but do not cancel a missing decision maker.
- Similar past deals are precedent: if lost deals look like this one, raise the score."""

EXAMPLES = """<examples>
<example>
<computed_facts>
contacts_with_roles: 1
has_economic_buyer: False
days_since_last_activity: 30
computed_signals: NoEconomicBuyer, SingleThreaded, NoRecentActivity
</computed_facts>
<deal>Deal Acme - Data Platform with Acme Corp (Retail). Stage: Proposal/Price Quote. Amount: 90000. Close date: 2026-12-15.</deal>
<evidence>
<doc id="task:EX1">2026-10-01 call with Jo Lin - Pricing: Jo says finance froze new software spend until spring.</doc>
</evidence>
<answer>{"risk_score": 85, "evidence": [{"signal": "BudgetConcern", "source_id": "task:EX1", "quote": "finance froze new software spend until spring"}, {"signal": "NoEconomicBuyer", "source_id": "computed", "quote": "has_economic_buyer: False"}, {"signal": "NoRecentActivity", "source_id": "computed", "quote": "days_since_last_activity: 30"}], "summary": "Budget is frozen until spring and we have no economic buyer engaged. Activity has stopped for a month. Closing this quarter is unlikely.", "next_step": "Ask Jo to set up a 20-minute call with the finance lead to confirm spring budget timing."}</answer>
</example>
<example>
<computed_facts>
contacts_with_roles: 3
has_economic_buyer: True
days_since_last_activity: 4
computed_signals: MultiThreaded
</computed_facts>
<deal>Deal Beta - CRM Rollout with Beta Inc (Finance). Stage: Negotiation/Review. Amount: 50000. Close date: 2026-12-20.</deal>
<evidence>
<doc id="task:EX2">2026-12-01 call with Max Roe - Contract: Max's legal team started review of the order form; no concerns raised.</doc>
</evidence>
<answer>{"risk_score": 20, "evidence": [{"signal": "LegalReviewStarted", "source_id": "task:EX2", "quote": "legal team started review of the order form"}, {"signal": "MultiThreaded", "source_id": "computed", "quote": "contacts_with_roles: 3"}], "summary": "Legal review is under way with no concerns raised, and three contacts including the economic buyer are engaged. The main remaining risk is legal turnaround time.", "next_step": "Send Max a redline-ready copy and agree a target signature date before Dec 20."}</answer>
</example>
</examples>"""


def build_message(opp, facts, deal_docs, similar, hide_outcome=False):
    fact_lines = "\n".join(
        f"{k}: {', '.join(v) if isinstance(v, list) else v}" for k, v in facts.items())
    evidence = "\n".join(f'<doc id="{d["id"]}">{d["text"]}</doc>' for d in deal_docs)
    precedent = "\n".join(f'<doc id="{d["id"]}">{d["text"]}</doc>' for d in similar)
    return f"""{EXAMPLES}

Now assess this deal. Answer with the JSON object only.

<computed_facts>
{fact_lines}
</computed_facts>
<deal>{deal_header(opp, hide_outcome)}</deal>
<evidence>
{evidence or "(no logged activity)"}
</evidence>
<similar_past_deals>
{precedent or "(none)"}
</similar_past_deals>"""


# ---------- 3. Checks on the answer ----------

def _norm(text):
    return re.sub(r"\s+", " ", text).strip().lower()


def check_citations(assessment, deal_docs, facts):
    """Every cited source must exist, and every quote must really appear in it."""
    by_id = {d["id"]: d["text"] for d in deal_docs}
    problems = []
    for e in assessment.evidence:
        if e.source_id == "computed":
            if e.signal not in facts["computed_signals"]:
                problems.append(f"{e.signal} cited as computed but it is not a computed signal")
            continue
        if e.source_id not in by_id:
            problems.append(f"source_id {e.source_id} was not in the evidence")
        elif _norm(e.quote) not in _norm(by_id[e.source_id]):
            problems.append(f"quote not found in {e.source_id}: {e.quote!r}")
    return problems


# ---------- 4. The Claude call ----------

client = None


def _client():
    global client
    if client is None:
        client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
    return client


def call_claude(message, model=None):
    """Send the prompt; return Claude's JSON reply as text, plus token usage."""
    resp = _client().messages.create(
        model=model or os.environ["CLAUDE_MODEL"],
        max_tokens=1500,
        system=SYSTEM,
        messages=[{"role": "user", "content": message}],
        output_config={"format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
    )
    text = next(block.text for block in resp.content if block.type == "text")
    return text, resp.usage


def assess(opp, facts, deal_docs, similar, hide_outcome=False):
    """Ask Claude, validate, check citations. One retry with the error shown to the model."""
    message = build_message(opp, facts, deal_docs, similar, hide_outcome)
    for attempt in (1, 2):
        text, usage = call_claude(message)
        try:
            result = Assessment.model_validate_json(text)
            problems = check_citations(result, deal_docs, facts)
        except ValidationError as err:
            problems = [str(err)]
        if not problems:
            return result, usage
        if attempt == 1:
            message += ("\n\nYour previous answer failed these checks:\n- " + "\n- ".join(problems)
                        + "\nAnswer again, fixing them.")
    raise ValueError(f"Assessment for {opp['Name']} failed checks twice: {problems}")


if __name__ == "__main__":
    from src.crm_data import load_all
    from src.entities import build_docs, computed_facts
    from src.index import Retriever
    from src.sf_client import SalesforceClient

    data = load_all(SalesforceClient())
    retriever = Retriever(build_docs(data))
    opp = next(o for o in data["opportunities"] if o["Name"].endswith("Fleet Tracking Expansion"))
    facts = computed_facts(opp, data)
    deal_docs, similar = retriever.retrieve(opp)
    result, usage = assess(opp, facts, deal_docs, similar)
    print(result.model_dump_json(indent=2))
    print(f"\nTokens: {usage.input_tokens} in, {usage.output_tokens} out")