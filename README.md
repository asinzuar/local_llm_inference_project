# High Performance LLM Inference and Serving - HPC Course Project - Rahul Chhiber

## Objective
Deploy and optimise an open-source LLM using batching, quantisation and efficient memory management. Evaluate inference latency, throughput and concurrent-user performance.

The completed capstone benchmarks two workloads: short chat replies and long-form incident postmortems. The reference setup served `Qwen/Qwen3-4B-AWQ` with vLLM `0.34.0` in Docker Desktop under WSL2, on a Windows laptop with an NVIDIA RTX 4060 Laptop GPU (8 GB VRAM). The [work report](work_report.md) records the methods, results, and limitations; the [stretch goals](#stretch-goals) describe follow-up work.

## Repository Layout

| Path | What it contains |
| --- | --- |
| [`benchmark_vllm.py`](benchmark_vllm.py) | Short-chat client and shared benchmark code: streams responses, measures client latency and throughput, and samples vLLM and GPU metrics. |
| [`benchmark_postmortem.py`](benchmark_postmortem.py) | Long-form benchmark client used for the archived experiments. It is not runnable from a clean checkout as it stands. |
| [`benchmark_workloads/`](benchmark_workloads/) | [Short-chat prompts](benchmark_workloads/short_chats/benchmark_prompts.txt) (one per line) and the [postmortem workload](benchmark_workloads/postmortem/README.md) (a shared system handbook and 32 synthetic incident cases). |
| [`benchmark_results/`](benchmark_results/) | Dated raw runs, environment records, and server logs, grouped into `short_chats/` and `postmortem/`. |
| [`benchmark_plots/`](benchmark_plots/), [`plot_benchmark_results.py`](plot_benchmark_results.py), [`plot_postmortem_results.py`](plot_postmortem_results.py) | Figures and the scripts that turn archived run logs into charts. |
| [`work_report.md`](work_report.md), [`local_llm_journal.md`](local_llm_journal.md), [`roofline_analysis.html`](roofline_analysis.html) | Chronological experiment record, original exploratory journal, and theoretical GPU performance analysis. |
| [`project_report.tex`](project_report.tex) | LaTeX source for the final capstone report. |
| [`pyproject.toml`](pyproject.toml), [`uv.lock`](uv.lock), [`.python-version`](.python-version) | Python 3.14 project setup and locked dependencies. |

## Set Up the Python Tools

Install [uv](https://docs.astral.sh/uv/) and run these commands from the repository root in PowerShell:

```powershell
uv python install 3.14
uv sync --locked
```

You can read the archived results and regenerate plots or build the report without an NVIDIA GPU or a running model server. The GPU and Docker setup is only needed for new inference runs.

## Run a Local Smoke Test

For the reference setup, use WSL2, Docker Desktop with WSL integration enabled, and a Windows NVIDIA driver that supports CUDA in WSL. In **WSL/Bash**, check that `nvidia-smi` sees the GPU and `docker info` can reach Docker, then start the short-chat server:

```bash
docker run -d --name vllm-qwen3-4b-smoke --gpus all \
  -v "$HOME/.cache/huggingface:/root/.cache/huggingface" \
  -p 127.0.0.1:8000:8000 \
  --ipc=host \
  vllm/vllm:v0.34.0 \
  --model Qwen/Qwen3-4B-AWQ \
  --dtype float16 \
  --max-model-len 2048 \
  --max-num-seqs 4 \
  --max-num-batched-tokens 256 \
  --gpu-memory-utilization 1.0
```

The first launch may download the container image and model weights. The mount keeps the model cache between containers. The model is public; no Hugging Face token is required. The server is bound to localhost. If it does not become ready, check `docker logs vllm-qwen3-4b-smoke` and look for port conflicts or insufficient free GPU memory. The `1.0` memory setting matches the archived run and leaves little headroom for other GPU workloads.

In **PowerShell** from the repository root, wait for `/health` to return `200` and confirm the model and context limit. Then run two short requests:

```powershell
(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health).StatusCode
(Invoke-RestMethod http://127.0.0.1:8000/v1/models).data | Select-Object id, max_model_len
uv run --locked benchmark_vllm.py --requests 2 --concurrency 1 --max-tokens 16 --seed 42
```

This run checks that the client and server work together; it is not a performance baseline. Use `uv run --locked benchmark_vllm.py --help` for the available flags. When finished, stop the container with `docker stop vllm-qwen3-4b-smoke`; use `docker start vllm-qwen3-4b-smoke` to reuse it later.

## Reproduce or Extend an Experiment

- Start with a control for the same workload. The [formal short-chat baseline](benchmark_results/short_chats/2026-11-29-baseline/) used one active server sequence and four clients; see the [reproduction protocol](work_report.md#november-29-2026--reproduction-protocol) for the exact commands and settings. For postmortem experiments, the [baseline protocol](work_report.md#november-29-2026--postmortem-baseline-protocol) and [30-client burst protocol](work_report.md#december-5-2026--postmortem-burst-at-30-clients-test-protocol) document how the archived runs were made.
- Both clients are **closed-loop**: a client slot sends another request only after the previous one finishes. `--concurrency` sets the number of requests that clients can have in flight; `--max-num-seqs` limits how many sequences vLLM can process at once. Keep those knobs separate, and distinguish client time to first text and completion latency from vLLM's server-side queue and processing timings.
- State the hypothesis, control, intended change, and metrics before running. Match the model, workload, generation settings, warmup, and cache policy where possible. Run three measured trials per setting when practical, report variability, and check failures, token counts, and output-cap hits. If reporting goodput (successful requests per second within a latency target), define the target before the run.
- Save commands, versions, model revision, server flags, and raw client/server logs without credentials in a new `benchmark_results/<workload>/YYYY-MM-DD-<experiment>/` directory. Keep archived baselines intact and add a dated summary to the [work report](work_report.md). See [`AGENTS.md`](AGENTS.md) for the project's evidence and comparison rules.

## Regenerate Benchmark Plots

Run from the repository root in PowerShell. These commands read archived logs and write figures under `benchmark_plots/`; they do not rerun inference. Use `--output-dir` to write elsewhere when experimenting with plots.

```powershell
uv run --locked plot_benchmark_results.py
uv run --locked plot_postmortem_results.py --suite isolated
uv run --locked plot_postmortem_results.py --suite workload-optimization
uv run --locked plot_postmortem_results.py --suite overload
```

## Build the Project Report

The final report is maintained in [project_report.tex](project_report.tex). See the [work report](work_report.md) for experiment notes and results.

On Windows, install MiKTeX if needed:

```powershell
winget install --id MiKTeX.MiKTeX --exact
```

Open a new PowerShell window after installing MiKTeX. If any report figures are missing, [regenerate the benchmark plots](#regenerate-benchmark-plots) first. Then build the PDF from the repository root:

```powershell
New-Item -ItemType Directory -Force build | Out-Null
pdflatex --enable-installer -interaction=nonstopmode -halt-on-error -output-directory=build project_report.tex
pdflatex --enable-installer -interaction=nonstopmode -halt-on-error -output-directory=build project_report.tex
```

The second pass resolves cross-references. The PDF is written to the `build/` directory. Neither plotting nor building the report reruns any benchmarks.

<a name="plan"></a>

## Plan followed

- Choose Hardware - Personal Windows Laptop with NVIDIA RTX 4060 GPU with 8 GB VRAM or Cloud
- Choose LLM - Evaluate multiple models to figure out which one fits best for the hardware while being suited to the kind of workloads to be tested
- Choose the Inference workload - real time/ batch, or both. Create simulated workloads
- Choose LLM serving engine - Ollama (Llama.cpp) vs vLLM
- Choose Metrics to be evaluated
- Establish Baseline Performance (batch=1) with chosen model, configuration and workload - Measure throughput, latency and concurrent user performance.
- Calculate the model memory budget from the published model details and compare with the real test stats to see if they match
- Explore roofline model, across prefill and decode stages, with batch
- Optimization Techniques to evaluate - Prefix Caching, Paged Attention, Continuous Batching, Chunked Prefill

## Stretch Goals

- **Open-loop benchmarks:** Send requests on a fixed schedule (for example, four requests every five seconds) regardless of whether earlier requests have finished. Vary the arrival rate and measure queueing, tail latency, and completed requests per second. Compare with the current closed-loop benchmark, which sends a new request only when a client slot frees up.
- **Getting more detailed GPU stats using Nsight Systems:** Capture a timeline of CUDA kernels and memory transfers to see where GPU time goes during prefill and decode, beyond the current `nvidia-smi` samples.
- **FP8 KV cache:** Repeat the 12-slot, 30-client postmortem burst with an FP8 cache instead of FP16. FP8 is expected to halve the cache payload per token. Keep the model, workload, and server settings fixed, and check actual cache capacity, preemptions, tail latency, throughput, and report quality.
