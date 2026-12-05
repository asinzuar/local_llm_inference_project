# High Performance LLM Inference and Serving - HPC Course Project - Rahul Chhiber

## Objective
Deploy and optimise an open-source LLM using batching, quantisation and efficient memory management. Evaluate inference latency, throughput and concurrent-user performance.

## Build the Project Report

The final report is maintained in [project_report.tex](project_report.tex). See the [work report](work_report.md) for experiment notes and results.

On Windows, install MiKTeX if needed:

```powershell
winget install --id MiKTeX.MiKTeX --exact
```

Open a new PowerShell window after installing MiKTeX. From the repository root, if `benchmark_plots/postmortem/overload_30_clients/` is missing, regenerate those plots from the archived runs with `uv run --locked plot_postmortem_results.py --suite overload`.

Build the PDF from the repository root:

```powershell
New-Item -ItemType Directory -Force build | Out-Null
pdflatex --enable-installer -interaction=nonstopmode -halt-on-error -output-directory=build project_report.tex
pdflatex --enable-installer -interaction=nonstopmode -halt-on-error -output-directory=build project_report.tex
```

The second pass resolves cross-references. The PDF is written to `build/project_report.pdf`. Neither plotting nor building the report reruns any benchmarks.

## Plan

- Choose Hardware - Personal Windows Laptop with NVIDIA RTX 4060 GPU with 8 GB VRAM or Cloud
- Choose LLM - Evaluate multiple models to figure out which one fits best for the hardware while being suited to the kind of workloads to be tested
- Choose the Inference workload - real time/ batch, or both. Create simulated workloads
- Choose LLM serving engine - Ollama (Llama.cpp) vs vLLM
- Choose Metrics to be evaluated
- Establish Baseline Performance (batch=1) with chosen model, configuration and workload - Measure throughput, latency and concurrent user performance.
- Calculate the model memory budget from the published model details and compare with the real test stats to see if they match
- Explore roofline model, across prefill and decode stages, with batch
- Optimization Techniques to evaluate - Prefix Caching, Paged Attention, Continuous Batching, Chunked Prefill
- Compare performance on different application workloads (Basic chatbot vs batched structured data extraction) and what settings work best for which.

## Benchmark Files

- [Workloads](benchmark_workloads/): source prompts and cases, grouped by application.
- [Results](benchmark_results/): dated experiment records and raw runs, grouped by workload.
- [Plots](benchmark_plots/): figures grouped by workload and comparison. See [short-chat batching scaling](benchmark_plots/short_chats/batching_scaling/) for the existing charts.

## Stretch Goals

- **Open-loop benchmarks:** Send requests on a fixed schedule (for example, four requests every five seconds) regardless of whether earlier requests have finished. Vary the arrival rate and measure queueing, tail latency, and completed requests per second. Compare with the current closed-loop benchmark, which sends a new request only when a client slot frees up.
- **Getting more detailed GPU stats using Nsight Systems:** Capture a timeline of CUDA kernels and memory transfers to see where GPU time goes during prefill and decode, beyond the current `nvidia-smi` samples.
- **Test overload scenarios:** Hold client concurrency at 100 requests in flight and compare 6, 12, 24, and other server active-sequence limits (`--max-num-seqs`). Keep the workload fixed and compare queue depth and delay, tail latency, throughput, and failures.

## Sample vLLM container start command ( To be run in WSL ) 

```
docker run --name vllm-qwen3-4b-batch4 --gpus all \
  -v "$HOME/.cache/huggingface:/root/.cache/huggingface" \
  --env HF_TOKEN \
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
