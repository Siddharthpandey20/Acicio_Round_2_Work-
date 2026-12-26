"""Create a TMS sandbox tenant and print the response. Keep the key out of git.

    python scripts/create_tenant.py
    python scripts/create_tenant.py --webhook https://your-host/api/webhooks/tms/<WEBHOOK_SECRET>
"""

import argparse
import json
import os
import uuid

import httpx

BASE = os.getenv("TMS_BASE_URL", "https://em6eedf3kv.ap-south-1.awsapprunner.com")

args = argparse.ArgumentParser(description=__doc__)
args.add_argument("--webhook", help="register this URL for the existing TMS_API_KEY instead")
opt = args.parse_args()
if opt.webhook:
    res = httpx.post(
        f"{BASE}/v1/webhooks",
        json={"url": opt.webhook},
        headers={"Authorization": f"Bearer {os.environ['TMS_API_KEY']}", "Idempotency-Key": uuid.uuid5(uuid.NAMESPACE_URL, opt.webhook).hex},
        timeout=30,
    )
else:
    res = httpx.post(f"{BASE}/v1/sandbox/tenants", json={"name": "Dellivery Rescue Desk"}, timeout=30)
print(res.status_code, json.dumps(res.json(), indent=2))
