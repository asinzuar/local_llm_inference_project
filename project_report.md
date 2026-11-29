# High-Performance LLM Inference and Serving

**High Performance Computing Capstone Project — Rahul Chhiber**  
**Working draft**

## 1. Project Objective

Deploy an open-weight large language model (LLM) on a Windows laptop and evaluate how to serve it efficiently within an 8 GB GPU memory budget. The central question is: **How much throughput can we gain from batching, quantisation, and better memory management, and what trade-offs do those gains introduce for users waiting for a response?**

We will measure response latency, throughput, and performance under concurrent load. Batching lets the GPU work on multiple requests together, while quantisation stores model weights at lower precision to reduce their memory footprint. We will compare a simulated interactive chatbot, where time to first text matters, with batched structured data extraction, where overall throughput and correct outputs matter. To explain the results, we will compare estimated and observed GPU memory use and investigate whether compute or memory bandwidth limits **prefill** (processing the prompt) and **decode** (generating the reply).

## 2. Starting Point / Baseline

The reference is the **November 29, 2026 one-active-sequence run** recorded in the [experiment journal](local_llm_journal.md#8-conclusion-baseline-for-progressive-optimization). We chose `Qwen/Qwen3-4B-AWQ` on vLLM because it successfully served requests with room for the **key–value (KV) cache**, which stores attention data for tokens the model has already processed. The tested 8B AWQ configurations loaded their weights in vLLM but did not leave room for that cache. vLLM also exposed server metrics for queueing and generation, which let us distinguish what the user experiences from what the server is doing. See [journal sections 6–7](local_llm_journal.md#6-qwen3-8b-awq-startup-in-vllm) for the startup evidence.

### Server and workload

| Setting | Baseline configuration |
|---|---|
| Serving engine | Docker image `vllm/vllm:v0.34.0` under WSL2 and Docker Desktop |
| Model and precision | `Qwen/Qwen3-4B-AWQ`; 4-bit quantised weights and FP16 (16-bit floating-point) activations |
| Context limit | `--max-model-len 2048` (prompt and generated tokens combined) |
| Scheduler limits | `--max-num-seqs 1 --max-num-batched-tokens 256` (one active sequence; up to 256 tokens per scheduling step) |
| GPU memory budget | `--gpu-memory-utilization 1.0`; final KV-cache allocation was 2.53 GiB, with 18,432 token slots across its blocks |
| Client workload | 100 unique prompts from [benchmark_prompts.txt](benchmark_workloads/short_chats/benchmark_prompts.txt), shuffled with seed `42`; up to four requests in flight |
| Generation settings | Streamed chat replies, thinking disabled, temperature `0`, up to 128 output tokens per request |
| Prefix reuse | Each request used a unique `cache_salt` so it could not reuse another request's prompt cache; normal KV caching within each request still operated |

The server used `--dtype float16`, with compilation and CUDA graphs enabled, and FlashAttention 2 with a paged KV cache. **This is a one-sequence reference, not an unoptimised runtime.** Up to four client requests were in flight, but the server could work on only one sequence at a time; the other requests could wait in the queue.

Benchmark command (PowerShell, with the matching vLLM server already running):

```powershell
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 100 --max-tokens 128 --seed 42
```

### Observed performance

| Metric | Reference run |
|---|---:|
| Requests completed / failed | 100 / 0 |
| Total benchmark time | 152.93 s |
| Request throughput | 0.65 requests/s |
| Aggregate output throughput | 81.8 tokens/s |
| Prompt / output tokens | 2,518 / 12,517 |
| Replies reaching the output cap | 93 / 100 |
| Client time to first text, median / p95 | 4.70 / 4.74 s |
| Client end-to-end latency, median / p95 | 6.23 / 6.27 s |
| Mean server queue time / inter-token time | 4.46 s / 12.06 ms |
| Peak sampled queue depth / KV-cache occupancy | 3 requests / 1.0% |
| Sampled GPU utilisation, mean / peak | 97.6% / 100% |
| Peak sampled GPU memory use, device-wide | 5,413 / 8,188 MiB |
| Prefix-cache hits | 0 of 2,518 queried tokens |

Time to first text measures how long the client waited for the first nonempty streamed text. End-to-end latency includes the rest of the reply; p95 is the value at or below which roughly 95% of requests fell. The mean server queue time shows that waiting for the single active slot was a substantial part of the user experience. These figures come from one recorded run, not repeated trials. With 93 replies reaching the output cap, this is a useful controlled workload for comparison, not a claim about typical chat latency.

## 3. Hardware Specifications

We chose the **local Windows laptop** rather than a cloud GPU. The laptop is available for repeat runs, and its limited GPU memory makes the trade-off between model weights, context length, and concurrent requests measurable. The 4B AWQ smoke test confirmed that this model could serve requests on the laptop before we used it for the baseline.

| Component | Specification |
|---|---|
| CPU | AMD Ryzen 7 7840HS, x86-64 (AMD64) |
| Inference GPU | NVIDIA GeForce RTX 4060 Laptop GPU, Ada Lovelace, 3,072 CUDA cores |
| GPU memory | 8 GB GDDR6 on a 128-bit bus; `nvidia-smi` reported 8,188 MiB total |
| System memory | 16 GB RAM (2 × 8 GB at 5,600 MT/s) |
| Integrated GPU | AMD Radeon 780M; not used for the vLLM baseline |
| Host and serving environment | Windows host; vLLM in a Linux container via WSL2 and Docker Desktop |
| NVIDIA driver | `nvidia-smi` reported driver `621.40` and CUDA UMD `13.5` after the update. The latter is a driver-reported version, not evidence of a Windows CUDA Toolkit installation. |

Source: [experiment journal, hardware and driver baseline](local_llm_journal.md#1-hardware-and-driver-baseline).
