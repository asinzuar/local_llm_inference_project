"""Plot the official short-chat scaling benchmarks from their saved run logs."""

import argparse
import re
from dataclasses import dataclass
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parent
EXPERIMENTS = (
    ("2026-11-29-baseline", 1),
    ("2026-11-29-continuous-batching", 4),
    ("2026-11-29-continuous-batching-12", 12),
    ("2026-11-29-continuous-batching-24", 24),
    ("2026-11-29-continuous-batching-96", 96),
)
NUMBER = r"\d+(?:\.\d+)?"
PERCENTILES = (
    ("p50", "#0072B2", "o", "-"),
    ("p95", "#00856B", "s", "--"),
    ("p99", "#B44900", "D", ":"),
)
CONTEXT = "Qwen3-4B-AWQ on RTX 4060 Laptop GPU · 100 short-chat requests per run"
X_LABEL = "Server slots / max client requests in flight (1 / 4 is the baseline)"


@dataclass(frozen=True)
class Run:
    concurrency: int
    requests: int
    seconds: float
    prompt_tokens: int
    output_tokens: int
    cap_hits: int
    prefix_hits: int
    prefix_queries: int
    output_cap: int
    seed: int
    ttft: tuple[float, float, float]
    end_to_end: tuple[float, float, float]
    tpot: tuple[float, float, float]
    itl: float
    prefill_ms: float
    queue_ms: float
    kv_mean: float
    kv_peak: float
    waiting_mean: float
    waiting_peak: float

    @property
    def workload(self):
        return (self.requests, self.prompt_tokens, self.output_tokens, self.cap_hits,
                self.prefix_hits, self.output_cap, self.seed)


@dataclass(frozen=True)
class Experiment:
    slots: int
    cache_slots: int
    runs: list[Run]

    @property
    def label(self):
        return f"{self.slots} / {self.runs[0].concurrency}"


def read_field(text, pattern, path):
    match = re.search(pattern, text, re.MULTILINE)
    if match is None:
        raise ValueError(f"{path}: missing expected field ({pattern})")
    return match.groups()


def parse_run(path):
    text = path.read_text(encoding="utf-8-sig")

    def field(pattern):
        return read_field(text, pattern, path)

    def percentiles(label, unit):
        values = field(
            rf"^{re.escape(label)}: mean {NUMBER}, p50 ({NUMBER}), p95 ({NUMBER}), "
            rf"p99 ({NUMBER}), max {NUMBER} {re.escape(unit)} \(n=\d+\)$"
        )
        return tuple(map(float, values))

    requests, concurrency, output_cap, seed = map(int, field(
        r"^[^\n]+: (\d+) requests drawn from \d+ unique prompts, up to (\d+) in flight, "
        r"max (\d+) output tokens per request, seed (\d+)$"
    ))
    done, total, failures, seconds = field(
        rf"^Completed (\d+)/(\d+); failed (\d+); wall time ({NUMBER}) s$"
    )
    if int(done) != requests or int(total) != requests or int(failures) or float(seconds) <= 0:
        raise ValueError(f"{path}: expected a successful, complete benchmark run")
    prompt_tokens, output_tokens, cap_hits = map(int, field(
        r"^Tokens: (\d+) prompt \+ (\d+) output; (\d+) responses hit max-tokens$"
    ))
    prefix_hits, prefix_queries = map(int, field(r"^  Prefix cache: (\d+) hit / (\d+) queried tokens"))
    itl, = field(rf"^  Inter-token: mean ({NUMBER}) ms,")
    prefill, = field(rf"^  Prefill: mean ({NUMBER}) ms,")
    queue, = field(rf"^  Queue: mean ({NUMBER}) ms,")
    kv_mean, kv_peak = map(float, field(
        rf"^    KV cache occupied: mean ({NUMBER}), peak ({NUMBER}) %$"
    ))
    waiting_mean, waiting_peak = map(float, field(
        rf"^    Waiting: mean ({NUMBER}), peak ({NUMBER}) requests$"
    ))
    return Run(concurrency, requests, float(seconds), prompt_tokens, output_tokens, cap_hits,
               prefix_hits, prefix_queries, output_cap, seed, percentiles("Time to first text (TTFT)", "ms"),
               percentiles("End-to-end latency", "ms"), percentiles("Client TPOT estimate", "ms/token"),
               float(itl), float(prefill), float(queue), kv_mean, kv_peak, waiting_mean, waiting_peak)


def read_kv_capacity(startup):
    slots, = read_field(startup.read_text(encoding="utf-8-sig"), r"GPU KV cache size: ([\d,]+) tokens", startup)
    return int(slots.replace(",", ""))


