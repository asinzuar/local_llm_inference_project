"""Benchmark long incident reports with or without cross-request prefix reuse."""

import hashlib
import json

from benchmark_vllm import benchmark_parser, run_benchmark, validate_benchmark_args
from validate_postmortem import WORKLOAD, tokenize_workload


WARMUP_PROMPT = ("Write the postmortem for the benchmark readiness check. "
                 "The status panel was slow to refresh; the next check succeeded. "
                 "Use only this incident record.")


def main():
    parser = benchmark_parser(__doc__, requests=None, concurrency=4, max_tokens=2048)
    parser.add_argument("--prefix-caching", choices=("enabled", "disabled"), required=True,
                        help="allow or prevent reuse across requests on the same vLLM server")
    args = parser.parse_args()
    try:
        system = (WORKLOAD / "system_prompt.md").read_text(encoding="utf-8").strip()
        cases = [{"id": path.stem, "prompt": path.read_text(encoding="utf-8").strip()}
                 for path in sorted((WORKLOAD / "cases").glob("*.md"))]
    except OSError as exc:
        parser.error(str(exc))
    if not system or not cases or any(not case["prompt"] for case in cases):
        parser.error("expected a nonempty system prompt and nonempty case files")
    if args.requests is None:
        args.requests = len(cases)
    if args.requests > len(cases):
        parser.error("--requests cannot exceed the number of distinct cases")
    prompts = [case["prompt"] for case in cases]
    validate_benchmark_args(parser, args, prompts)

    # Count before the warmup; tokenization does not populate the engine's KV cache.
    base = f"http://127.0.0.1:{args.port}"
    manifest = json.dumps({"system": system, "cases": cases}, sort_keys=True, ensure_ascii=False)
    try:
        system_tokens, context, common = tokenize_workload(base, system, cases, model=args.model)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Postmortem tokenization check failed: {exc}\n")
    max_input = max(case["prompt_tokens"] for case in cases)
    if context < 8192 or max_input + args.max_tokens > context:
        parser.error(f"need an 8K or larger context that fits {max_input} prompt tokens "
                     f"plus the {args.max_tokens}-token output cap (server limit: {context})")
    print(f"Postmortem workload: {len(cases)} cases, {system_tokens} system tokens, "
          f"{common} shared leading tokens, {context}-token context")
    print(f"Workload SHA-256: {hashlib.sha256(manifest.encode('utf-8')).hexdigest()}")
    print(f"Requested prefix caching: {args.prefix_caching}")
    policy = "shared" if args.prefix_caching == "enabled" else "isolated"
    return run_benchmark(args, prompts, cache_policy=policy, system_prompt=system,
                         warmup_prompt=WARMUP_PROMPT, verify_prefix_cache=True)


if __name__ == "__main__":
    raise SystemExit(main())
