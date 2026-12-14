# src/api.py
# A small web API so Salesforce (a Flow) and n8n can trigger scoring over HTTP.
#   uvicorn src.api:app --port 8000
import os

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from src.pipeline import score_deals

load_dotenv()
app = FastAPI()


def check_secret(secret):
    if secret != os.environ["WEBHOOK_SECRET"]:
        raise HTTPException(status_code=401, detail="bad secret")


@app.get("/health")
def health():
    return {"ok": True}


class ScoreRequest(BaseModel):
    opp_id: str


def _score(opp_id):
    results = score_deals(opp_ids={opp_id})
    if opp_id not in results:
        raise HTTPException(status_code=404, detail="not an open opportunity, or scoring failed (see server log)")
    return {"opp_id": opp_id, "risk_score": results[opp_id].risk_score}


@app.post("/score/{opp_id}")  # handy for testing with curl
def score_by_path(opp_id: str, x_webhook_secret: str = Header(default="")):
    check_secret(x_webhook_secret)
    return _score(opp_id)


@app.post("/score")  # what the Salesforce Flow calls: body {"opp_id": "006..."}
def score_by_body(req: ScoreRequest, x_webhook_secret: str = Header(default="")):
    check_secret(x_webhook_secret)
    return _score(req.opp_id)


@app.post("/score-all")
def score_all(x_webhook_secret: str = Header(default="")):
    check_secret(x_webhook_secret)
    results = score_deals()
    return {"scored": len(results)}