def load_experiments(results_dir):
    experiments = []
    for directory, slots in EXPERIMENTS:
        path = results_dir / directory
        runs = [parse_run(log) for log in sorted(path.glob("run-*.txt"))]
        if not runs:
            raise ValueError(f"{path}: no measured run logs found")
        if any(run.concurrency != runs[0].concurrency for run in runs):
            raise ValueError(f"{path}: client concurrency changed between repetitions")
        experiments.append(Experiment(slots, read_kv_capacity(path / "server-startup-excerpt.txt"), runs))
    control = experiments[0].runs[0].workload
    if any(run.workload != control for experiment in experiments for run in experiment.runs):
        raise ValueError("The selected runs differ in workload, token counts, cap hits, or cache hits")
    return experiments


def make_figure(title, labels, note, panels=1, *, subtitle=CONTEXT, xlabel=X_LABEL):
    fig, axes = plt.subplots(1, panels, figsize=(10.5, 5.2), squeeze=False)
    fig.subplots_adjust(left=0.10, right=0.96, top=0.79, bottom=0.24, wspace=0.38)
    fig.suptitle(title, x=0.10, y=0.97, ha="left", fontsize=21, fontweight="bold")
    fig.text(0.10, 0.865, subtitle, color="#42546B")
    fig.supxlabel(xlabel, y=0.102, fontsize=11)
    fig.text(0.10, 0.032, note, fontsize=9, color="#42546B")
    for ax in axes[0]:
        ax.set_xticks(range(len(labels)), labels)
        ax.margins(x=0.12)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#DEE5EE", linewidth=0.8)
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["bottom", "left"]].set_color("#AFBAC9")
        ax.tick_params(length=0, pad=6)
    return fig, axes[0]


def draw_series(ax, rows, color, marker="o", style="-", label=None, centers=None, offset=0):
    if centers is None:
        centers = [median(row) for row in rows]
    xs = [index + offset for index in range(len(rows))]
    lower = [center - min(row) for center, row in zip(centers, rows, strict=True)]
    upper = [max(row) - center for center, row in zip(centers, rows, strict=True)]
    ax.errorbar(xs, centers, yerr=(lower, upper), label=label, color=color, linestyle=style,
                marker=marker, linewidth=1.6, markersize=6, capsize=3)
    return centers


def save(fig, filename):
    fig.savefig(filename, dpi=180, facecolor="white")
    plt.close(fig)


def plot_percentiles(experiments, destination, title, attribute, unit, scale=1, log=False,
                     *, annotate_median=False, legend_above=False, **figure_options):
    fig, (ax,) = make_figure(
        title, [experiment.label for experiment in experiments],
        "Points: median of the run-level percentiles. Whiskers: min–max across runs. "
        "Percentiles are not pooled.",
        **figure_options,
    )
    for index, (label, color, marker, style) in enumerate(PERCENTILES):
        rows = [[getattr(run, attribute)[index] * scale for run in experiment.runs]
                for experiment in experiments]
        offset = (index - 1) * 0.045
        centers = draw_series(ax, rows, color, marker, style, label, offset=offset)
        if index == 0 and annotate_median:
            annotate_values(ax, centers, ",.1f", offset=offset)
    ax.set_ylabel(unit)
    if log:
        ax.set_yscale("log")
        ax.set_yticks((50, 100, 200, 500, 1000, 2000, 5000))
        ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:,.0f}"))
    else:
        ax.set_ylim(bottom=0)
    if legend_above:
        ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1), ncols=3, frameon=False)
    else:
        ax.legend(loc="upper center", ncols=3, frameon=False)
    save(fig, destination)


def annotate_values(ax, values, style, *, offset=0, lift=8):
    for x, value in enumerate(values):
        ax.annotate(format(value, style), (x + offset, value), xytext=(0, lift),
                    textcoords="offset points", ha="center", fontsize=9)


def plot_server_itl(experiments, destination, **figure_options):
    fig, (ax,) = make_figure(
        "Server inter-token latency (ITL)", [experiment.label for experiment in experiments],
        "Points: median of vLLM’s mean inter-token gap per run. Whiskers: min–max across runs.",
        **figure_options,
    )
    values = draw_series(ax, [[r.itl for r in e.runs] for e in experiments], "#0072B2")
    annotate_values(ax, values, ".2f")
    ax.set_ylim(0, max(values) * 1.20)
    ax.set_ylabel("Milliseconds per token gap")
    save(fig, destination)


