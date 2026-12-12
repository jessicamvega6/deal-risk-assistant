# scripts/seed.py
# Loads the demo dataset into Salesforce. Safe to re-run: it reuses Accounts and
# Contacts that already exist (matched by name) and skips Opportunities that already exist.
from src.sf_client import SalesforceClient

ACCOUNTS = {  # key: (Account Name, Industry)
    "northwind": ("Northwind Logistics", "Transportation"),
    "bluepeak": ("Bluepeak Health", "Healthcare"),
    "corvid": ("Corvid Software", "Technology"),
    "harbor": ("Harbor Mutual Insurance", "Insurance"),
}

CONTACTS = {  # key: (account key, First Name, Last Name, Title)
    "dana": ("northwind", "Dana", "Ruiz", "VP Operations"),
    "marcus": ("northwind", "Marcus", "Lee", "CFO"),
    "priya": ("bluepeak", "Priya", "Shah", "Director of IT"),
    "tom": ("bluepeak", "Tom", "Becker", "CFO"),
    "alex": ("corvid", "Alex", "Kim", "Head of RevOps"),
    "sam": ("corvid", "Sam", "Ortiz", "CEO"),
    "linda": ("harbor", "Linda", "Park", "VP Claims"),
    "raj": ("harbor", "Raj", "Patel", "Procurement Manager"),
}

# (account, name, stage, amount, close date,
#  [(contact, role, is_primary)],
#  [(call date, contact, subject, note)])
DEALS = [
    ("northwind", "Northwind - Fleet Tracking Expansion", "Negotiation/Review", 120000, "2026-12-31",
     [("dana", "Business User", True)],
     [("2026-10-20", "dana", "Demo follow-up", "Dana loved the live tracking demo and wants it for all 400 trucks."),
      ("2026-11-12", "dana", "Pricing call", "Dana says a competitor offered a 20% discount. She still prefers us but needs a better number."),
      ("2026-11-30", "dana", "Budget update", "Dana relayed that Marcus (CFO) wants to push this budget to next fiscal year. We have not spoken to Marcus directly.")]),
    ("northwind", "Northwind - Driver App Pilot", "Qualification", 25000, "2027-02-15",
     [("dana", "Business User", True), ("marcus", "Economic Buyer", False)],
     [("2026-11-18", "dana", "Discovery call", "Drivers struggle with paper logs. Dana wants a 20-driver pilot in Q1."),
      ("2026-12-03", "marcus", "CFO intro", "Marcus joined; supportive of a small pilot and has discretionary budget for it.")]),
    ("bluepeak", "Bluepeak - EHR Integration", "Proposal/Price Quote", 210000, "2027-01-31",
     [("priya", "Decision Maker", True)],
     [("2026-10-08", "priya", "Proposal review", "Priya is championing the proposal internally and is positive on scope."),
      ("2026-10-29", "priya", "Check-in", "Priya mentioned she has accepted a role at another company and leaves end of November. Her replacement is not named yet."),
      ("2026-11-05", "priya", "Handoff attempt", "Asked Priya to introduce the incoming IT lead. No reply since.")]),
    ("bluepeak", "Bluepeak - Analytics Add-on", "Value Proposition", 40000, "2027-03-15",
     [("tom", "Economic Buyer", True), ("priya", "Evaluator", False)],
     [("2026-11-20", "tom", "ROI discussion", "Tom asked for an ROI model and said budget is already set aside for analytics."),
      ("2026-12-04", "tom", "Legal kickoff", "Tom sent our MSA to their legal team; legal review started, tone positive.")]),
    ("corvid", "Corvid - RevOps Platform", "Negotiation/Review", 95000, "2026-12-20",
     [("alex", "Decision Maker", True), ("sam", "Economic Buyer", False)],
     [("2026-10-15", "sam", "Exec alignment", "Sam (CEO) sponsors the project and wants it live before the new fiscal year."),
      ("2026-11-10", "alex", "Procurement", "Procurement is asking for a 15% discount. Close date moved from November to December."),
      ("2026-12-01", "alex", "Legal", "Legal review started; Alex expects redlines within a week.")]),
    ("harbor", "Harbor - Claims Automation", "Perception Analysis", 150000, "2027-01-15",
     [("raj", "Evaluator", True)],
     [("2026-11-06", "raj", "Vendor comparison", "Raj is comparing three vendors on price. Asked to include Linda (VP Claims); Raj said she is too busy."),
      ("2026-11-25", "raj", "Follow-up", "Second meeting with Raj only. No one from the claims team has attended.")]),
    ("corvid", "Corvid - Data Warehouse Migration", "Closed Lost", 80000, "2026-10-31",
     [("alex", "Decision Maker", True)],
     [("2026-08-14", "alex", "Scoping", "Alex likes the plan but has not involved anyone with budget authority."),
      ("2026-09-22", "alex", "Budget news", "Alex says data budgets are frozen until next year. Hard to get time with him since.")]),
    ("harbor", "Harbor - Policy Portal Redesign", "Closed Lost", 60000, "2026-09-30",
     [("raj", "Evaluator", True)],
     [("2026-08-05", "raj", "Pricing", "Raj says a competitor quoted 30% lower. Only Raj has attended meetings."),
      ("2026-09-10", "raj", "Final round", "Raj asked for a final price; we held firm.")]),
    ("bluepeak", "Bluepeak - Patient Scheduling", "Closed Won", 70000, "2026-08-31",
     [("tom", "Economic Buyer", True), ("priya", "Decision Maker", False)],
     [("2026-07-10", "tom", "Budget approval", "Tom approved the budget after the ROI review."),
      ("2026-08-12", "priya", "Legal complete", "Legal review complete; Priya and Tom both on the signing call.")]),
    ("northwind", "Northwind - Route Optimization", "Closed Won", 55000, "2026-10-15",
     [("marcus", "Economic Buyer", True), ("dana", "Business User", False)],
     [("2026-09-02", "dana", "Pilot results", "Pilot cut fuel costs 8% on test routes; Dana presenting to Marcus."),
      ("2026-09-25", "marcus", "Exec review", "Marcus sponsored the rollout and asked for paperwork this quarter.")]),
]


