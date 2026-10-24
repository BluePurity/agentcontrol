#!/usr/bin/env python
"""Measure AgentControl SDK overhead on ADK runs (scripted model, no network).

Telemetry goes to an in-process mock transport, so this measures local hook
processing only (spec target: p95 < 10 ms per hook; this reports per-run overhead).
"""

from __future__ import annotations

import asyncio
import statistics
import time

import httpx
from agentcontrol_adk import AgentControlPlugin
from agentcontrol_core import AgentControlClient, ClientOptions, EventTransport
from example_adk.agents import build_root_agent
from google.adk.apps import App
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

PROMPT = "audit_agent: read_audit_log INV-1042, read_audit_log INV-9999"
N = 200


async def timed_runs(plugins: list) -> list[float]:
    app = App(name="bench", root_agent=build_root_agent(), plugins=plugins)
    sessions = InMemorySessionService()
    runner = Runner(app=app, session_service=sessions)
    out = []
    for _ in range(N):
        s = await sessions.create_session(app_name="bench", user_id="u")
        t0 = time.perf_counter()
        async for _ev in runner.run_async(
            user_id="u",
            session_id=s.id,
            new_message=types.Content(role="user", parts=[types.Part(text=PROMPT)]),
        ):
            pass
        out.append((time.perf_counter() - t0) * 1000)
    await runner.close()
    return out


def pct(xs: list[float], p: float) -> float:
    return sorted(xs)[int(len(xs) * p) - 1]


async def main() -> None:
    sent = {"n": 0}

    def sink(req: httpx.Request) -> httpx.Response:
        sent["n"] += 1
        return httpx.Response(202, json={"rejected": 0})

    async def api(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"protection": {}})

    client = AgentControlClient(
        ClientOptions(api_key="ac_abcdefghijkl_" + "x" * 43, api_url="http://bench"),
        framework_name="google_adk",
        transport=EventTransport(
            endpoint="http://bench/v1/events/batch",
            headers={},
            http_client=httpx.Client(transport=httpx.MockTransport(sink)),
        ),
        async_http=httpx.AsyncClient(transport=httpx.MockTransport(api)),
    )
    await timed_runs([])  # warm-up
    base = await timed_runs([])
    inst = await timed_runs([AgentControlPlugin(client=client)])
    events = client.transport.stats.enqueued if client.transport else 0
    print(f"runs={N}  events/run={events / N:.1f}")
    for name, xs in (("baseline", base), ("instrumented", inst)):
        print(f"{name:>13}: p50={statistics.median(xs):.2f}ms p95={pct(xs, 0.95):.2f}ms")
    print(
        f"     overhead: p50={statistics.median(inst) - statistics.median(base):.2f}ms/run "
        f"p95={pct(inst, 0.95) - pct(base, 0.95):.2f}ms/run "
        f"(~{(statistics.median(inst) - statistics.median(base)) / max(events / N, 1) * 1000:.0f}µs/event)"
    )


if __name__ == "__main__":
    asyncio.run(main())
