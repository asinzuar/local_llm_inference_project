# Postmortem Workload

Each independent chat request uses the same [system handbook](system_prompt.md) followed by one [synthetic incident record](cases/) as the user message. The records cover user-facing failures, queue backlogs, data freshness and integrity, and delayed background jobs. Each gives the model observations to cite and gaps it should not fill in.

The expanded set has **32 distinct cases**. Only the original three—checkout latency, inventory report delay, and notification backlog—have generated and reviewed pilot replies so far. The current model-facing prompts do not describe the data as synthetic.

To check the expanded set's input lengths without generating answers, run from the repository root in PowerShell with the local 8K server running:

```powershell
uv run --locked validate_postmortem.py --case-set all --count-only
```

The validator defaults to the three pilot case IDs using the current prompts. For the exact wording used in the earlier pilot, see the raw requests in the [pilot archive](../../benchmark_results/postmortem/2026-11-29-postmortem-pilot/responses/). Use the same prompt text, case set, order, generation settings, and cache warmup policy when comparing configurations.

## Benchmark client

Run [`benchmark_postmortem.py`](../../benchmark_postmortem.py) against the local 8K vLLM server with engine-side prefix caching enabled:

```powershell
uv run --locked benchmark_postmortem.py --prefix-caching disabled --concurrency 4
uv run --locked benchmark_postmortem.py --prefix-caching enabled  --concurrency 4
```

The client defaults to all 32 distinct cases, a 2,048-output-token cap, and seed `42`. `--concurrency` is the number of client requests in flight, not the server's active-sequence limit. Use `--requests` and `--max-tokens` to shorten a smoke test.

Both modes run an unmeasured warmup with the same handbook, a separate user prompt, and a one-token output cap. In `enabled` mode, the warmup and measured requests share one fresh cache salt, so the measured requests can reuse the warmed prefix but not cache entries from previous runs. In `disabled` mode, every request, including warmup, gets a different salt. This prevents cross-request prefix reuse without disabling vLLM's ordinary per-request KV cache or restarting the server. The client checks the measured cache counters and returns a nonzero exit code if it cannot verify the requested mode.
