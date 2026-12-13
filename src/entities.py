import json
from datetime import date
from pathlib import Path

ONTOLOGY = json.loads((Path(__file__).parent.parent / "ontology" / "deal_ontology.json").read_text())
ALL_SIGNALS = [s for group in ONTOLOGY["risk_signals"].values() for s in group]
NO_ACTIVITY_DAYS = 21

def deal_header(opp, hide_outcome=False):
    """One-paragraph description of a deal. hide_outcome removes Closed Won/Lost (used in evals)."""
    acct = opp.get("Account") or {}
    stage = "(hidden for evaluation)" if hide_outcome else opp["StageName"]
    text = (f"Deal {opp['Name']} with {acct.get('Name')} ({acct.get('Industry')}). "
            f"Stage: {stage}. Amount: {opp.get('Amount')}. Close date: {opp['CloseDate']}.")
    if opp.get("Description"):
        text += " " + opp["Description"]
    return text


def tasks_for(opp, tasks):
    """This deal's activities. For closed deals, only activity before the close date
    (so a post-close note like 'they signed with a competitor' can't leak the outcome)."""
    mine = [t for t in tasks if t["WhatId"] == opp["Id"] and t.get("Description")]
    if opp["IsClosed"]:
        mine = [t for t in mine if t["ActivityDate"] and t["ActivityDate"] < opp["CloseDate"]]
    return mine

def build_docs(data):
    """One document per fact. Every document carries the Opportunity Id it belongs to."""
    docs = []
    for opp in data["opportunities"]:
        docs.append({"id": f"opp:{opp['Id']}", "type": "Opportunity", "opp_id": opp["Id"],
                     "is_closed": opp["IsClosed"], "text": deal_header(opp)})
        for t in tasks_for(opp, data["tasks"]):
            who = (t.get("Who") or {}).get("Name", "unknown contact")
            docs.append({"id": f"task:{t['Id']}", "type": "Activity", "opp_id": opp["Id"],
                         "subject": t["Subject"],
                         "text": f"{t['ActivityDate']} call with {who} - {t['Subject']}: {t['Description']}"})
    for r in data["roles"]:
        contact = r.get("Contact") or {}
        primary = " (primary contact)" if r["IsPrimary"] else ""
        docs.append({"id": f"role:{r['OpportunityId']}:{r['ContactId']}", "type": "ContactRole",
                     "opp_id": r["OpportunityId"],
                     "text": f"{contact.get('Name')} ({contact.get('Title')}) is {r['Role']} on this deal{primary}."})
    return docs

def computed_facts(opp, data, today=None):
    """Signals that come straight from the data, no AI needed."""
    roles = [r for r in data["roles"] if r["OpportunityId"] == opp["Id"]]
    activities = tasks_for(opp, data["tasks"])
    # For a closed deal, measure recency as of its close date; for an open deal, as of today.
    as_of = date.fromisoformat(opp["CloseDate"]) if opp["IsClosed"] else (today or date.today())
    dates = [date.fromisoformat(t["ActivityDate"]) for t in activities if t["ActivityDate"]]
    days_since = (as_of - max(dates)).days if dates else None


    facts = {
        "contacts_with_roles": len(roles),
        "has_economic_buyer": any(r["Role"] == "Economic Buyer" for r in roles),
        "days_since_last_activity": days_since,
        "as_of_date":as_of.isoformat()
    }

    # Days since we last logged a call with each contact on this deal
    last_call = {}
    for t in activities:
        who = (t.get("Who") or {}).get("Name")
        if who and t["ActivityDate"]:
            act_date = date.fromisoformat(t["ActivityDate"])
            last_call[who] = max(last_call.get(who, act_date), act_date)

    facts["days_since_last_call_by_contact"] = {
        name: (as_of - d).days for name, d in last_call.items()}

    signals = []
    if not facts["has_economic_buyer"]:
        signals.append("NoEconomicBuyer")
    if len(roles) <= 1:
        signals.append("SingleThreaded")
    else:
        signals.append("MultiThreaded")
    if days_since is None or days_since > NO_ACTIVITY_DAYS:
        signals.append("NoRecentActivity")
    facts["computed_signals"] = signals
    return facts


if __name__ == "__main__":
    from src.crm_data import load_all
    from src.sf_client import SalesforceClient

    data = load_all(SalesforceClient())
    docs = build_docs(data)
    print(f"Built {len(docs)} documents\n")
    opp = next(o for o in data["opportunities"] if o["Name"].endswith("Fleet Tracking Expansion"))
    print("Documents for", opp["Name"])
    for d in docs:
        if d["opp_id"] == opp["Id"]:
            print(f"  [{d['type']}] {d['text']}")
    print("\nComputed facts:", computed_facts(opp, data))