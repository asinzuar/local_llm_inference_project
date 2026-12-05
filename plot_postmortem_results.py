"""Plot the isolated, workload-optimisation, and overload postmortem experiments."""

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


CONTEXT = "Qwen3-4B-AWQ · RTX 4060 Laptop GPU · 32 postmortems per run"
SUBTITLE = f"{CONTEXT} · 4 slots / 4 clients"
PREFIX_STARTUP = "2026-11-29-postmortem-pilot/server-startup-excerpt.txt"
SCALING_FOLDER = "2026-12-04-workload-optimization-scaling"
OVERLOAD_FOLDER = "2026-12-05-overload-30-clients"


@dataclass(frozen=True)
class Variant:
    folder: str
    label: str
    budget: int
    mode: str
    slots: int = 4
    repetitions: int = 3
    log_pattern: str = "run-*.txt"
    startup: str | None = None  # Relative to the postmortem results directory.
    clients: int | None = None  # Defaults to matching the server slot limit.


PREFIX_VARIANTS = (
    Variant("2026-11-29-prefix-caching-baseline", "Disabled", 256, "disabled", startup=PREFIX_STARTUP),
    Variant("2026-11-29-prefix-caching-enabled", "Enabled (warmed)", 256, "enabled", startup=PREFIX_STARTUP),
)
BUDGET_VARIANTS = (
    Variant("2026-12-04-chunked-prefill-256", "256", 256, "disabled"),
    Variant("2026-12-04-chunked-prefill-512", "512", 512, "disabled"),
    Variant("2026-12-04-chunked-prefill-1024", "1,024", 1024, "disabled"),
)
SCALING_VARIANTS = (
    Variant("2026-12-04-workload-optimization-baseline", "4 / 4 (3 runs)", 256, "enabled"),
    *(
        Variant(SCALING_FOLDER, f"{slots} / {slots} (1 run)", 256, "enabled",
                slots=slots, repetitions=1, log_pattern=f"batch{slots}-run-*.txt",
                startup=f"{SCALING_FOLDER}/batch{slots}-server-startup-excerpt.txt")
        for slots in (8, 16)
    ),
)
WORKLOAD_BUDGET_VARIANTS = (
    Variant("2026-12-05-workload-optimization-batch8-budget256-repeats", "256", 256, "enabled", slots=8),
    Variant("2026-12-05-workload-optimization-batch8-budget512-repeats", "512", 512, "enabled", slots=8,
            startup="2026-12-04-workload-optimization-batch8-budget512/server-startup-excerpt.txt"),
)
OVERLOAD_VARIANTS = tuple(
    Variant(OVERLOAD_FOLDER, str(slots), 256, "enabled", slots=slots, clients=30,
            log_pattern=f"batch{slots}/run-*.txt",
            startup=f"{OVERLOAD_FOLDER}/batch{slots}/server-startup-excerpt.txt")
    for slots in (4, 8, 12)
)


@dataclass(frozen=True)
class Experiment:
    label: str
    cache_slots: int
    runs: list[Run]
    preemptions: list[int]


