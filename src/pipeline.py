# src/pipeline.py
# End to end: pull CRM data -> build documents -> retrieve -> assess -> write back.
#   python -m src.pipeline                  score every open deal and write to Salesforce
#   python -m src.pipeline --dry-run        score but don't write
#   python -m src.pipeline --opp 006XXXX    score just one deal
import argparse
import logging

from src.assess import assess
from src.crm_data import load_all
from src.entities import build_docs, computed_facts
from src.index import Retriever
from src.sf_client import SalesforceClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("pipeline")


def score_deals(opp_ids=None, write=True):
    sf = SalesforceClient()
    data = load_all(sf)
    retriever = Retriever(build_docs(data))
    targets = [o for o in data["opportunities"]
               if not o["IsClosed"] and (opp_ids is None or o["Id"] in opp_ids)]
    results = {}
    for opp in targets:
        try:  # one bad deal must not stop the batch
            facts = computed_facts(opp, data)
            deal_docs, similar = retriever.retrieve(opp)
            result, usage = assess(opp, facts, deal_docs, similar)
            if write:
                sf.update_opportunity_ai_fields(opp["Id"], result)
            results[opp["Id"]] = result
            log.info("scored %-40s risk=%3d tokens_in=%d", opp["Name"], result.risk_score, usage.input_tokens)
        except Exception:
            log.exception("failed on %s (%s)", opp["Name"], opp["Id"])
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="don't write to Salesforce")
    parser.add_argument("--opp", help="score only this Opportunity Id")
    args = parser.parse_args()
    results = score_deals(opp_ids={args.opp} if args.opp else None, write=not args.dry_run)
    if args.dry_run:
        for r in results.values():
            print(r.model_dump_json(indent=2))