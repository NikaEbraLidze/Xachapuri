"""Run an isolated MCP -> agent -> VeriGuard -> Stripe TEST payment and no-pay case.

Requires local sk_test_ credentials. Creates one real Stripe sandbox PaymentIntent.
Services use ports 8100, 8103, 8104 and 8110; existing services are left running.
"""

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]


async def verify():
    folder = ROOT / ".data" / f"ladder-verify-{uuid4().hex[:8]}"
    folder.mkdir(parents=True)
    env = {
        **os.environ,
        "PAYMENT_PROVIDER": "stripe",
        "MANDATE_BACKEND": "bank_managed",
        "APP_ENV": "test",
        "STRIPE_TEST_AUTOPAY_ENABLED": "true",
        "OFFER_LADDER_ENABLED": "true",
        "OFFER_LADDER_ARRIVAL_SECONDS": "1.2" if "--serve-only" in sys.argv else "0.05",
        "AGENT_MODE": "deterministic",
        "AGENT_SCREEN_MODE": "local",
        "GAIA_DATABASE_PATH": str(folder / "gaia.sqlite3"),
        "MERCHANT_DB_PATH": str(folder / "merchant.sqlite3"),
        "MERCHANT_PUBLIC_API_ENABLED": "false",
        "PAYMENT_SERVICE_URL": "http://127.0.0.1:8110",
        "VERIGUARD_BASE_URL": "http://127.0.0.1:8100",
        "MERCHANT_MCP_URL": "http://127.0.0.1:8104/mcp",
    }
    processes = []
    logs = []
    try:
        for module, port in [
            ("services.payments.main:app", 8110),
            ("services.gatekeeper.main:app", 8100),
            ("services.merchant.main:app", 8104),
            ("services.agent.main:app", 8103),
        ]:
            log = (folder / f"{port}.log").open("w", encoding="utf-8")
            logs.append(log)
            processes.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        module,
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(port),
                    ],
                    cwd=ROOT,
                    env=env,
                    stdout=log,
                    stderr=log,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            )
        async with httpx.AsyncClient(timeout=90) as client:
            for port in (8110, 8100, 8104, 8103):
                until = time.monotonic() + 45
                while True:
                    try:
                        health = await client.get(f"http://127.0.0.1:{port}/health")
                        health.raise_for_status()
                        break
                    except httpx.HTTPError:
                        if time.monotonic() > until:
                            raise RuntimeError(f"Service {port} did not start; see {folder}")
                        await asyncio.sleep(0.3)
            print("Isolated services ready; exercising real MCP and Stripe test API", flush=True)
            if "--serve-only" in sys.argv:
                print("Serving isolated test stack until stopped", flush=True)
                while True:
                    await asyncio.sleep(1)
            catalog = (
                await client.get("http://127.0.0.1:8103/v1/agent/offer-ladder/catalog")
            ).json()["offers"]
            assert len(catalog) == 60
            reports = []
            for cap in (15000, 13000):
                run_id = str(uuid4())
                order_id = f"ladder-{run_id}"
                grant = dict(
                    mandate_id=f"mandate-{run_id}",
                    version=1,
                    principal_type="customer",
                    principal_id="ladder-test-customer",
                    agent_id="gaia-shopper-demo",
                    currency="GEL",
                    allowed_merchants=list({o["merchant_id"] for o in catalog}),
                    allowed_skus=list({o["sku"] for o in catalog}),
                    allowed_routes=["stripe"],
                    max_order_minor=cap,
                    daily_order_limit=1,
                    daily_spend_limit_minor=cap,
                    expires_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                )
                r = await client.post("http://127.0.0.1:8100/v1/mandates", json=grant)
                r.raise_for_status()
                events = []
                async with client.stream(
                    "POST",
                    "http://127.0.0.1:8103/v1/agent/offer-ladder/run",
                    json=dict(
                        run_id=run_id,
                        mandate_id=grant["mandate_id"],
                        model_id="ssd-1tb",
                        cap_minor=cap,
                    ),
                ) as r:
                    r.raise_for_status()
                    async for line in r.aiter_lines():
                        if line:
                            events.append(json.loads(line))
                final = events[-1]
                print(
                    f"Cap {cap // 100} GEL: {final['type']}; "
                    f"payment attempts={final.get('payment_calls')}",
                    flush=True,
                )
                if cap == 15000:
                    assert final["type"] == "receipt" and final["verified"], final
                    assert final["receipt"]["order"]["total_minor"] == 13500
                    assert final["receipt"]["provider_reference"].startswith("pi_")
                    final["receipt"].pop(
                        "checkout_url", None
                    )  # scoped invoice token is not a report artifact
                else:
                    assert final == {"type": "no_qualifying_offer", "payment_calls": 0}, final
                    r = await client.get(f"http://127.0.0.1:8110/v1/orders/{order_id}")
                    assert r.status_code == 404
                reports.append(dict(cap_minor=cap, order_id=order_id, events=events))
                # Duplicate stream requests must never trigger another payment.
                duplicate = await client.post(
                    "http://127.0.0.1:8103/v1/agent/offer-ladder/run",
                    json=dict(
                        run_id=run_id,
                        mandate_id=grant["mandate_id"],
                        model_id="ssd-1tb",
                        cap_minor=cap,
                    ),
                )
                assert duplicate.status_code == 409
            with sqlite3.connect(folder / "gaia.sqlite3") as db:
                assert db.execute("SELECT count(*) FROM payment_orders").fetchone()[0] == 1
            (folder / "report.json").write_text(
                json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(
                "PASS: one verified sandbox payment, no payment order at 130 GEL, "
                f"duplicate runs refused. Evidence: {folder / 'report.json'}",
                flush=True,
            )
    finally:
        for p in processes:
            p.terminate()
        for p in processes:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
        for log in logs:
            log.close()


if __name__ == "__main__":
    asyncio.run(verify())