def plot_throughput(experiments, destination, *, value_formats=(",.0f", ".2f"), **figure_options):
    fig, axes = make_figure(
        "Whole-run throughput", [experiment.label for experiment in experiments],
        "Points: total count ÷ summed logged wall time. Whiskers: min–max of individual run rates.",
        panels=2,
        **figure_options,
    )
    for ax, attribute, unit, color, style in zip(
        axes, ("output_tokens", "requests"), ("Output tokens/s", "Successful requests/s"),
        ("#0072B2", "#00856B"), value_formats, strict=True,
    ):
        rows = [[getattr(r, attribute) / r.seconds for r in e.runs] for e in experiments]
        combined = [sum(getattr(r, attribute) for r in e.runs) / sum(r.seconds for r in e.runs)
                    for e in experiments]
        draw_series(ax, rows, color, centers=combined)
        annotate_values(ax, combined, style)
        ax.set_ylim(0, max(combined) * 1.17)
        ax.set_ylabel(unit)
    save(fig, destination)


def plot_latency_throughput(experiments, destination):
    fig, (rate_ax, latency_ax) = make_figure(
        "", [e.label for e in experiments], "", panels=2, subtitle="",
        xlabel="Server slots / max client requests in flight",
    )
    fig.set_size_inches(10.5, 3.85)
    fig.subplots_adjust(left=0.10, right=0.97, top=0.82, bottom=0.25, wspace=0.35)
    for ax in (rate_ax, latency_ax):
        ax.tick_params(labelsize=11)
    rates = [[r.output_tokens / r.seconds for r in e.runs] for e in experiments]
    combined = [sum(r.output_tokens for r in e.runs) / sum(r.seconds for r in e.runs)
                for e in experiments]
    draw_series(rate_ax, rates, "#0072B2", centers=combined)
    annotate_values(rate_ax, combined, ",.0f")
    rate_ax.set_ylim(0, max(combined) * 1.20)
    rate_ax.set_ylabel("Aggregate output tokens/s", fontsize=11)

    for label, attr, color, marker, style in (
        ("First text", "ttft", "#00856B", "o", "-"),
        ("Full reply", "end_to_end", "#B44900", "s", "--"),
    ):
        rows = [[getattr(r, attr)[0] / 1000 for r in e.runs] for e in experiments]
        draw_series(latency_ax, rows, color, marker, style, label)
    latency_ax.set_yscale("log")
    latency_ax.set_ylim(0.04, 10)
    latency_ax.set_yticks((0.05, 0.1, 0.5, 1, 5, 10))
    latency_ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("{x:g}"))
    latency_ax.set_ylabel("Median client latency (s, log scale)", fontsize=11)
    latency_ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1), frameon=False, ncols=2)
    save(fig, destination)


def plot_kv_occupancy(experiments, destination, **figure_options):
    fig, (ax,) = make_figure(
        "KV-cache occupancy", [f"{e.label}\n{e.cache_slots:,} KV slots" for e in experiments],
        "Mean: median of run means. Peak: highest sample across runs. Whiskers: run-level min–max.",
        **figure_options,
    )
    draw_series(ax, [[r.kv_mean for r in e.runs] for e in experiments],
                "#0072B2", label="Sampled mean")
    run_peaks = [[r.kv_peak for r in e.runs] for e in experiments]
    peaks = draw_series(ax, run_peaks, "#B44900", marker="D", style="--",
                        label="Highest sampled peak", centers=[max(row) for row in run_peaks])
    annotate_values(ax, peaks, ".1f")
    ax.axhline(100, color="#77889A", linestyle=":", linewidth=1)
    ax.set_ylim(0, 115)
    ax.set_yticks(range(0, 101, 20))
    ax.set_ylabel("Percent of each server’s reserved KV pool")
    ax.legend(loc="upper left", ncols=2, frameon=False)
    save(fig, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=ROOT / "benchmark_results" / "short_chats")
    parser.add_argument("--output-dir", type=Path,
                        default=ROOT / "benchmark_plots" / "short_chats" / "batching_scaling")
    args = parser.parse_args()
    try:
        experiments = load_experiments(args.results_dir)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for filename, title, attribute, unit, scale, log in (
        ("ttft.png", "Client time to first text (TTFT)", "ttft", "Milliseconds (log scale)", 1, True),
        ("end_to_end_latency.png", "Client end-to-end latency", "end_to_end", "Seconds", 0.001, False),
        ("tpot.png", "Client time per output token (estimated TPOT)", "tpot", "Milliseconds per token", 1, False),
    ):
        plot_percentiles(experiments, args.output_dir / filename, title, attribute, unit, scale, log)
    plot_server_itl(experiments, args.output_dir / "server_itl.png")
    plot_throughput(experiments, args.output_dir / "throughput.png")
    plot_latency_throughput(experiments, args.output_dir / "latency_throughput.png")
    plot_kv_occupancy(experiments, args.output_dir / "kv_cache_occupancy.png")
    print(f"Saved seven PNGs from {sum(len(e.runs) for e in experiments)} runs to {args.output_dir}")


if __name__ == "__main__":
    main()
