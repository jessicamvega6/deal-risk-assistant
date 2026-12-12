import os
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

from src.auth import get_token

load_dotenv()


class SalesforceClient:
    def __init__(self):
        self.token, self.base = get_token() #explain this line
        self.headers = {"Authorization": f"Bearer {self.token}"}
        self.sf_api_version = os.environ["SF_API_VERSION"]
        self.data_url = f"{self.base}/services/data/{self.sf_api_version}"

    def query(self, soql):
        """Run a SOQL query and return every record, following pagination."""
        resp = requests.get(f"{self.data_url}/query", headers=self.headers,
                            params={"q": soql}, timeout=30)
        self._check(resp)
        body = resp.json()
        records = body["records"]
        while not body["done"]:
            response = requests.get(self.base + body["nextRecordsUrl"], headers=self.headers, timeout=30)
            response.raise_for_status()
            body = response.json()
            records += body["records"]
        return records

    def create(self, sobject, fields):
        """Create one record and return its new Id."""
        resp = requests.post(f"{self.data_url}/sobjects/{sobject}/", headers=self.headers,
                             json=fields, timeout=30)
        self._check(resp, expected=201) #what happens if you call .json on resp
        return resp.json()["id"]

    def update(self, sobject, record_id, fields):
        """Update one record. Salesforce answers 204 with an empty body on success."""
        resp = requests.patch(f"{self.data_url}/sobjects/{sobject}/{record_id}",
                              headers=self.headers, json=fields, timeout=30)
        self._check(resp, expected=204)

    def update_opportunity_ai_fields(self, opp_id, assessment):
        self.update("Opportunity", opp_id, {
            "AI_Risk_Score__c": assessment.risk_score,
            "AI_Risk_Summary__c": assessment.summary,
            "AI_Next_Step__c": assessment.next_step,
            "AI_Last_Run__c": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        })

    @staticmethod
    def _check(resp, expected=200):
        if resp.status_code != expected:
            # Salesforce errors are a list like [{"message": ..., "errorCode": ...}]
            raise RuntimeError(f"Salesforce returned {resp.status_code}: {resp.text}")

if __name__ == "__main__":
    sf = SalesforceClient()
    for o in sf.query("SELECT Id, Name, StageName FROM Opportunity"):
        print(o["Name"], "-", o["StageName"])