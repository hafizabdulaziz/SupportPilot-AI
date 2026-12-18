"""Manual performance probe for the support-context API and the real LLM path.

Not part of the automated suite (no ``test_`` prefix). It resolves the chat
model at runtime exactly like the application, so it never benchmarks a model
that is not actually configured.

    python tests/benchmark_perf.py
"""

import json
import time

from fastapi.testclient import TestClient

from app.config import settings
from app.llm.contracts import ChatMessage
from app.llm.service import llm_service
from app.main import app

client = TestClient(app)
headers = {"X-API-Key": settings.api_key}


def run_benchmarks():
    print("=== SupportPilot-AI Performance & Grounding Benchmark ===")
    status = llm_service.status()
    if not status.available:
        raise SystemExit(f"AI provider unavailable: {status.error_code}")
    print(f"Resolved chat model: {status.model}")

    payload = {
        "customer_id": "CUST-1001",
        "order_id": "ORD-1042",
        "customer_message": "Can you please tell me the current status of my order ORD-1042?",
        "category": "delivery_issue",
    }

    backend_timings = []
    llm_timings = []
    total_timings = []

    print("\nRunning 5 benchmark iterations (cold-start + 4 warm runs)...")
    for i in range(1, 6):
        t0 = time.time()
        resp = client.post("/api/support/context", json=payload, headers=headers)
        backend_duration = (time.time() - t0) * 1000
        backend_timings.append(backend_duration)
        assert resp.status_code == 200
        context = resp.json()["context"]

        messages = [
            ChatMessage(
                "system",
                "You are a helpful customer support agent. Answer using ONLY the provided context.",
            ),
            ChatMessage(
                "user",
                f"Context: {json.dumps(context)}\nUser: {payload['customer_message']}\nAnswer:",
            ),
        ]
        t1 = time.time()
        response = llm_service.chat(messages)
        llm_duration = (time.time() - t1) * 1000
        llm_timings.append(llm_duration)

        total = backend_duration + llm_duration
        total_timings.append(total)
        print(
            f"Run {i}: context={backend_duration:.2f}ms | "
            f"LLM round-trip={llm_duration:.2f}ms (provider reported "
            f"{response.duration_ms}ms, {response.completion_tokens} tokens) | total={total:.2f}ms"
        )

    print("\n--- Summary Statistics (milliseconds) ---")
    for name, timings in [
        ("Backend context retrieval", backend_timings),
        ("LLM provider round-trip", llm_timings),
        ("Total (context + LLM)", total_timings),
    ]:
        ordered = sorted(timings)
        average = sum(timings) / len(timings)
        median = ordered[len(ordered) // 2]
        print(
            f"{name}: min={ordered[0]:.2f} max={ordered[-1]:.2f} "
            f"avg={average:.2f} median={median:.2f} "
            f"cold={timings[0]:.2f} warm_avg={sum(timings[1:]) / max(1, len(timings) - 1):.2f}"
        )
    print(
        "\nNote: these are server-side measurements only. The full user-visible "
        "latency also includes browser rendering and network time."
    )


if __name__ == "__main__":
    run_benchmarks()
