# evals/run_evals.py
# Scores the pipeline against hand-labeled answers. Never writes to Salesforce.
#   python -m evals.run_evals                 run all golden deals once
#   python -m evals.run_evals --k-notes 1     make retrieval harder (keeps only the top note)
import argparse
import json
import os
from datetime import datetime
from pathlib import Path
from statistics import mean

from src.crm_data import load_all
from src.entities import build_docs, computed_facts
from src.index import Retriever
from src.sf_client import SalesforceClient
from src.assess import Assessment, SIGNAL_GUIDE, _client, assess, build_message

HERE = Path(__file__).parent

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"score": {"type": "integer"}, "reason": {"type": "string"}},
    "required": ["score", "reason"],
    "additionalProperties": False,
}

JUDGE_RUBRIC = """You grade a sales deal risk assessment written by another AI.
Score 1 to 5:
5 = names the main risk, backs it with specific evidence, next step is concrete and fits the risk.
3 = broadly right but vague, or misses an important risk.
1 = wrong, unsupported by the evidence, or generic.
Judge only against the evidence shown."""


def band(score):
    return "high" if score >= 70 else "medium" if score >= 40 else "low"


def judge(evidence_text, result: Assessment):
    resp = _client().messages.create(
        model=os.environ.get("JUDGE_MODEL"),
        max_tokens=2000,
        system=JUDGE_RUBRIC,
        messages=[{"role": "user", "content":
                   f"<evidence>\n{evidence_text}\n</evidence>\n<assessment>\n{result.model_dump_json(indent=2)}\n</assessment>"}],
        output_config={"format": {"type": "json_schema", "schema": JUDGE_SCHEMA}},
    )
    return json.loads(next(b.text for b in resp.content if b.type == "text"))


def prf(expected, found):
    expected, found = set(expected), set(found)
    hits = len(expected & found)
    precision = hits / len(found) if found else 0.0
    recall = hits / len(expected) if expected else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--k-notes", type=int, default=6)
    args = parser.parse_args()

    golden = json.loads((HERE / "golden_set.json").read_text())
    data = load_all(SalesforceClient())
    retriever = Retriever(build_docs(data))
    by_name = {o["Name"]: o for o in data["opportunities"]}

    rows = []
    for case in golden:
        opp = by_name.get(case["name"])
        if opp is None:
            print(f"SKIP  {case['name']}: not found in Salesforce")
            continue
        facts = computed_facts(opp, data)
        deal_docs, similar = retriever.retrieve(opp, k_notes=args.k_notes)
        retrieved_subjects = {d.get("subject") for d in deal_docs if d["type"] == "Activity"}
        retrieval_recall = (sum(s in retrieved_subjects for s in case["relevant_notes"])
                            / len(case["relevant_notes"]))
        row = {"name": case["name"], "outcome": case.get("outcome"), "retrieval_recall": retrieval_recall}
        try:
            result, _ = assess(opp, facts, deal_docs, similar, hide_outcome=opp["IsClosed"])
        except Exception as err:  # layer 1 failure: invalid output or bad citations twice
            row.update(contract_ok=False, error=str(err))
            rows.append(row)
            print(f"FAIL  {case['name']}: {err}")
            continue
        p, r, f1 = prf(case["expected_signals"], [e.signal for e in result.evidence])

        # Exactly what Claude saw, minus the few-shot examples
        full_prompt = build_message(opp, facts, deal_docs, similar, hide_outcome=opp["IsClosed"])
        evidence_text = full_prompt.split("Now assess this deal.", 1)[1]

        grade = judge(evidence_text, result)
        row.update(contract_ok=True, risk_score=result.risk_score,
                   band_ok=band(result.risk_score) in case["bands"],
                   signal_precision=p, signal_recall=r, signal_f1=f1,
                   judge_score=grade["score"], judge_reason=grade["reason"])
        rows.append(row)
        print(f"{case['name']:40} risk={result.risk_score:3d} band_ok={row['band_ok']!s:5} "
              f"F1={f1:.2f} judge={grade['score']} recall@k={retrieval_recall:.2f}")

    ok = [r for r in rows if r["contract_ok"]]
    lost = [r["risk_score"] for r in ok if r["outcome"] == "lost"]
    won = [r["risk_score"] for r in ok if r["outcome"] == "won"]
    summary = {
        "prompt_version": os.environ.get("PROMPT_VERSION", "v1"),
        "model": os.environ["CLAUDE_MODEL"],
        "k_notes": args.k_notes,
        "cases": len(rows),
        "contract_pass_rate": len(ok) / len(rows) if rows else 0,
        "retrieval_recall": mean(r["retrieval_recall"] for r in rows) if rows else 0,
        "signal_f1": mean(r["signal_f1"] for r in ok) if ok else 0,
        "band_accuracy": mean(r["band_ok"] for r in ok) if ok else 0,
        "judge_avg": mean(r["judge_score"] for r in ok) if ok else 0,
        "lost_avg_risk": mean(lost) if lost else None,
        "won_avg_risk": mean(won) if won else None,
    }
    print("\nSUMMARY")
    for k, v in summary.items():
        print(f"  {k:20} {round(v, 2) if isinstance(v, float) else v}")

    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = out_dir / f"{summary['prompt_version']}-{stamp}.json"
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2))
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()