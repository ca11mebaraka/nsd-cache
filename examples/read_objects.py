"""Read one page from the local cache using NAUMEN_CACHE_TOKEN."""

import json
import os
from urllib.parse import quote

import httpx

entity = os.environ.get("NAUMEN_CACHE_ENTITY", "requests")
token = os.environ["NAUMEN_CACHE_TOKEN"]
with httpx.Client(trust_env=False, timeout=10.0) as client:
    response = client.get(
        f"http://127.0.0.1:8876/api/v1/entities/{quote(entity, safe='')}/objects",
        params={"limit": 50},
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    print(json.dumps(response.json(), ensure_ascii=False, indent=2))
