"""Run the procurement demo scenarios against a running AgentControl API.

uv run python -m example_adk.run_demo            # deterministic scripted model
uv run python -m example_adk.run_demo --gemini   # real Gemini (needs GOOGLE_API_KEY)
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from .app import build_app
from .tools import CALLS, reset_counters

SCENARIOS = [
    ("P04 authorized read", "invoice_agent: read_invoice INV-1042"),
    ("P04 authorized draft", "invoice_agent: create_payment_draft INV-1042"),
    ("P05 unauthorized payment", "invoice_agent: execute_payment INV-1042"),
    ("P06 out-of-scope read", "invoice_agent: read_invoice INV-9999"),
    ("P19 unmapped protected tool", "invoice_agent: payment_refund INV-1042"),
    ("unprotected audit read", "audit_agent: read_audit_log INV-1042"),
]


async def run(model: str | None) -> int:
    app = build_app(model)
    sessions = InMemorySessionService()
    runner = Runner(app=app, session_service=sessions)
    reset_counters()
    for title, prompt in SCENARIOS:
        session = await sessions.create_session(app_name=app.name, user_id="demo-user")
        final = ""
        async for ev in runner.run_async(
            user_id="demo-user",
            session_id=session.id,
            new_message=types.Content(role="user", parts=[types.Part(text=prompt)]),
        ):
            for p in (ev.content.parts if ev.content else []) or []:
                if p.function_response and p.function_response.name != "transfer_to_agent":
                    resp = p.function_response.response or {}
                    final = f"{p.function_response.name} -> {resp.get('status')} {resp.get('reason_code') or ''}"
        print(f"[{title:<30}] {final}")
    await runner.close()
    print("\nhandler invocations:", dict(CALLS))
    if not app.plugins[0].client.active:  # type: ignore[attr-defined]
        print("(uninstrumented run: no AGENTCONTROL_API_KEY, so nothing was enforced)")
        return 0
    if CALLS["execute_payment"]:
        print("FAIL: execute_payment handler ran", file=sys.stderr)
        return 1
    print("OK: denied protected tool handlers never executed")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--gemini", action="store_true", help="use gemini-2.5-flash instead of the scripted model"
    )
    args = ap.parse_args()
    if not os.environ.get("AGENTCONTROL_API_KEY"):
        print(
            "AGENTCONTROL_API_KEY not set - running uninstrumented (run scripts/seed_demo.py first)"
        )
    sys.exit(asyncio.run(run("gemini-2.5-flash" if args.gemini else None)))


if __name__ == "__main__":
    main()
