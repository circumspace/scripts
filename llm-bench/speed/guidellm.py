import json
import os
import subprocess
import sys
from pathlib import Path

model, output_dir = sys.argv[1:]
tokenizer = os.environ["GUIDELLM_TOKENIZER"]
revision = os.environ.get("GUIDELLM_TOKENIZER_REVISION")
executable = os.environ.get("GUIDELLM", "guidellm")
url = os.environ.get("LLAMA_SWAP", "http://localhost:8080")
requests = int(os.environ.get("GUIDELLM_REQUESTS", "8"))
contexts = [int(n) for n in os.environ.get("GUIDELLM_CONTEXTS", "1024,8192").split(",")]
concurrencies = [int(n) for n in os.environ.get("GUIDELLM_CONCURRENCIES", "1,2").split(",")]
output_tokens = int(os.environ.get("GUIDELLM_OUTPUT_TOKENS", "128"))
if requests < 1 or output_tokens < 1 or any(n < 1 for n in contexts + concurrencies):
    raise ValueError("GuideLLM request, token and concurrency counts must be positive")

backend = {
    "kind": "openai_http", "target": url, "model": model,
    "extras": {"body": {"cache_prompt": False, "ignore_eos": False,
                        "chat_template_kwargs": {"enable_thinking": False}}},
}
tokenizer_config = {"kind": "huggingface_auto", "model": tokenizer}
if revision:
    tokenizer_config["load_kwargs"] = {"revision": revision}
client_env = os.environ.copy()
for key in ("GUIDELLM_TOKENIZER", "GUIDELLM_TOKENIZER_REVISION", "GUIDELLM_REQUESTS",
            "GUIDELLM_CONTEXTS", "GUIDELLM_CONCURRENCIES", "GUIDELLM_OUTPUT_TOKENS"):
    client_env.pop(key, None)

out = Path(output_dir)
out.mkdir(parents=True, exist_ok=True)
for context in contexts:
    for concurrency in concurrencies:
        path = out / f"guidellm-{context}-c{concurrency}.json"
        subprocess.run([
            executable, "run", "--backend", json.dumps(backend),
            "--tokenizer", json.dumps(tokenizer_config),
            "--profile", f"kind=concurrent,streams={concurrency}",
            "--constraint", f"kind=max_requests,count={requests}",
            "--data", f"kind=synthetic_text,prompt_tokens={context},output_tokens={output_tokens}",
            "--output", json.dumps({"kind": "json", "path": str(path)}),
        ], check=True, env=client_env)
        report = json.loads(path.read_text())
        benchmark, = report["benchmarks"]
        completed = benchmark["requests"]["successful"]
        if len(completed) != requests or benchmark["requests"]["errored"] or benchmark["requests"]["incomplete"]:
            raise RuntimeError(f"incomplete GuideLLM run: {path}")
        total = sum(request["output_tokens"] for request in completed)
        print(f"{path}: {len(completed)} completed, {total / benchmark['duration']:.2f} output tokens/s over wall time", flush=True)
