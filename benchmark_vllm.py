"""Benchmark a local vLLM chat server with streamed requests and NVIDIA telemetry."""

import argparse
import json
import math
import random
import re
import secrets
import shutil
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


DEFAULT_PROMPTS = (Path(__file__).resolve().parent / "benchmark_workloads"
                   / "short_chats" / "benchmark_prompts.txt")
REQUEST_ERRORS = (OSError, ValueError, RuntimeError, HTTPException)


@dataclass
class Result:
    latency: float
    ttft: float | None  # Time to the first nonempty text delta.
    tpot: float | None  # Estimate from the first and last nonempty text deltas.
    prompt_tokens: int
    output_tokens: int
    finish_reason: str | None


def chat(base, model, prompt, max_tokens, timeout, salt, *, system_prompt=None):
    messages = [{"role": "user", "content": prompt}]
    if system_prompt is not None:
        messages.insert(0, {"role": "system", "content": system_prompt})
    payload = {
        "model": model,
        "messages": messages,
        "chat_template_kwargs": {"enable_thinking": False},
        "temperature": 0,
        "max_tokens": max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if salt is not None:
        payload["cache_salt"] = salt
    request = Request(
        f"{base}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
    )
    start = time.perf_counter()
    first_text_at = last_text_at = usage = finish = None
    done = False
    try:
        with urlopen(request, timeout=timeout) as response:
            for line in response:
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    done = True
                    break
                chunk = json.loads(data)
                if "error" in chunk:
                    raise RuntimeError(str(chunk["error"])[:300])
                if chunk.get("usage"):
                    usage = chunk["usage"]
                for choice in chunk.get("choices", []):
                    if choice.get("delta", {}).get("content"):
                        text_at = time.perf_counter()
                        if first_text_at is None:
                            first_text_at = text_at
                        else:
                            last_text_at = text_at
                    if choice.get("finish_reason") is not None:
                        finish = choice["finish_reason"]
    except HTTPError as exc:
        with exc:
            detail = exc.read(500).decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
    if not done or usage is None:
        raise RuntimeError("Stream ended without [DONE] or token usage.")
    latency = time.perf_counter() - start
    ttft = first_text_at - start if first_text_at is not None else None
    output_tokens = usage["completion_tokens"]
    tpot = None
    if first_text_at is not None and last_text_at is not None and output_tokens > 1:
        tpot = (last_text_at - first_text_at) / (output_tokens - 1)
    return Result(latency, ttft, tpot, usage["prompt_tokens"], output_tokens, finish)


TIMINGS = {
    "TTFT": "time_to_first_token_seconds",
    "End-to-end": "e2e_request_latency_seconds",
    "Queue": "request_queue_time_seconds",
    "Inference": "request_inference_time_seconds",
    "Prefill": "request_prefill_time_seconds",
    "Decode": "request_decode_time_seconds",
    "Inter-token": "inter_token_latency_seconds",
}
GAUGES = ("num_requests_running", "num_requests_waiting", "kv_cache_usage_perc")
COUNTERS = ("prefix_cache_queries_total", "prefix_cache_hits_total",
             "prompt_tokens_total", "generation_tokens_total", "num_preemptions_total")
METRIC_NAMES = set(GAUGES + COUNTERS) | {
    name + suffix for name in TIMINGS.values() for suffix in ("_sum", "_count", "_bucket")
}


def scrape_metrics(base, gauges_only=False):
    metrics = {}
    names = set(GAUGES) if gauges_only else METRIC_NAMES
    try:
        with urlopen(f"{base}/metrics", timeout=2) as response:
            for line in response:
                if not line.startswith(b"vllm:"):
                    continue
                series, value, *_ = line.decode("utf-8").split()
                name = series[5:].partition("{")[0]
                if name not in names:
                    continue
                bound = re.search(r'[{,]le="([^"]+)"', series)
                key = (name, float(bound[1]) if bound else None)
                metrics[key] = metrics.get(key, 0.0) + float(value)
    except (OSError, ValueError):
        return {}
    return metrics


def sample_server(base, stop, samples):
    while not stop.is_set():
        sample = scrape_metrics(base, gauges_only=True)
        if sample:
            samples.append(sample)
        stop.wait(0.2)


def histogram_p95(buckets, count):
    target = count * 0.95
    previous_bound = previous_count = 0.0
    for index, (bound, running_count) in enumerate(sorted(buckets)):
        if running_count >= target:
            if math.isinf(bound):
                return f">{previous_bound * 1000:.2f} ms"
            if index == 0:
                # A wide first bucket cannot distinguish near-zero latencies.
                return f"<={bound * 1000:.2f} ms (first bucket)"
            fraction = (target - previous_count) / (running_count - previous_count)
            return f"~{(previous_bound + (bound - previous_bound) * fraction) * 1000:.2f} ms"
        previous_bound, previous_count = bound, running_count
    return "unavailable"


def report_server(before, after, samples, elapsed, completed):
    print("\nServer-side metrics (/metrics, before/after deltas):")
    delta = {key: value - before[key] for key, value in after.items() if key in before}
    for label, name in TIMINGS.items():
        count = delta.get((name + "_count", None), 0)
        total = delta.get((name + "_sum", None), -1)
        if count <= 0 or total < 0:
            continue
        buckets = [(bound, value) for (series, bound), value in delta.items()
                   if series == name + "_bucket" and bound is not None]
        p95 = histogram_p95(buckets, count) if all(value >= 0 for _, value in buckets) else "unavailable"
        print(f"  {label}: mean {total * 1000 / count:.2f} ms, p95 {p95} (n={count:g})")
    count = delta.get(("e2e_request_latency_seconds_count", None))
    if count != completed:
        print("  Server request count does not match client completions "
              "(other traffic, late metrics, or missing counters).")
    queries, hits, prompt, output, preemptions = (delta.get((name, None), -1) for name in COUNTERS)
    if prompt >= 0 and output >= 0:
        print(f"  Tokens: {prompt:g} prompt + {output:g} output "
              f"({output / elapsed:.1f} output tokens/s over client wall time)")
    if queries >= 0 and hits >= 0:
        rate = f" ({hits / queries:.1%} hit rate)" if queries else ""
        print(f"  Prefix cache: {hits:g} hit / {queries:g} queried tokens{rate}")
    if preemptions >= 0:
        print(f"  KV-cache preemption events: {preemptions:g}")
    print(f"  Live gauges ({len(samples)} scrapes during the test):")
    for name, label, scale, unit in zip(GAUGES, ("Running", "Waiting", "KV cache occupied"),
                                       (1, 1, 100), ("requests", "requests", "%")):
        values = [sample[name, None] * scale for sample in samples if (name, None) in sample]
        if values:
            print(f"    {label}: mean {statistics.mean(values):.1f}, peak {max(values):.1f} {unit}")
    return queries, hits


GPU_FIELDS = ("utilization.gpu", "utilization.memory", "memory.used", "memory.total",
              "power.draw", "temperature.gpu")


def gpu_sample(executable, gpu):
    line = subprocess.check_output(
        [executable, "-i", str(gpu), "--query-gpu=" + ",".join(GPU_FIELDS),
         "--format=csv,noheader,nounits"],
        text=True, stderr=subprocess.DEVNULL, timeout=3,
    )
    values = []
    for value in line.strip().split(","):
        try:
            values.append(float(value.strip()))
        except ValueError:
            values.append(None)  # Drivers may report N/A for individual metrics.
    if len(values) != len(GPU_FIELDS):
        raise ValueError("Unexpected nvidia-smi output.")
    return values


def sample_gpu(executable, gpu, stop, samples, period):
    while not stop.is_set():
        try:
            samples.append(gpu_sample(executable, gpu))
        except (OSError, subprocess.SubprocessError, ValueError):
            return
        stop.wait(period)


def distribution(label, values, unit, *, include_p99=False):
    if not values:
        print(f"{label}: unavailable")
        return
    ordered = sorted(values)
    n = len(ordered)
    p95 = ordered[math.ceil(0.95 * n) - 1]
    tail = f", p99 {ordered[math.ceil(0.99 * n) - 1]:.1f}" if include_p99 else ""
    print(f"{label}: mean {statistics.mean(ordered):.1f}, p50 {statistics.median(ordered):.1f}, "
          f"p95 {p95:.1f}{tail}, max {ordered[-1]:.1f} {unit} (n={n})")


def benchmark_parser(description, *, requests, concurrency, max_tokens):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--model", default="Qwen/Qwen3-4B-AWQ")
    parser.add_argument("--port", type=int, default=8000, help="port on 127.0.0.1")
    parser.add_argument("--requests", type=int, default=requests)
    parser.add_argument("--concurrency", type=int, default=concurrency,
                        help="maximum client requests in flight")
    parser.add_argument("--max-tokens", type=int, default=max_tokens)
    parser.add_argument("--goodput-target-ms", type=float,
                        help="report goodput for this client end-to-end latency target (ms)")
    parser.add_argument("--timeout", type=float, default=120, help="socket timeout in seconds")
    parser.add_argument("--seed", type=int, default=42, help="sets prompt selection and submission order")
    parser.add_argument("--gpu", type=int, default=0, help="nvidia-smi GPU index")
    return parser


def validate_benchmark_args(parser, args, prompts):
    if min(args.requests, args.concurrency, args.max_tokens, args.timeout) <= 0:
        parser.error("requests, concurrency, max-tokens, and timeout must be positive")
    if args.goodput_target_ms is not None and (
            not math.isfinite(args.goodput_target_ms) or args.goodput_target_ms <= 0):
        parser.error("--goodput-target-ms must be finite and positive")
    if not prompts or args.concurrency > args.requests:
        parser.error("provide at least one prompt and set concurrency <= requests")
    if len(prompts) != len(set(prompts)):
        parser.error("provide distinct prompts; duplicates were found")


def run_benchmark(args, prompts, *, cache_policy, system_prompt=None, warmup_prompt=None,
                  verify_prefix_cache=False):
    cache_labels = {
        "isolated": "unique salt per request (no cross-request reuse)",
        "shared": "one shared salt for this run (reuse allowed only within the run)",
        "unsalted": "unsalted (reuse allowed)",
    }
    cache_label = cache_labels[cache_policy]
    rng = random.Random(args.seed)
    selected = []
    while len(selected) < args.requests:
        selected.extend(rng.sample(prompts, min(len(prompts), args.requests - len(selected))))
    run_salt = None if cache_policy == "unsalted" else secrets.token_hex(16)

    def salt_for(index):
        return f"{run_salt}-{index}" if cache_policy == "isolated" else run_salt

    base = f"http://127.0.0.1:{args.port}"
    try:
        with urlopen(f"{base}/health", timeout=5):
            pass
    except OSError as exc:
        print(f"vLLM health check failed at {base}: {exc}", file=sys.stderr)
        return 1

    print(f"{args.model}: {args.requests} requests drawn from {len(prompts)} unique prompts, "
          f"up to {args.concurrency} in flight, "
          f"max {args.max_tokens} output tokens per request, seed {args.seed}")
    print("Prefix caching:", cache_label, flush=True)
    if warmup_prompt is not None:
        print("Warmup: a separate prompt with a one-token output cap; excluded from measurements.",
              flush=True)
        try:
            chat(base, args.model, warmup_prompt, 1, args.timeout, salt_for("warmup"),
                 system_prompt=system_prompt)
        except REQUEST_ERRORS as exc:
            print(f"Warmup failed: {exc}", file=sys.stderr)
            return 1
    before = scrape_metrics(base)
    if verify_prefix_cache and any((name, None) not in before for name in COUNTERS[:2]):
        print("Cannot verify prefix reuse: vLLM prefix-cache counters are missing.", file=sys.stderr)
        return 1
    stop = threading.Event()
    samples = []
    server_samples = []
    server_monitor = threading.Thread(target=sample_server, args=(base, stop, server_samples))
    executable = shutil.which("nvidia-smi")
    monitor = (threading.Thread(target=sample_gpu, args=(executable, args.gpu, stop, samples, 0.5))
               if executable else None)
    results, errors = [], []
    start = time.perf_counter()
    if monitor:
        monitor.start()
    server_monitor.start()
    try:
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            futures = {
                pool.submit(chat, base, args.model, prompt, args.max_tokens, args.timeout,
                            salt_for(index), system_prompt=system_prompt): index + 1
                for index, prompt in enumerate(selected)
            }
            for future in as_completed(futures):
                try:
                    results.append(future.result())
                except REQUEST_ERRORS as exc:
                    errors.append((futures[future], str(exc)))
    finally:
        elapsed = time.perf_counter() - start
        stop.set()
        if monitor:
            monitor.join()
        server_monitor.join()
    after = scrape_metrics(base)

    input_tokens = sum(result.prompt_tokens for result in results)
    output_tokens = sum(result.output_tokens for result in results)
    capped = sum(result.finish_reason == "length" for result in results)
    print(f"\nCompleted {len(results)}/{args.requests}; failed {len(errors)}; wall time {elapsed:.2f} s")
    print(f"Throughput: {len(results) / elapsed:.2f} successful req/s; "
          f"{output_tokens / elapsed:.1f} output tokens/s (aggregate)")
    if args.goodput_target_ms is not None:
        met_target = sum(r.latency * 1000 <= args.goodput_target_ms for r in results)
        print(f"Goodput: {met_target / elapsed:.2f} req/s "
              f"({met_target}/{args.requests} requests met client end-to-end latency "
              f"<= {args.goodput_target_ms:g} ms)")
    print(f"Tokens: {input_tokens} prompt + {output_tokens} output; {capped} responses hit max-tokens")
    if system_prompt is not None:
        distribution("Output length", [r.output_tokens for r in results], "tokens")
        print(f"Replies with at least 1,024 output tokens: "
              f"{sum(r.output_tokens >= 1024 for r in results)}/{len(results)}")
    distribution("End-to-end latency", [r.latency * 1000 for r in results], "ms", include_p99=True)
    distribution("Time to first text (TTFT)", [r.ttft * 1000 for r in results if r.ttft is not None],
                 "ms", include_p99=True)
    distribution("Client TPOT estimate", [r.tpot * 1000 for r in results if r.tpot is not None],
                 "ms/token", include_p99=True)
    queries, hits = report_server(before, after, server_samples, elapsed, len(results))
    print(f"\nGPU {args.gpu}: {len(samples)} device-wide samples")
    for label, unit, column in (
        ("GPU utilization", "%", 0), ("Memory activity", "%", 1), ("VRAM used", "MiB", 2),
        ("Power draw", "W", 4), ("Temperature", "deg C", 5),
    ):
        distribution(label, [row[column] for row in samples if row[column] is not None], unit)
    totals = [row[3] for row in samples if row[3] is not None]
    if totals:
        print(f"Total VRAM: {totals[0]:.0f} MiB")
    for index, error in errors[:5]:
        print(f"Request {index} failed: {error}")
    if verify_prefix_cache:
        valid_counters = queries > 0 and 0 <= hits <= queries
        if not valid_counters or (hits > 0) != (cache_policy == "shared"):
            print("Prefix-cache verification failed: expected "
                  f"{'nonzero' if cache_policy == 'shared' else 'zero'} hits "
                  "with valid counters. Check server caching and other traffic.",
                  file=sys.stderr)
            return 1
    return int(bool(errors))


def main():
    parser = benchmark_parser(__doc__, requests=100, concurrency=30, max_tokens=128)
    parser.add_argument("--prompts", type=Path, default=DEFAULT_PROMPTS)
    parser.add_argument("--reuse-prefixes", action="store_true",
                        help="omit cache_salt to allow shared/warm prefixes")
    args = parser.parse_args()
    try:
        prompts = [line.strip() for line in args.prompts.read_text(encoding="utf-8").splitlines()
                   if line.strip()]
    except OSError as exc:
        parser.error(str(exc))
    validate_benchmark_args(parser, args, prompts)
    return run_benchmark(args, prompts, cache_policy="unsalted" if args.reuse_prefixes else "isolated")


if __name__ == "__main__":
    raise SystemExit(main())
