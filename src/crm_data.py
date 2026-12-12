from src.sf_client import SalesforceClient

OPP_SQL = """
SELECT Id, Name, StageName, Amount, CloseDate, Probability, Description,
       IsClosed, IsWon, AccountId, Account.Name, Account.Industry
FROM Opportunity
"""

CONTACT_SQL= """
SELECT Id, Name, Title, AccountId 
FROM Contact
"""


CONTACT_ROLE_SQL = """
SELECT OpportunityId, ContactId, Contact.Name, Contact.Title, Role, IsPrimary
FROM OpportunityContactRole
"""

TASK_SOQL = """
SELECT Id, Subject, Description, ActivityDate, WhatId, WhoId, Who.Name
FROM Task
WHERE WhatId != null
ORDER BY ActivityDate
"""


def load_all(sf):
    """Return a dict with lists of opportunities, contacts, roles and tasks."""
    tasks = sf.query(TASK_SOQL)
    # WhatId can point at an Opportunity (Id starts 006), an Account (001), a Case (500)...
    # Keep only tasks attached to Opportunities.
    tasks = [t for t in tasks if t["WhatId"].startswith("006")]
    return {
        "opportunities": sf.query(OPP_SQL),
        "contacts": sf.query(CONTACT_SQL),
        "roles": sf.query(CONTACT_ROLE_SQL),
        "tasks": tasks,
    }


if __name__ == "__main__":
    data = load_all(SalesforceClient())
    for kind, rows in data.items():
        print(f"{kind:14} {len(rows)}")
    first = data["opportunities"][0]
    print("\nExample opportunity record:")
    print(first)