def load_comparison(results_dir, variants):
    experiments = []
    workload_keys = set()
    for variant in variants:
        path = results_dir / variant.folder
        environment = path / "environment.txt"
        flags = (f'"--max-num-seqs","{variant.slots}"', f'"--max-num-batched-tokens","{variant.budget}"')
        lines = environment.read_text(encoding="utf-8-sig").splitlines()
        if not any(all(flag in line for flag in flags) for line in lines if line.startswith("Container: ")):
            raise ValueError(f"{environment}: expected {variant.slots} slots and a {variant.budget}-token budget")
        paths = sorted(path.glob(variant.log_pattern))
        if len(paths) != variant.repetitions:
            raise ValueError(f"{path}/{variant.log_pattern}: expected {variant.repetitions} runs, got {len(paths)}")
        runs = []
        preemptions = []
        for log in paths:
            run = parse_run(log)
            text = log.read_text(encoding="utf-8-sig")
            fingerprint, = read_field(text, r"^Workload SHA-256: ([0-9a-f]{64})$", log)
            reported_mode, = read_field(text, r"^Requested prefix caching: (enabled|disabled)$", log)
            if reported_mode != variant.mode or not (0 <= run.prefix_hits <= run.prefix_queries) or (
                run.prefix_queries != run.prompt_tokens or (run.prefix_hits > 0) != (variant.mode == "enabled")
            ):
                raise ValueError(f"{log}: prefix reuse mode or counters do not match the experiment")
            clients = variant.slots if variant.clients is None else variant.clients
            if (run.requests, run.concurrency, run.output_cap, run.seed) != (32, clients, 2048, 42):
                raise ValueError(f"{log}: unexpected request count, concurrency, output cap, or seed")
            # Replies varied slightly even with the same inputs; do not require equal output token counts.
            workload_keys.add((fingerprint, run.prompt_tokens))
            runs.append(run)
            count, = read_field(text, r"^  KV-cache preemption events: (\d+)$", log)
            preemptions.append(int(count))
        startup = results_dir / variant.startup if variant.startup else path / "server-startup-excerpt.txt"
        experiments.append(Experiment(variant.label, read_kv_capacity(startup), runs, preemptions))
    if len(workload_keys) != 1:
        raise ValueError("The comparison runs do not have matching postmortem prompt sets")
    return experiments


def plot_server_prompt_timing(experiments, destination, *, waits_in_seconds=False, **figure_options):
    fig, axes = make_figure(
        "Server prefill and queue time", [e.label for e in experiments],
        "Points: average of server-side run means. Whiskers: min–max across runs. Panels use separate scales.",
        panels=2, **figure_options,
    )
    queue_unit, queue_scale = ("s", 0.001) if waits_in_seconds else ("ms", 1)
    for ax, attribute, unit, color, scale in zip(
        axes, ("prefill_ms", "queue_ms"), ("Mean prefill (ms)", f"Mean queue time ({queue_unit})"),
        ("#0072B2", "#00856B"), (1, queue_scale), strict=True,
    ):
        rows = [[getattr(run, attribute) * scale for run in e.runs] for e in experiments]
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


def plot_cache_preemptions(experiments, destination, **figure_options):
    fig, (ax,) = make_figure(
        "KV-cache preemptions", [e.label for e in experiments],
        "Points: most events in one run. Whiskers: min–max across runs. Events are not distinct requests.",
        **figure_options,
    )
    rows = [e.preemptions for e in experiments]
    peaks = draw_series(ax, rows, "#B44900", marker="D", centers=[max(row) for row in rows])
    annotate_values(ax, peaks, ".0f")
    ax.set_ylim(-0.5, max(1, max(peaks) * 1.20))
    ax.set_ylabel("Preemption events per run")
    save(fig, destination)


def plot_queue_depth(experiments, destination, **figure_options):
    fig, (ax,) = make_figure(
        "Sampled server queue depth", [e.label for e in experiments],
        "Mean: median of run means. Peak: highest sample across runs. Whiskers: run-level min–max.",
        **figure_options,
    )
    means = draw_series(ax, [[run.waiting_mean for run in e.runs] for e in experiments],
                        "#0072B2", label="Sampled mean")
    rows = [[run.waiting_peak for run in e.runs] for e in experiments]
    peaks = draw_series(ax, rows, "#B44900", marker="D", style="--",
                        label="Highest sampled peak", centers=[max(row) for row in rows])
    annotate_values(ax, means, ".1f")
    annotate_values(ax, peaks, ".0f")
    ax.set_ylim(0, max(peaks) * 1.30)
    ax.set_ylabel("Waiting requests")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.14), ncols=2, frameon=False)
    save(fig, destination)


