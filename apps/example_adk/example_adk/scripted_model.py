"""A deterministic BaseLlm so the demo and tests run real ADK flows without an LLM.

User message grammar:  ``<agent>: <tool> <arg>, <tool> <arg>, ...``
  e.g. ``invoice_agent: read_invoice INV-1042, execute_payment INV-1042``
The root agent transfers to ``<agent>``; the sub-agent calls each tool in order,
then replies with a text summary of the tool results.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types


def parse_command(text: str) -> tuple[str, list[tuple[str, str]]]:
    target, _, rest = text.partition(":")
    steps = []
    for item in rest.split(","):
        parts = item.strip().split()
        if len(parts) == 2:
            steps.append((parts[0], parts[1]))
    return target.strip(), steps


def _last_user_text(req: LlmRequest) -> tuple[str, int]:
    # ADK rewrites other agents' turns as "For context: ..." user messages, so find the
    # most recent user message that actually matches the command grammar.
    for idx in range(len(req.contents) - 1, -1, -1):
        c = req.contents[idx]
        if c.role == "user":
            text = " ".join(p.text for p in (c.parts or []) if p.text)
            if text and parse_command(text)[1]:
                return text, idx
    return "", 0


class ScriptedLlm(BaseLlm):
    model: str = "scripted-demo-model"
    role: str = "worker"  # "router" | "worker"

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        text, start = _last_user_text(llm_request)
        target, steps = parse_command(text)
        usage = types.GenerateContentResponseUsageMetadata(
            prompt_token_count=40 + len(text),
            candidates_token_count=12,
            total_token_count=52 + len(text),
        )
        if self.role == "router":
            if any(
                p.function_response for c in llm_request.contents[start:] for p in (c.parts or [])
            ):
                part = types.Part(text="Done.")
            else:
                part = types.Part(
                    function_call=types.FunctionCall(
                        name="transfer_to_agent", args={"agent_name": target}
                    )
                )
            yield LlmResponse(
                content=types.Content(role="model", parts=[part]), usage_metadata=usage
            )
            return
        responses = [
            p.function_response
            for c in llm_request.contents[start:]
            for p in (c.parts or [])
            if p.function_response and p.function_response.name != "transfer_to_agent"
        ]
        if len(responses) < len(steps):
            tool, arg = steps[len(responses)]
            part = types.Part(function_call=types.FunctionCall(name=tool, args={"invoice_id": arg}))
        else:
            summary = "; ".join(
                f"{r.name}: {(r.response or {}).get('status', 'ok')}" for r in responses
            )
            part = types.Part(text=f"Completed. {summary}")
        yield LlmResponse(content=types.Content(role="model", parts=[part]), usage_metadata=usage)
