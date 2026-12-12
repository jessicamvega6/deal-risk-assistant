# auth.py
import os
import requests
from dotenv import load_dotenv

load_dotenv()  # reads SF_DOMAIN, SF_CLIENT_ID, SF_CLIENT_SECRET from .env


def get_token():
    resp = requests.post(
        f"{os.environ['SF_DOMAIN']}/services/oauth2/token",
        data={
            "grant_type": "client_credentials",
            "client_id": os.environ["SF_CLIENT_ID"],
            "client_secret": os.environ["SF_CLIENT_SECRET"],
        },
        timeout=30,
    )
    if resp.status_code != 200:
        print("Token request failed:", resp.status_code, resp.text)
        resp.raise_for_status()
    body = resp.json()
    return body["access_token"], body["instance_url"]


if __name__ == "__main__":
    token, base = get_token()
    print("Got a token. Instance URL:", base)
    versions = requests.get(
        f"{base}/services/data/",
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    ).json()
    print("Newest API version:", versions[-1]["version"])