import time
import requests
import json
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings

client = TestClient(app)
headers = {"X-API-Key": settings.api_key}

def run_benchmarks():
    print("=== SupportPilot-AI Performance & Grounding Benchmark ===")
    
    payload = {
        "customer_id": "CUST-1001",
        "order_id": "ORD-1042",
        "customer_message": "Can you please tell me the current status of my order ORD-1042?",
        "category": "delivery_issue"
    }

    backend_timings = []
    ollama_timings = []
    total_timings = []

    print("\nRunning 5 benchmark iterations (Cold-start + 4 Warm runs)...")
    for i in range(1, 6):
        # 1. Backend context retrieval timing
        t0 = time.time()
        resp = client.post("/api/support/context", json=payload, headers=headers)
        t1 = time.time()
        backend_duration = (t1 - t0) * 1000 # ms
        backend_timings.append(backend_duration)
        
        assert resp.status_code == 200
        data = resp.json()
        context = data["context"]

        # 2. Ollama generation timing using llama3.2:1b-instruct-q4_K_M
        prompt = f"Context: {json.dumps(context)}\nUser: {payload['customer_message']}\nAnswer:"
        ollama_payload = {
            "model": "llama3.2:1b-instruct-q4_K_M",
            "stream": False,
            "messages": [
                {"role": "system", "content": "You are a helpful customer support agent. Answer using ONLY the provided context."},
                {"role": "user", "content": prompt}
            ]
        }
        
        t2 = time.time()
        ollama_resp = requests.post("http://localhost:11434/api/chat", json=ollama_payload, timeout=30)
        t3 = time.time()
        ollama_duration = (t3 - t2) * 1000 # ms
        ollama_timings.append(ollama_duration)
        
        total_duration = backend_duration + ollama_duration
        total_timings.append(total_duration)

        print(f"Run {i}: Backend context retrieval = {backend_duration:.2f}ms | Ollama generation (1b model) = {ollama_duration:.2f}ms | Total = {total_duration:.2f}ms")
        print(f"   -> Response snippet: {ollama_resp.json().get('message', {}).get('content', '')[:100]}...")

    print("\n--- Summary Statistics ---")
    for name, timings in [("Backend Context Retrieval", backend_timings), ("Ollama Generation (1b model)", ollama_timings), ("Total End-to-End", total_timings)]:
        timings_sorted = sorted(timings)
        avg = sum(timings) / len(timings)
        med = timings_sorted[len(timings)//2]
        mn = timings_sorted[0]
        mx = timings_sorted[-1]
        print(f"{name}:")
        print(f"  - Min: {mn:.2f}ms")
        print(f"  - Max: {mx:.2f}ms")
        print(f"  - Avg: {avg:.2f}ms")
        print(f"  - Median: {med:.2f}ms")
        print(f"  - Cold-start (Run 1): {timings[0]:.2f}ms")
        print(f"  - Warm-runs (Avg 2-5): {sum(timings[1:])/4:.2f}ms")

if __name__ == "__main__":
    run_benchmarks()
