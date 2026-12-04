"""Plot the matched prefix-cache and chunked-prefill postmortem experiments."""

import argparse
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from plot_benchmark_results import (
    ROOT,
    Run,
    annotate_values,
    draw_series,
    make_figure,
    parse_run,
    plot_kv_occupancy,
    plot_percentiles,
    plot_server_itl,
    plot_throughput,
    read_field,
    read_kv_capacity,
    save,
)


SUBTITLE = "Qwen3-4B-AWQ · RTX 4060 Laptop GPU · 32 postmortems per run · 4 slots / 4 clients"
PREFIX_VARIANTS = (
    ("2026-11-29-prefix-caching-baseline", "Disabled", 256, "disabled"),
    ("2026-11-29-prefix-caching-enabled", "Enabled (warmed)", 256, "enabled"),
)
BUDGET_VARIANTS = (
    ("2026-12-04-chunked-prefill-256", "256", 256, "disabled"),
    ("2026-12-04-chunked-prefill-512", "512", 512, "disabled"),
    ("2026-12-04-chunked-prefill-1024", "1,024", 1024, "disabled"),
)


@dataclass(frozen=True)
class Experiment:
    label: str
    cache_slots: int
    runs: list[Run]


def load_comparison(results_dir, variants, shared_startup=None):
    experiments = []
    workload_keys = set()
    for folder, label, budget, mode in variants:
        path = results_dir / folder
        environment = path / "environment.txt"
        container, = read_field(environment.read_text(encoding="utf-8-sig"),
                                 r"^Container: (.+)$", environment)
        if '"--max-num-seqs","4"' not in container or f'"--max-num-batched-tokens","{budget}"' not in container:
            raise ValueError(f"{environment}: expected four slots and a {budget}-token budget")
        paths = sorted(path.glob("run-*.txt"))
        if len(paths) != 3:
            raise ValueError(f"{path}: expected three measured repetitions, got {len(paths)}")
        runs = []
        for log in paths:
            run = parse_run(log)
            text = log.read_text(encoding="utf-8-sig")
            fingerprint, = read_field(text, r"^Workload SHA-256: ([0-9a-f]{64})$", log)
            reported_mode, = read_field(text, r"^Requested prefix caching: (enabled|disabled)$", log)
            if reported_mode != mode or not (0 <= run.prefix_hits <= run.prefix_queries) or (
                run.prefix_queries != run.prompt_tokens or (run.prefix_hits > 0) != (mode == "enabled")
            ):
                raise ValueError(f"{log}: prefix reuse mode or counters do not match the experiment")
            if (run.requests, run.concurrency, run.output_cap, run.seed) != (32, 4, 2048, 42):
                raise ValueError(f"{log}: unexpected request count, concurrency, output cap, or seed")
            # Replies varied slightly even with the same inputs; do not require equal output token counts.
            workload_keys.add((fingerprint, run.prompt_tokens))
            runs.append(run)
        startup = shared_startup if shared_startup is not None else path / "server-startup-excerpt.txt"
        experiments.append(Experiment(label, read_kv_capacity(startup), runs))
    if len(workload_keys) != 1:
        raise ValueError("The comparison runs do not have matching postmortem prompt sets")
    return experiments


def plot_server_prompt_timing(experiments, destination, **figure_options):
    fig, axes = make_figure(
        "Server prefill and queue time", [e.label for e in experiments],
        "Points: average of server-side run means. Whiskers: min–max across runs. Panels use separate scales.",
        panels=2, **figure_options,
    )
    for ax, attribute, unit, color in zip(
        axes, ("prefill_ms", "queue_ms"), ("Mean prefill (ms)", "Mean queue time (ms)"),
        ("#0072B2", "#00856B"), strict=True,
    ):
        rows = [[getattr(run, attribute) for run in e.runs] for e in experiments]
        centers = draw_series(ax, rows, color, centers=[mean(row) for row in rows])
        annotate_values(ax, centers, ",.1f", lift=15)
        ax.set_ylim(0, max(max(row) for row in rows) * 1.20)
        ax.set_ylabel(unit)
    save(fig, destination)


def plot_prefix_hits(experiments, destination, **figure_options):
    fig, (ax,) = make_figure(
        "Prefix-cache hit rate", [e.label for e in experiments],
        "Points: median of per-run hit rates. Whiskers: min–max across runs.",
        **figure_options,
    )
    rows = [[100 * run.prefix_hits / run.prefix_queries for run in e.runs] for e in experiments]
    centers = draw_series(ax, rows, "#0072B2")
    annotate_values(ax, centers, ".1f")
    ax.set_ylim(-3, 100)
    ax.set_yticks(range(0, 101, 20))
    ax.set_ylabel("Percent of queried prompt tokens")
    save(fig, destination)


def export_comparison(experiments, destination, xlabel, *, include_prefix_hits=False):
    destination.mkdir(parents=True, exist_ok=True)
    figure_options = {"subtitle": SUBTITLE, "xlabel": xlabel}
    for filename, title, attribute, unit, scale in (
        ("ttft.png", "Client time to first text (TTFT)", "ttft", "Milliseconds", 1),
        ("end_to_end_latency.png", "Client end-to-end latency", "end_to_end", "Seconds", 0.001),
        ("tpot.png", "Client time per output token (estimated TPOT)", "tpot", "Milliseconds per token", 1),
    ):
        plot_percentiles(experiments, destination / filename, title, attribute, unit, scale,
                         annotate_median=attribute == "ttft", legend_above=True, **figure_options)
    plot_server_itl(experiments, destination / "server_itl.png", **figure_options)
    plot_throughput(experiments, destination / "throughput.png", value_formats=(".1f", ".4f"),
                    **figure_options)
    plot_kv_occupancy(experiments, destination / "kv_cache_occupancy.png", **figure_options)
    plot_server_prompt_timing(experiments, destination / "server_prompt_timing.png", **figure_options)
    if include_prefix_hits:
        plot_prefix_hits(experiments, destination / "prefix_cache_hits.png", **figure_options)
    print(f"Saved {8 if include_prefix_hits else 7} PNGs from "
          f"{sum(len(e.runs) for e in experiments)} runs to {destination}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=ROOT / "benchmark_results" / "postmortem")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "benchmark_plots" / "postmortem")
    args = parser.parse_args()
    shared_startup = args.results_dir / "2026-11-29-postmortem-pilot" / "server-startup-excerpt.txt"
    try:
        prefix = load_comparison(args.results_dir, PREFIX_VARIANTS, shared_startup)
        budget = load_comparison(args.results_dir, BUDGET_VARIANTS)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    export_comparison(prefix, args.output_dir / "prefix_caching",
                      "Prefix reuse (256 tokens per scheduling step)", include_prefix_hits=True)
    export_comparison(budget, args.output_dir / "chunked_prefill",
                      "Token budget per scheduling step (prefix reuse disabled)")


if __name__ == "__main__":
    main()