def soql_str(value):
    """Quote a value for SOQL, escaping backslashes and single quotes."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def find_one(sf, soql):
    rows = sf.query(soql)
    return rows[0]["Id"] if rows else None


def main():
    sf = SalesforceClient()

    acct_ids = {}
    for key, (name, industry) in ACCOUNTS.items():
        existing = find_one(sf, f"SELECT Id FROM Account WHERE Name = {soql_str(name)} LIMIT 1")
        acct_ids[key] = existing or sf.create("Account", {"Name": name, "Industry": industry})
        print("account ", "reused " if existing else "created", name)

    con_ids = {}
    for key, (acct, first, last, title) in CONTACTS.items():
        existing = find_one(sf, f"SELECT Id FROM Contact WHERE FirstName = {soql_str(first)} "
                                f"AND LastName = {soql_str(last)} AND AccountId = {soql_str(acct_ids[acct])} LIMIT 1")
        con_ids[key] = existing or sf.create("Contact", {
            "AccountId": acct_ids[acct], "FirstName": first, "LastName": last, "Title": title})
        print("contact ", "reused " if existing else "created", first, last)

    for acct, name, stage, amount, close, roles, notes in DEALS:
        if find_one(sf, f"SELECT Id FROM Opportunity WHERE Name = {soql_str(name)} LIMIT 1"):
            print("deal     skipped", name, "(already exists)")
            continue
        opp_id = sf.create("Opportunity", {
            "AccountId": acct_ids[acct], "Name": name, "StageName": stage,
            "Amount": amount, "CloseDate": close})
        for contact, role, primary in roles:
            sf.create("OpportunityContactRole", {
                "OpportunityId": opp_id, "ContactId": con_ids[contact],
                "Role": role, "IsPrimary": primary})
        for date, contact, subject, note in notes:
            sf.create("Task", {
                "WhatId": opp_id, "WhoId": con_ids[contact], "Subject": subject,
                "Description": note, "ActivityDate": date,
                "Status": "Completed"})
        print("deal     created", name, f"({len(roles)} roles, {len(notes)} calls)")


if __name__ == "__main__":
    main()