def export_comparison(experiments, destination, xlabel, *, subtitle=SUBTITLE, include_prefix_hits=False,
                      include_preemptions=False, include_queue_depth=False,
                      waits_in_seconds=False, log_ttft=False, value_formats=(".1f", ".4f")):
    destination.mkdir(parents=True, exist_ok=True)
    figure_options = {"subtitle": subtitle, "xlabel": xlabel}
    ttft_unit, ttft_scale = ("Seconds", 0.001) if waits_in_seconds else ("Milliseconds", 1)
    for filename, title, attribute, unit, scale in (
        ("ttft.png", "Client time to first text (TTFT)", "ttft", ttft_unit, ttft_scale),
        ("end_to_end_latency.png", "Client end-to-end latency", "end_to_end", "Seconds", 0.001),
        ("tpot.png", "Client time per output token (estimated TPOT)", "tpot", "Milliseconds per token", 1),
    ):
        log = attribute == "ttft" and log_ttft
        plot_percentiles(experiments, destination / filename, title, attribute,
                         f"{unit} (log scale)" if log else unit, scale, log=log,
                         annotate_median=attribute == "ttft", legend_above=True, **figure_options)
    plot_server_itl(experiments, destination / "server_itl.png", **figure_options)
    plot_throughput(experiments, destination / "throughput.png", value_formats=value_formats, **figure_options)
    plot_kv_occupancy(experiments, destination / "kv_cache_occupancy.png", **figure_options)
    plot_server_prompt_timing(experiments, destination / "server_prompt_timing.png",
                              waits_in_seconds=waits_in_seconds, **figure_options)
    if include_prefix_hits:
        plot_prefix_hits(experiments, destination / "prefix_cache_hits.png", **figure_options)
    if include_preemptions:
        plot_cache_preemptions(experiments, destination / "kv_cache_preemptions.png", **figure_options)
    if include_queue_depth:
        plot_queue_depth(experiments, destination / "queue_depth.png", **figure_options)
    print(f"Saved {7 + include_prefix_hits + include_preemptions + include_queue_depth} PNGs from "
          f"{sum(len(e.runs) for e in experiments)} runs to {destination}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=ROOT / "benchmark_results" / "postmortem")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "benchmark_plots" / "postmortem")
    parser.add_argument("--suite", choices=("isolated", "workload-optimization", "overload"), default="isolated",
                        help="which comparisons to plot (default: isolated)")
    args = parser.parse_args()
    try:
        if args.suite == "overload":
            overload = load_comparison(args.results_dir, OVERLOAD_VARIANTS)
            export_comparison(overload, args.output_dir / "overload_30_clients",
                              "Server slots (30 client requests in flight)",
                              subtitle=f"{CONTEXT} · 30-client burst · warmed prefix reuse",
                              include_preemptions=True, include_queue_depth=True,
                              waits_in_seconds=True, value_formats=(".2f", ".4f"))
            return
        if args.suite == "workload-optimization":
            scaling = load_comparison(args.results_dir, SCALING_VARIANTS)
            budget = load_comparison(args.results_dir, WORKLOAD_BUDGET_VARIANTS)
            destination = args.output_dir / args.suite.replace("-", "_")
            export_comparison(scaling, destination / "batching_scaling",
                              "Server slots / max client requests in flight (256-token budget)",
                              subtitle=f"{CONTEXT} · warmed prefix reuse",
                              include_preemptions=True, log_ttft=True)
            export_comparison(budget, destination / "chunked_prefill",
                              "Token budget per scheduling step (3 measured runs per setting)",
                              subtitle=f"{CONTEXT} · 8 slots / 8 clients · warmed prefix reuse",
                              value_formats=(".2f", ".4f"))
            return
        prefix = load_comparison(args.results_dir, PREFIX_VARIANTS)
        budget = load_comparison(args.results_dir, BUDGET_VARIANTS)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    export_comparison(prefix, args.output_dir / "prefix_caching",
                      "Prefix reuse (256 tokens per scheduling step)", include_prefix_hits=True)
    export_comparison(budget, args.output_dir / "chunked_prefill",
                      "Token budget per scheduling step (prefix reuse disabled)")


if __name__ == "__main__":
    main()
