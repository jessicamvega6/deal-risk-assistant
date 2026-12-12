# scripts/wipe.py
# Deletes ALL Tasks, Opportunities, Contacts and Accounts in the org, so seed.py can start clean.
# Deleted records go to the Salesforce Recycle Bin for 15 days.
#   python -m scripts.wipe
import requests

from src.sf_client import SalesforceClient

# Order matters: children before parents. Deleting an Opportunity also deletes its contact roles.
OBJECTS = ["Task", "Opportunity", "Contact", "Account"]


def delete_all(sf, sobject):
    ids = [r["Id"] for r in sf.query(f"SELECT Id FROM {sobject}")]
    deleted = 0
    for start in range(0, len(ids), 200):  # the API deletes up to 200 records per call
        batch = ids[start:start + 200]
        resp = requests.delete(f"{sf.data_url}/composite/sobjects", headers=sf.headers,
                               params={"ids": ",".join(batch), "allOrNone": "false"}, timeout=60)
        if resp.status_code != 200:
            raise RuntimeError(f"Salesforce returned {resp.status_code}: {resp.text}")
        for result in resp.json():
            if result["success"]:
                deleted += 1
            else:
                print(f"  could not delete {sobject} {result['id']}: {result['errors']}")
    print(f"{sobject:12} deleted {deleted} of {len(ids)}")


def main():
    sf = SalesforceClient()
    print(f"This deletes every Task, Opportunity, Contact and Account in {sf.base}")
    if input("Type DELETE to continue: ").strip() != "DELETE":
        print("Cancelled. Nothing was deleted.")
        return
    for sobject in OBJECTS:
        delete_all(sf, sobject)


if __name__ == "__main__":
    main()