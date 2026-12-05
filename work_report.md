# Work Report: High-Performance LLM Inference and Serving

**HPC Capstone — Rahul Chhiber**

This report records decisions, experiments, and results in the order of the [README plan](README.md#plan). Earlier exploration remains in the [experiment journal](local_llm_journal.md).

## Project Objective

### November 29, 2026

Deploy an open-weight large language model (LLM), starting on a Windows laptop with an NVIDIA RTX 4060 Laptop GPU and 8 GB of GPU memory. The central question is: **How do batching, quantisation, and memory management affect how much work the server can handle and how long users wait as more requests arrive at once?**

- **Batching** lets the GPU work on multiple requests together. It can increase total throughput, but the impact on each user's wait needs to be measured.
- **Quantisation** represents model weights at lower precision to reduce their memory use. That can leave more room for requests in progress, but lower precision does not automatically mean faster inference.
- **Memory management** determines how the server uses the space left after loading the model, including space for attention data saved from tokens it has already processed.

Measure throughput in completed requests per second and generated tokens per second. Measure latency both as the wait for the first streamed text and as the time to complete the reply. Under concurrent load, distinguish time spent waiting in the server queue from time spent processing prompts and generating replies.

Start with an interactive chatbot workload, where users notice the wait for the first text. If batch structured data extraction is added later, evaluate total throughput and output correctness. Use estimated and observed GPU memory use to explain what fits, and investigate whether computation or the rate at which data moves through GPU memory limits **prefill** (processing the prompt) and **decode** (generating the reply).

## 1. Hardware Selection

### November 29, 2026

**Decision:** Use my personal Windows laptop with its NVIDIA GeForce RTX 4060 Laptop GPU (8 GB of GPU memory) rather than a cloud GPU. I made this choice after testing whether the laptop could run open-weight models with several billion parameters, not just a small test model.

- [Ollama test, journal §2](local_llm_journal.md#2-ollama-qwen3-8b-at-4k-and-8k): The quantised Qwen3 8B answered a test prompt, and Ollama reported that the model was fully on the GPU at both 4,096- and 8,192-token context settings. That showed the configuration fit, not how fast it would serve requests under load.
- [vLLM startup tests, journal §§6–7](local_llm_journal.md#6-qwen3-8b-awq-startup-in-vllm): The 8B AWQ weights loaded, but the tested configurations could not allocate space for the key–value (KV) cache, which stores attention data for tokens already processed. The 4B AWQ model started successfully, allocated a 2.53 GiB GPU KV cache, and completed all 100 requests in the [November 29 reference run, journal §8](local_llm_journal.md#8-conclusion-baseline-for-progressive-optimization).

**What this establishes:** The laptop can serve a quantised 4B model under the tested workload, so cloud hardware is not needed to start. Fitting the weights alone does not guarantee that the server can handle requests: the serving engine also needs memory for the cache and other runtime work. Longer prompts and more simultaneous requests may need more memory; the initial tests do not establish those limits or run-to-run variability. Revisit cloud hardware only if a workload the project needs cannot fit on the laptop.

**Next step:** Model selection. Decide which model and quantised checkpoint best balance workload suitability and room for concurrent requests.

## 2. Model Selection

### November 29, 2026

**Question:** Which open-weight text model can serve requests on the 8 GB laptop GPU while leaving enough memory to study batching and concurrent requests?

1. **Shortlist by task and memory budget.** I started with Qwen3 8B as a general-purpose chat model and kept Qwen3 4B as a smaller option. An 8-billion-parameter model at 16 bits per weight needs about 16 GB for weights alone, so I focused on checkpoints (saved model weights) quantised to roughly 4 bits. Llama 3.1 8B Instruct and Gemma 3 4B were discussed but not tested. [Journal §§2–3](local_llm_journal.md#2-ollama-qwen3-8b-at-4k-and-8k)
2. **Check what fits and verify the serving setup.** I first confirmed that quantised Qwen3 8B could answer a prompt in Ollama with the model fully on the GPU. I then used Qwen3 0.6B as a quick functional test for vLLM: it served a chat request after I reduced the context limit. The Ollama result did not establish that the 8B model would fit in vLLM, and the 0.6B test verified the setup rather than model quality. [Ollama test, journal §2](local_llm_journal.md#2-ollama-qwen3-8b-at-4k-and-8k); [vLLM functional test, journal §4](local_llm_journal.md#4-first-docker-vllm-test-qwen3-06b)
3. **Check that the model can serve, not just load.** The Qwen3 8B AWQ checkpoint loaded in vLLM but could not allocate any KV cache in either tested configuration. Switching to Qwen3 4B AWQ with the same settings as the 8B retry let vLLM start at a 2,048-token context limit, allocate 2.53 GiB for the KV cache, and answer a test request. [8B startup attempts, journal §6](local_llm_journal.md#6-qwen3-8b-awq-startup-in-vllm); [4B startup, journal §7](local_llm_journal.md#7-qwen3-4b-awq-successful-startup)
4. **Review sample answers.** I tested Qwen3 4B AWQ on the running batch-1 container with three prompts: a plain-English explanation, a Python coding task, and a support-ticket extraction task that requested JSON. I found all three answers satisfactory. Each finished naturally within the 1,024-output-token cap. The [prompt samples](benchmark_results/short_chats/model_selection/batch1_prompt_samples.md) record the exact prompts and answers.

**Final choice:** Use [`Qwen/Qwen3-4B-AWQ`](https://huggingface.co/Qwen/Qwen3-4B-AWQ) for the serving experiments. AWQ is a weight quantisation method; here it stores most weights at 4-bit precision. This checkpoint left room for the cache and completed all 100 requests in the [November 29 reference run](local_llm_journal.md#8-conclusion-baseline-for-progressive-optimization). The sample answers supported the choice, but this was not a comparison of answer quality across models or a broader validation of extraction accuracy.

**Next step:** Workload selection. Choose which workload to benchmark first.

## 3. Inference Workload Selection

### November 29, 2026

**Decision:** Start with real-time, interactive chat. It keeps the first benchmark simple: send independent prompts, stream the replies, and see how long users wait when several requests are in flight. A batch extraction workload can be added later with its own baseline and correctness checks.

**How I simulate users:** My custom Python script, [`benchmark_vllm.py`](benchmark_vllm.py), draws from [`benchmark_prompts.txt`](benchmark_workloads/short_chats/benchmark_prompts.txt) in a reproducibly shuffled order. It keeps up to a configurable number of requests in flight, starting another as a slot opens until the prompts are exhausted. It records the wait for the first nonempty streamed text and the time to finish each reply. This simulates concurrent single-turn requests, not multi-turn conversations or users pausing between messages.

**Starting workload:** Reuse the [November 29 reference workload](local_llm_journal.md#8-conclusion-baseline-for-progressive-optimization): 100 prompts shuffled with seed `42`, up to four client requests in flight, and a cap of 128 output tokens per reply. Keep client concurrency separate from the server's limit of one active request in that reference: the other requests can queue. The short prompts and capped replies make this a controlled test, not a measure of typical chat latency.

**Scope:** Deferring the offline batch workload does not rule out testing server-side batching, where the GPU works on several interactive requests together.

**Next step:** Serving engine selection. Choose which engine to use for the interactive benchmark.

## 4. LLM Serving Engine Selection

### November 29, 2026

**Decision:** Use vLLM for the concurrent interactive benchmark. I used Ollama for a different question: could the laptop run a model locally and produce answers I found reasonable? It was a simple way to try the quantised Qwen3 8B and verify that it ran fully on the GPU. [Ollama tests, journal §2](local_llm_journal.md#2-ollama-qwen3-8b-at-4k-and-8k)

**Why vLLM:** Ollama was a good fit for personal experimentation, while vLLM is designed for high-throughput serving under concurrent load. It supports continuous batching, which lets new requests join work already in progress as slots open. It also lets me tune how many requests are active at once, how many tokens the engine processes per scheduling step, and how much GPU memory it can use. Its server metrics let me distinguish time spent waiting in the queue from time spent processing prompts and generating replies. Those controls and measurements make it a better fit for testing how to get more out of the laptop GPU. [Concurrent load test, journal §5](local_llm_journal.md#5-concurrent-chat-load-test); [reference configuration, journal §8](local_llm_journal.md#8-conclusion-baseline-for-progressive-optimization)

This was a choice based on the needs of the benchmark, not a head-to-head performance result. The Ollama and vLLM trials did not use matched configurations and workloads.

**Next step:** Choose the evaluation metrics for the interactive benchmark.

## 5. Evaluation Metrics

### November 29, 2026

**Question:** As more users send requests at once, how much work can the server complete without making users wait too long?

| Metric | What I will measure |
|---|---|
| **End-to-end latency** | Time from when the client starts a request until the complete streamed response is received. This includes waiting in the server queue. |
| **Time to first token (TTFT)** | For the user-facing measure, time from request start to the first nonempty streamed text. The client observes a text chunk, not necessarily an individual token, so I will label this **client time to first text** and report vLLM's server TTFT separately. |
| **Time per output token (TPOT) / inter-token latency (ITL)** | TPOT is a per-reply average. The client estimates it by dividing the time between the first and last nonempty text chunks by `output tokens − 1`, using the server's output token count. It skips replies with fewer than two tokens or fewer than two nonempty chunks. A chunk can carry multiple tokens, so this estimate is not the same as vLLM's server-side ITL, which measures gaps between successive output tokens. |
| **Throughput** | Divide the successful request count and the total output token count by the benchmark's elapsed wall time. Report both requests/s and aggregate output tokens/s for the server on this single-GPU laptop, not the streaming speed of one reply. |
| **p50 / p99** | The median and 99th percentile of latency. The median describes a typical request; p99 shows how slow the tail gets. I will report sample sizes and keep p95 for comparison with the earlier runs. With only 100 requests, p99 depends on very few observations. |
| **Goodput** | Successful requests at or below the client end-to-end latency target, divided by the same elapsed time as throughput, in requests per second. Pass `--goodput-target-ms` to enable it; there is no default. Failed requests never count, and replies reaching the configured output cap count as completed, as they do for throughput. I will set a target before comparing configurations and keep it fixed across runs. |

**Implementation:** [`benchmark_vllm.py`](benchmark_vllm.py) now reports p50, p95, and p99 for client end-to-end latency, time to first text, and estimated TPOT. Server queue, prefill, decode, and ITL are reported separately; percentiles estimated from server histogram buckets are approximate. The [November 29 observed reference](local_llm_journal.md#8-conclusion-baseline-for-progressive-optimization) predates these additions.

**Smoke test:** On the existing `vllm-qwen3-4b-batch1` container (vLLM `v0.34.0`, one active sequence), each run completed two requests. The first reported p99 and TPOT but omitted goodput. The loose target counted 2/2 requests (4.36 req/s); the strict target counted 0/2 (0.00 req/s). These thresholds only checked the feature, and the runs were too small to compare performance.

```powershell
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --requests 2 --concurrency 1 --max-tokens 16 --seed 42
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --requests 2 --concurrency 1 --max-tokens 16 --seed 42 --goodput-target-ms 60000
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --requests 2 --concurrency 1 --max-tokens 16 --seed 42 --goodput-target-ms 0.001
```

**Next step:** Establish the one-active-sequence baseline for the interactive workload, using the earlier journal run to reproduce the setup.

## 6. Baseline Performance

### November 29, 2026 — Reproduction protocol

**Purpose:** Reproduce the [earlier journal run](local_llm_journal.md#8-conclusion-baseline-for-progressive-optimization) under the same workload and server settings. The journal run informed the setup; the new repeated measurements will be the project's baseline for later comparisons.

**Control and hypothesis:** Keep the RTX 4060 laptop, `Qwen/Qwen3-4B-AWQ`, vLLM `0.34.0`, and the existing one-active-sequence container unchanged. With four client requests in flight but only one active server slot, I expect a queue to account for most of the wait before the first text appears. There is no optimisation change in this test; it measures the control and its run-to-run variation.

- **Server:** `vllm-qwen3-4b-batch1` under Docker Desktop/WSL2, with `--model Qwen/Qwen3-4B-AWQ --dtype float16 --max-model-len 2048 --max-num-seqs 1 --max-num-batched-tokens 256 --gpu-memory-utilization 1.0`. This is not an unoptimised runtime: it already uses compilation, CUDA graphs, FlashAttention 2, and a paged KV cache.
- **Client:** Stream independent chat prompts from [benchmark_prompts.txt](benchmark_workloads/short_chats/benchmark_prompts.txt), with seed `42`, temperature `0`, thinking disabled, and at most 128 output tokens. Record request and token counts, cap hits, failures, latency percentiles, throughput, and server timing. No goodput target was supplied, so goodput is not measured.
- **Warmup and cache policy:** Send four warmup requests (excluded from the baseline), then run three measured repetitions on the same container without restarting it. Each request gets a unique salt to prevent reuse of prompt prefixes across requests; the KV cache within each request, compiled code, and CUDA graphs remain in use. Check that the runs processed comparable token counts and that prefix-cache hits remained zero.

**Commands (PowerShell):**

```powershell
# Warmup; excluded from baseline results
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 4 --max-tokens 128 --seed 42

# Measured command; run three times
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 100 --max-tokens 128 --seed 42
```

### November 29, 2026 — Official baseline results

**These three repetitions are the baseline for future comparisons.** They ran from 19:42 to 19:50 (UTC+05:30), after the [four-request warmup](benchmark_results/short_chats/2026-11-29-baseline/warmup.txt) completed in 6.56 s. The [environment record](benchmark_results/short_chats/2026-11-29-baseline/environment.txt) confirms the container did not restart. It records the vLLM image ID and cached model revision (not pinned at launch), Docker 29.9.3, NVIDIA driver 621.40, Python 3.14.4, uv 0.11.7, and hashes of the client script, prompts, and dependency lock.

| Metric | [Run 1](benchmark_results/short_chats/2026-11-29-baseline/run-01.txt) | [Run 2](benchmark_results/short_chats/2026-11-29-baseline/run-02.txt) | [Run 3](benchmark_results/short_chats/2026-11-29-baseline/run-03.txt) |
|---|---:|---:|---:|
| Requests completed / failed | 100 / 0 | 100 / 0 | 100 / 0 |
| Prompt / output tokens | 2,518 / 12,517 | 2,518 / 12,517 | 2,518 / 12,517 |
| Replies reaching the 128-token cap | 93 | 93 | 93 |
| Prefix-cache hits / queried tokens | 0 / 2,518 | 0 / 2,518 | 0 / 2,518 |
| Wall time (s) | 152.08 | 151.95 | 151.84 |
| Successful requests/s | 0.66 | 0.66 | 0.66 |
| Aggregate output tokens/s | 82.3 | 82.4 | 82.4 |
| Client time to first text, p50 / p95 / p99 (ms) | 4,683.8 / 4,701.3 / 4,764.9 | 4,680.0 / 4,710.4 / 4,730.6 | 4,676.3 / 4,697.2 / 4,703.3 |
| Client end-to-end latency, p50 / p95 / p99 (ms) | 6,210.0 / 6,229.4 / 6,302.0 | 6,205.4 / 6,235.5 / 6,264.3 | 6,204.2 / 6,225.7 / 6,229.8 |
| Estimated client TPOT, p50 / p95 / p99 (ms/token) | 12.0 / 12.1 / 12.2 | 12.0 / 12.1 / 12.1 | 12.0 / 12.1 / 12.1 |
| Server mean queue time (ms) | 4,442.92 | 4,441.87 | 4,434.71 |
| Server mean prefill / decode time (ms) | 24.94 / 1,494.54 | 24.14 / 1,494.05 | 23.65 / 1,493.43 |
| Server mean ITL (ms) | 12.04 | 12.03 | 12.03 |
| Peak sampled waiting requests / KV-cache occupancy | 3 / 0.8% | 3 / 0.8% | 3 / 0.8% |
| Mean / peak sampled GPU utilisation | 97.8% / 99% | 97.8% / 99% | 97.9% / 99% |
| Peak sampled device-wide VRAM (MiB) | 6,061 | 6,061 | 6,061 |

**Repeatability:** Client and server token counts agreed, and all three runs produced identical token counts and cap-hit counts. Over 455.87 s of measured wall time, 300 requests and 37,551 output tokens give **0.658 requests/s and 82.37 output tokens/s**. Wall time varied by only 0.24 s across runs. Each client percentile above is from 100 requests in that run, not a pooled estimate. The end-to-end p99 ranged from 6.230 to 6.302 s; with 100 requests per run it reflects very few slow observations.

**Interpretation:** Mean queue time was about **4.44 s**, roughly **99% of mean server time to first token**. The scheduler kept one request active and sampled up to three waiting. Once a reply began, its client TPOT was around 12 ms/token. In this setup the main reason users waited for text was the queue, not slow token-by-token streaming. The GPU utilisation figures are device-wide samples, not evidence of what limits decode speed.

**Difference from the journal run:** The workload and server flags matched, but the new [server startup log](benchmark_results/short_chats/2026-11-29-baseline/server-startup-excerpt.txt) shows a final KV cache of **23,040 tokens (3.16 GiB)**, compared with **18,432 tokens (2.53 GiB)** in the journal. Device-wide VRAM peaked at **6,061 MiB**, versus **5,413 MiB** in the journal. Even with this difference, peak cache occupancy was only 0.8% in the new runs, and throughput was close to the earlier 81.8 tokens/s. This was not a controlled test of cache sizing; the older measurements remain historical context, not comparison denominators.

**Limitations:** These are three consecutive runs in one session. With 93 of 100 replies reaching the cap each time, this baseline is useful for controlled comparisons on short prompts, not for predicting typical chat latency, long-prompt behaviour, or goodput under a latency target.

**Next step:** Calculate the model's GPU memory budget and compare it with the allocations observed in this baseline.

## 7. Model Memory Budget

### November 29, 2026

**Result:** Qwen3-4B-AWQ needs about **2.48 GiB for weights and quantisation data** and **144 KiB of FP16 KV cache per token**. The official baseline's vLLM startup log reported **2.50 GiB for model loading** and **3.16 GiB for the full cache pool**.

#### Weights

A first estimate of 4 billion parameters at 4 bits each gives **2.00 GB (1.86 GiB)**. That underestimates this checkpoint: AWQ quantises the attention and feed-forward weights, but the token embeddings and normalisation weights remain 16-bit. AWQ also stores a scale and a zero-point for each group of 128 quantised weights.

Using the [published checkpoint config](https://huggingface.co/Qwen/Qwen3-4B-AWQ/blob/74d4bd2bd4bff9cafc9345221320bffb08b406a3/config.json), the 36 layers contain `36 × [2 × 2,560 × 128 × (32 + 8) + 3 × 2,560 × 9,728] = 3,633,315,840` quantised weights. The first term counts the attention projections (query, key, value, and output); the second counts the three feed-forward projections. The token embedding table is shared with the output layer, so it is counted once.

| Component | Calculation | Bytes |
|---|---|---:|
| Packed 4-bit weights | `3,633,315,840 × 0.5` | 1,816,657,920 |
| AWQ scales and zero-points | `28,385,280 groups × (2 + 0.5) bytes` | 70,963,200 |
| 16-bit embeddings and normalisation weights | `(151,936 × 2,560 + 196,096) × 2` | 778,304,512 |
| **Total tensor payload** | | **2,665,925,632 (2.67 GB / 2.483 GiB)** |

There are `36 × (2 × 2,560 + 2 × 128) + 2,560 = 196,096` normalisation weights. The [cached Safetensors header](benchmark_results/short_chats/2026-11-29-baseline/model-memory-evidence.txt) independently confirms the payload and shows that the 16-bit embeddings and normalisation weights are stored as BF16, while the AWQ scales are FP16. The file itself also includes a roughly 100 KiB header. On disk, the checkpoint size is not a GPU allocation; the measured **2.50 GiB** vLLM model-loading figure is the runtime comparison and excludes the later KV-cache allocation.

#### KV cache per token

Using the supplied formula:

```text
KV bytes/token = 2 × layers × KV heads × head dimension × bytes/element
               = 2 × 36 × 8 × 128 × 2
               = 147,456 bytes/token = 144 KiB/token
```

The first `2` counts the key and the value; the last `2` is the number of bytes per FP16 element. Use **8 KV heads**, not 32 query heads: Qwen3 uses grouped-query attention, so four query heads share each KV head. The [engine log](benchmark_results/short_chats/2026-11-29-baseline/model-memory-evidence.txt) shows `kv_cache_dtype=auto` with `dtype=torch.float16`. AWQ's 4-bit weight storage does not make the KV cache 4-bit.

| Capacity | Estimated KV memory |
|---|---:|
| One 64-token cache block | 9 MiB |
| One full 2,048-token sequence (prompt and reply combined) | 288 MiB |
| The baseline's 23,040-token pool (360 blocks) | 3,240 MiB = **3.164 GiB** |

**Check against the official baseline:** The calculated pool size matches the [vLLM startup allocation of 3.16 GiB](benchmark_results/short_chats/2026-11-29-baseline/server-startup-excerpt.txt). Adding that pool to the reported model-loading figure gives roughly **5,800 MiB**, versus **6,061 MiB** sampled device-wide in the benchmark. The remaining **~261 MiB** is not a direct measurement of one component: the device reading includes memory outside the weights and KV cache, and the two figures use different accounting scopes. The server allocates the pool to serve requests; the benchmark's 0.8% peak occupancy measures how much of the pool was in use, not how much GPU memory was allocated. No new benchmark was needed for this check.

#### Batch-1 decode bandwidth estimate

The [RTX 4060 Laptop GPU](https://www.notebookcheck.net/NVIDIA-GeForce-RTX-4060-Laptop-GPU-Benchmarks-and-Specs.675692.0.html) has a theoretical peak VRAM bandwidth of **256 GB/s** (`16 Gbit/s per pin × 128 bits ÷ 8`). If each decode step for one active sequence reads the model weights and quantisation data from VRAM once and sustains that peak bandwidth, the supplied formula gives:

```text
Batch-1 decode ceiling ≈ peak VRAM bandwidth ÷ weight bytes per token
                      = 256,000,000,000 bytes/s ÷ 2,665,925,632 bytes/token
                      ≈ 96.0 output tokens/s
```

The [official baseline](#november-29-2026--official-baseline-results) measured **82.37 output tokens/s** across the full workload, about **86% of this estimate**. That ratio is not a bandwidth measurement: the baseline includes prompt processing and request overhead, and the estimate ignores other VRAM traffic such as KV-cache reads and writes. It also assumes the full weight payload comes from VRAM on every decode step, rather than measuring how much is served from on-chip cache.

The full roofline analysis is deferred until the end of the project.

### December 5, 2026 — Roofline analysis draft

Created the standalone [roofline analysis](roofline_analysis.html) for later integration into the project report. It compares modelled prefill and decode arithmetic intensity at several batch sizes against the laptop's theoretical memory and compute ceilings. A separate panel uses archived short-chat and postmortem burst measurements to show where queueing and KV-cache capacity affect user latency. No new benchmarks or GPU counter measurements were made; the modelled points are not measured kernel performance.

## 8. Progressive Optimisation

### November 29, 2026 — Continuous batching: test protocol

**Question and hypothesis:** At four client requests in flight, does letting vLLM work on up to four sequences at once increase throughput and reduce queueing? I expect the server to complete more output tokens per second and users to see the first text sooner. A single reply may not stream faster: its token generation can compete with the other active replies.

**Control and single change:** Use the [three official one-active-sequence runs](#november-29-2026--official-baseline-results) as the control. Switch from `vllm-qwen3-4b-batch1` to the existing `vllm-qwen3-4b-batch4`. The container image, model, and explicit server flags match except for `--max-num-seqs 1` versus `4`. Both use vLLM's continuous-batching scheduler; the experiment changes how many sequences it can schedule together, not whether the scheduler is enabled. A separate server process is required, so compare startup logs for any differences in automatic allocations.

**Fixed workload and metrics:** Use the same 100 prompts, seed `42`, four client requests in flight, 128-output-token cap, temperature `0`, and thinking disabled. Keep unique salts per request so prompt prefixes are not reused. Run a four-request warmup, exclude it from the results, and then run three repetitions. Compare throughput, client time to first text and end-to-end latency (p50/p95/p99), estimated client TPOT, server queue time and inter-token latency, and observed memory use. Verify completions, failures, token counts, cap hits, and cache hits before comparing. No goodput target is supplied, matching the baseline.

**Commands (PowerShell):**

```powershell
docker stop vllm-qwen3-4b-batch1
docker start vllm-qwen3-4b-batch4
# After /health and /v1/models confirm readiness:
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 4 --max-tokens 128 --seed 42
# Repeat the measured command three times:
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 100 --max-tokens 128 --seed 42
```

### November 29, 2026 — Continuous batching: results

**Allowing four active sequences increased output throughput from 82.37 to 306.01 tokens/s (3.72×).** Median time to first text dropped from about 4.68 s to 53 ms. Individual replies streamed slightly more slowly once they started; the latency improvement came from removing almost all of the queue wait.

The one-slot container was stopped and the four-slot container was started on the same port. The [environment record](benchmark_results/short_chats/2026-11-29-continuous-batching/environment.txt) confirms matching image, cached checkpoint revision, software versions, and client file hashes. After the [four-request warmup](benchmark_results/short_chats/2026-11-29-continuous-batching/warmup.txt) completed in 1.97 s, the three measured runs took place from 20:38 to 20:41 (UTC+05:30). Raw outputs: [run 1](benchmark_results/short_chats/2026-11-29-continuous-batching/run-01.txt), [run 2](benchmark_results/short_chats/2026-11-29-continuous-batching/run-02.txt), and [run 3](benchmark_results/short_chats/2026-11-29-continuous-batching/run-03.txt).

| Metric | Official baseline: 1 active sequence | Variant: up to 4 active sequences |
|---|---:|---:|
| Requests completed / failed, each run | 100 / 0 | 100 / 0 |
| Prompt / output tokens, each run | 2,518 / 12,517 | 2,518 / 12,517 |
| Replies reaching the cap, each run | 93 | 93 |
| Prefix-cache token hits, each run | 0 | 0 |
| Wall time per run (s) | 151.84–152.08 | 40.89–40.91 |
| Successful requests/s, combined | 0.658 | 2.445 |
| Aggregate output tokens/s, combined | 82.37 | 306.01 |
| Client time to first text, p50 / p95 / p99 (ms) | 4,676–4,684 / 4,697–4,710 / 4,703–4,765 | 52.2–53.1 / 67.4–73.7 / 70.4–76.0 |
| Client end-to-end latency, p50 / p95 / p99 (ms) | 6,204–6,210 / 6,226–6,236 / 6,230–6,302 | 1,635–1,636 / 1,657–1,658 / 1,658–1,668 |
| Estimated client TPOT, p50 (ms/token) | 12.0 | 12.5 |
| Server mean queue time (ms) | 4,434.71–4,442.92 | 0.01 |
| Server mean inter-token latency (ms) | 12.03–12.04 | 12.48 |
| Peak sampled active / waiting requests | 1 / 3 | 4 / 0 |
| Peak sampled KV-cache occupancy | 0.8% | 3.4% |
| Mean GPU utilisation, device-wide samples | 97.8–97.9% | 97.1–97.5% |
| Peak device-wide VRAM (MiB) | 6,061 | 6,009 |

Each range spans the same statistic across the three runs, not a pooled percentile. Combined throughput divides the total requests or output tokens by summed wall time: **455.87 s** for the control and **122.71 s** for the variant. Client and server token counts agreed in all runs. At four slots the server averaged 3.8 active requests, and no waiting requests were observed in the samples. GPU utilisation stayed similar despite the large throughput gain: being busy for about the same fraction of the time does not mean the GPU completed the same amount of work.

**Runtime differences and limits:** The [four-slot startup log](benchmark_results/short_chats/2026-11-29-continuous-batching/server-startup-excerpt.txt) shows 0.04 GiB for CUDA graphs and a final cache pool of 22,528 tokens (3.09 GiB), versus 0.02 GiB and 23,040 tokens (3.16 GiB) in the baseline. These were automatic allocations in separate server starts, not independently controlled settings. Neither test came close to filling its cache. The result applies to four clients on this short, capped workload; it does not establish behaviour under higher concurrency or longer contexts.

The four-slot container was left running after these tests.

### November 29, 2026 — Continuous batching: 12-slot scaling protocol

**Question:** Does tripling both the active-sequence limit and client concurrency, from 4 to 12, triple aggregate output throughput? The [4-slot, 4-client control](#november-29-2026--continuous-batching-results) measured 306.01 output tokens/s, so linear scaling would reach about **918 tokens/s**. That would require keeping the extra slots busy without stretching each generation step much. This test deliberately changes both limits together; it cannot isolate either limit's effect.

**Controls:** Keep the RTX 4060, the same image and cached checkpoint, the 2,048-token context limit, the 256-token scheduling budget, and the existing cache policy. Use the same four-request warmup and three measured runs of the same 100 prompts (seed `42`, 128-output-token cap, temperature `0`, thinking disabled, no prefix reuse). Only the measured client concurrency rises to 12. Compare output tokens/s and requests/s, client latency and TPOT, server timing, active and queued requests, and memory. Check that token counts, cap hits, and failures match before comparing. The public checkpoint is already cached; offline mode prevents a new download and does not change the inference settings.

**Commands (PowerShell; starts Docker through WSL to reuse the existing cache mount):**

```powershell
docker stop vllm-qwen3-4b-batch4
wsl -d Ubuntu-26.04 -e docker run -d --pull=never --name vllm-qwen3-4b-batch12 --gpus all `
    -v '/home/rahul/.cache/huggingface:/root/.cache/huggingface' --env HF_HUB_OFFLINE=1 `
    -p 127.0.0.1:8000:8000 --ipc=host vllm/vllm:v0.34.0 `
    --model Qwen/Qwen3-4B-AWQ --dtype float16 --max-model-len 2048 --max-num-seqs 12 `
    --max-num-batched-tokens 256 --gpu-memory-utilization 1.0
# After /health and /v1/models confirm readiness:
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 4 --max-tokens 128 --seed 42
# Repeat the measured command three times:
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 12 --requests 100 --max-tokens 128 --seed 42
```

### November 29, 2026 — Continuous batching: 12-slot scaling results

**Throughput rose from 306.01 to 805.30 output tokens/s: 2.63×, not 3×.** That is about 88% of the 918 tokens/s linear-scaling target. Users waited a little longer for replies in exchange for the higher total throughput.

After the [four-request warmup](benchmark_results/short_chats/2026-11-29-continuous-batching-12/warmup.txt), the 12-slot container completed three measured runs: [run 1](benchmark_results/short_chats/2026-11-29-continuous-batching-12/run-01.txt), [run 2](benchmark_results/short_chats/2026-11-29-continuous-batching-12/run-02.txt), and [run 3](benchmark_results/short_chats/2026-11-29-continuous-batching-12/run-03.txt). The [environment record](benchmark_results/short_chats/2026-11-29-continuous-batching-12/environment.txt) confirms matching image, checkpoint revision, and benchmark file hashes. Each run completed 100/100 requests with 2,518 prompt tokens, 12,517 output tokens, 93 replies reaching the cap, and zero prefix-cache hits, all matching the four-slot control.

| Metric | 4 slots / 4 clients | 12 slots / 12 clients |
|---|---:|---:|
| Wall time per run (s) | 40.89–40.91 | 15.53–15.56 |
| Successful requests/s, combined | 2.445 | 6.434 |
| Aggregate output tokens/s, combined | 306.01 | 805.30 |
| Client time to first text, p50 / p95 / p99 (ms) | 52.2–53.1 / 67.4–73.7 / 70.4–76.0 | 84.8–101.4 / 122.7–143.2 / 128.6–144.4 |
| Client end-to-end latency, p50 / p95 / p99 (ms) | 1,635–1,636 / 1,657–1,658 / 1,658–1,668 | 1,773–1,776 / 1,786–1,798 / 1,794–1,798 |
| Estimated client TPOT, p50 (ms/token) | 12.5 | 13.2–13.3 |
| Server mean prefill time (ms) | 31.25–31.88 | 57.13–63.85 |
| Server mean inter-token latency (ms) | 12.48 | 13.21–13.29 |
| Server mean queue time (ms) | 0.01 | 0.01–0.02 |
| Average / peak sampled active requests | 3.8 / 4 | 10.1–10.9 / 12 |
| Peak sampled waiting requests | 0 | 0 |
| Peak sampled KV-cache occupancy | 3.4% | 12.5% |
| Peak sampled device-wide VRAM (MiB) | 6,009 | 5,449 |

Ranges span the three run-level results. The combined rates use total measured wall time of 122.71 s and 46.63 s respectively. The scheduler reached 12 active sequences but did not sustain 12 throughout each run, and each reply's server-side token gaps were about 6% longer. Both observations help explain why throughput did not triple. Server prefill also took longer on average, while measured queue time stayed near zero. This test does not isolate the causes of slower per-request processing or the separate effects of raising server slots and client concurrency.

**Memory caveat:** The [12-slot startup log](benchmark_results/short_chats/2026-11-29-continuous-batching-12/server-startup-excerpt.txt) shows more memory kept for transient activations (0.72 vs 0.09 GiB) and a smaller automatic KV pool: **17,920 tokens (2.46 GiB)** versus **22,528 tokens (3.09 GiB)**. The lower device-wide VRAM reading does not mean larger batches inherently save memory. The 12-slot case fit these short requests, but 12 full 2,048-token sequences would exceed its KV pool.

The 12-slot container was left running after these tests.

### November 29, 2026 — Continuous batching: 24-slot scaling protocol

**Question and hypothesis:** Does increasing both limits from 12 to 24 deliver another doubling? The [12-slot, 12-client control](#november-29-2026--continuous-batching-12-slot-scaling-results) measured 805.30 output tokens/s, so linear scaling would reach **1,610.6 tokens/s**. I expect higher throughput if the 24-slot configuration fits, but a smaller-than-2× gain if generation steps take longer or the run spends more time below its active-slot limit.

**Controls:** Keep the same image, offline checkpoint, context limit, 256-token scheduling budget, four-request warmup, and three measured runs of 100 prompts with seed `42` and a 128-output-token cap. Temperature remains `0`, thinking is disabled, and unique salts prevent prefix reuse. The measured client concurrency and the server active-sequence limit both rise to 24; report throughput and latency alongside active slots, VRAM, KV-cache occupancy, and checks for matching token counts, cap hits, and failures.

**Commands (PowerShell; Docker launch through WSL):**

```powershell
docker stop vllm-qwen3-4b-batch12
wsl -d Ubuntu-26.04 -e docker run -d --pull=never --name vllm-qwen3-4b-batch24 --gpus all `
    -v '/home/rahul/.cache/huggingface:/root/.cache/huggingface' --env HF_HUB_OFFLINE=1 `
    -p 127.0.0.1:8000:8000 --ipc=host vllm/vllm:v0.34.0 `
    --model Qwen/Qwen3-4B-AWQ --dtype float16 --max-model-len 2048 --max-num-seqs 24 `
    --max-num-batched-tokens 256 --gpu-memory-utilization 1.0
# After /health and /v1/models confirm readiness:
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 4 --max-tokens 128 --seed 42
# Repeat the measured command three times:
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 24 --requests 100 --max-tokens 128 --seed 42
```

### November 29, 2026 — Continuous batching: 24-slot scaling results

**Throughput rose from 805.30 to about 1,282 output tokens/s: 1.59× (+59%), not 2×.** That is about 80% of the linear-scaling target. The throughput gain came with higher time to first text, longer token gaps, and longer replies in wall-clock time.

After the [four-request warmup](benchmark_results/short_chats/2026-11-29-continuous-batching-24/warmup.txt), the 24-slot container completed three measured runs: [run 1](benchmark_results/short_chats/2026-11-29-continuous-batching-24/run-01.txt), [run 2](benchmark_results/short_chats/2026-11-29-continuous-batching-24/run-02.txt), and [run 3](benchmark_results/short_chats/2026-11-29-continuous-batching-24/run-03.txt). The [environment record](benchmark_results/short_chats/2026-11-29-continuous-batching-24/environment.txt) confirms matching image, cached checkpoint revision, and client file hashes. Each run completed 100/100 requests with 2,518 prompt tokens, 12,517 output tokens, 93 cap hits, and zero prefix-cache hits, matching the 12-slot control.

| Metric | 12 slots / 12 clients | 24 slots / 24 clients |
|---|---:|---:|
| Wall time per run (s) | 15.53–15.56 | 9.76–9.77 |
| Successful requests/s, combined | 6.43 | 10.24 |
| Aggregate output tokens/s, combined | 805.30 | 1,281.60 |
| Client time to first text, p50 / p95 / p99 (ms) | 84.8–101.4 / 122.7–143.2 / 128.6–144.4 | 139.2–154.3 / 226.0–260.7 / 238.0–262.1 |
| Client end-to-end latency, p50 / p95 / p99 (ms) | 1,773–1,776 / 1,786–1,798 / 1,794–1,798 | 2,094–2,121 / 2,157–2,176 / 2,158–2,211 |
| Estimated client TPOT, p50 (ms/token) | 13.2–13.3 | 15.3–15.4 |
| Server mean prefill time (ms) | 57.13–63.85 | 90.65–92.99 |
| Server mean inter-token latency (ms) | 13.21–13.29 | 15.36–15.44 |
| Server mean queue time (ms) | 0.01–0.02 | 2.81–6.01 |
| Average / peak sampled active requests | 10.1–10.9 / 12 | 19.5–19.8 / 24 |
| Peak sampled KV-cache occupancy | 12.5% | 25.5% |
| Peak sampled device-wide VRAM (MiB) | 5,449 (66.5%) | 5,401 (66.0%) |

Ranges span the three run-level statistics. Combined rates use total counts divided by summed wall times (46.63 s and 29.30 s). The server reached 24 active sequences but averaged fewer than 20 in these short runs, and the mean token gap grew by about 16%. Both observations help explain the sublinear gain. The server recorded a few milliseconds of mean queue time even though the live scrapes saw no waiting requests; a brief queue can clear between scrapes.

**Memory and scope:** The [24-slot startup log](benchmark_results/short_chats/2026-11-29-continuous-batching-24/server-startup-excerpt.txt) reports **17,408 KV slots (2.39 GiB)**, down from 17,920 (2.46 GiB). CUDA graph memory rose from 0.06 to 0.10 GiB, while the reported transient activation allowance remained 0.72 GiB. The KV pool did not approach capacity for this workload. The runs lasted under 10 seconds each, so this measures the whole 100-request workload, not sustained throughput at 24 active sequences.

The 24-slot container was left running after these tests.

### November 29, 2026 — Continuous batching: 96-slot scaling protocol

**Question and hypothesis:** Does raising both limits from 24 to 96 improve throughput further, and at what latency cost? Fourfold scaling from the [24-slot control](#november-29-2026--continuous-batching-24-slot-scaling-results) would reach about **5,126 output tokens/s**. I expect less than a fourfold gain: the larger batch may take longer per step, and the KV pool may limit how many requests make progress together.

**Controls:** Keep the image, offline checkpoint, 2,048-token context limit, 256-token scheduling budget, four-request warmup, and three measured runs of 100 prompts (seed `42`, 128-output-token cap, temperature `0`, thinking disabled, no prefix reuse). Raise the measured client concurrency and the server slot limit together to 96. Compare throughput, latency and token timing, token counts, cache occupancy, and failures. Also record vLLM's preemption counter: a preemption pauses a request so its cache blocks can be freed, which can require recomputing earlier tokens. With 96 clients and only 100 requests, this is nearly a single burst rather than a steady-state test.

**Commands (PowerShell; Docker launch through WSL):**

```powershell
docker stop vllm-qwen3-4b-batch24
wsl -d Ubuntu-26.04 -e docker run -d --pull=never --name vllm-qwen3-4b-batch96 --gpus all `
    -v '/home/rahul/.cache/huggingface:/root/.cache/huggingface' --env HF_HUB_OFFLINE=1 `
    -p 127.0.0.1:8000:8000 --ipc=host vllm/vllm:v0.34.0 `
    --model Qwen/Qwen3-4B-AWQ --dtype float16 --max-model-len 2048 --max-num-seqs 96 `
    --max-num-batched-tokens 256 --gpu-memory-utilization 1.0
# After /health and /v1/models confirm readiness:
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 4 --max-tokens 128 --seed 42
# Repeat the measured command three times:
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 96 --requests 100 --max-tokens 128 --seed 42
```

### November 29, 2026 — Continuous batching: 96-slot scaling results

**Throughput rose from 1,282 to about 1,633 output tokens/s: 1.27× (+27%).** But median end-to-end latency rose from about 2.10 s to 5.91 s. The KV cache reached capacity and vLLM recorded 13 preemptions per run.

After the [four-request warmup](benchmark_results/short_chats/2026-11-29-continuous-batching-96/warmup.txt), the 96-slot container completed three measured runs: [run 1](benchmark_results/short_chats/2026-11-29-continuous-batching-96/run-01.txt), [run 2](benchmark_results/short_chats/2026-11-29-continuous-batching-96/run-02.txt), and [run 3](benchmark_results/short_chats/2026-11-29-continuous-batching-96/run-03.txt). The [environment record](benchmark_results/short_chats/2026-11-29-continuous-batching-96/environment.txt) confirms matching image, cached checkpoint revision, and benchmark file hashes. Each run completed all 100 requests with no failures, 2,518 prompt and 12,517 output tokens, 93 cap hits, and zero prefix-cache hits, matching the 24-slot control.

| Metric | 24 slots / 24 clients | 96 slots / 96 clients |
|---|---:|---:|
| Wall time per run (s) | 9.76–9.77 | 7.65–7.68 |
| Successful requests/s, combined | 10.24 | 13.04 |
| Aggregate output tokens/s, combined | 1,281.60 | 1,632.65 |
| Client time to first text, p50 / p95 / p99 (ms) | 139–154 / 226–261 / 238–262 | 494–530 / 981–1,031 / 1,063–1,090 |
| Client end-to-end latency, p50 / p95 / p99 (ms) | 2,094–2,121 / 2,157–2,176 / 2,158–2,211 | 5,902–5,920 / 6,344–6,374 / 6,431–6,448 |
| Estimated client TPOT, p50 (ms/token) | 15.3–15.4 | 42.3–42.5 |
| Server mean prefill time (ms) | 90.65–92.99 | 160.21–163.05 |
| Server mean inter-token latency (ms) | 15.36–15.44 | 41.86–42.08 |
| Server mean queue time (ms) | 2.81–6.01 | 172.26–183.56 |
| Average / peak sampled active requests | 19.5–19.8 / 24 | 66.6–67.3 / 96 |
| Peak sampled waiting requests | 0 | 41–46 |
| Peak sampled KV-cache occupancy | 25.5% | 99.6–100% |
| Preemption events per run | 0 | 13 |
| Peak sampled device-wide VRAM (MiB) | 5,401 (66.0%) | 5,469 (66.8%) |

Ranges span the three run-level statistics. Combined rates divide summed counts by summed wall time: 29.30 s and 23.00 s respectively. The server reached its 96-slot cap but averaged about 67 active requests. Mean token gaps were about 2.7× longer, and queueing grew. The [preemption counters](benchmark_results/short_chats/2026-11-29-continuous-batching-96/preemptions.txt) rose by 13 after each run (39 total); these count events, not necessarily distinct requests. This confirms cache pressure, but the experiment does not isolate how much of the latency increase was caused by preemption rather than larger scheduling steps or the larger incoming burst.

**Memory and scope:** The [96-slot startup log](benchmark_results/short_chats/2026-11-29-continuous-batching-96/server-startup-excerpt.txt) shows a **15,872-token KV pool (2.18 GiB)**, down from 17,408 tokens (2.39 GiB). CUDA graph memory rose from 0.10 to 0.26 GiB; the transient activation allowance remained 0.72 GiB. vLLM filled its reserved pool even though the device-wide VRAM reading was only 66.8%; unused device memory was not available as cache blocks under this configuration. With 96 clients and 100 total requests, these runs measure a short burst and its drain, not sustained 96-way serving.

The 96-slot container was left running. **Next suggested step:** If looking for a better interactive throughput–latency trade-off, test an intermediate setting such as 48 slots before treating 96 as a serving default.

### November 29, 2026 — Benchmark plots

Generated six PNGs from all 15 measured short-chat runs, covering the one-slot baseline and the 4-, 12-, 24-, and 96-slot configurations. Warmups and the older journal runs were excluded. The charts label server slots separately from client concurrency.

- [Time to first text](benchmark_plots/short_chats/batching_scaling/ttft.png), [end-to-end latency](benchmark_plots/short_chats/batching_scaling/end_to_end_latency.png), and [estimated client TPOT](benchmark_plots/short_chats/batching_scaling/tpot.png): p50, p95, and p99, shown as the median of each run-level statistic with its run-to-run range. TTFT uses a logarithmic axis so both the queued baseline and the faster cases are readable.
- [Server inter-token latency](benchmark_plots/short_chats/batching_scaling/server_itl.png): the median of the run-level server means and their range, separate from estimated client TPOT.
- [Throughput](benchmark_plots/short_chats/batching_scaling/throughput.png): combined output tokens/s and requests/s, with per-run ranges. [KV-cache occupancy](benchmark_plots/short_chats/batching_scaling/kv_cache_occupancy.png): sampled mean and highest sampled peak, with each configuration's own reserved pool size shown.

Added Matplotlib with `uv add matplotlib`. Regenerate the figures from the archived logs in PowerShell with `uv run --locked plot_benchmark_results.py`. No new benchmark runs were needed.

### November 29, 2026 — Long-prompt postmortem pilot

**Question:** Can the same Qwen3-4B-AWQ checkpoint use a shared system handbook of about 2,000 tokens and produce useful incident reports beyond 1,024 output tokens? This is a workload validation, not a performance comparison. The [system handbook](benchmark_workloads/postmortem/system_prompt.md) stays identical across three independent [synthetic cases](benchmark_workloads/postmortem/cases/).

**Setup and checks:** Use a separate vLLM server with an 8,192-token context (prompt and reply combined), a 2,048-output-token cap, and one request at a time for the pilot. Count raw system tokens and formatted chat tokens with the served tokenizer. For each reply, check output length, whether it stopped naturally, required sections, and whether major facts and uncertainties match its case. Keep temperature `0` and thinking disabled. Use unique request salts; this pilot does not compare prefix caching or chunked prefill.

**Result:** The workload passed the length check. The shared system text was **1,975 tokens**; the three formatted prompts shared **1,989 identical leading tokens**, including chat framing and some common user-prompt wording. Formatted prompts took **2,355–2,369 tokens**; even adding the full 2,048-token output budget uses at most **4,417 of 8,192 tokens**. All three reports stopped naturally above 1,024 tokens, without reaching the cap.

| Case | Input tokens | Output tokens | Fact-check notes |
|---|---:|---:|---|
| Checkout latency | 2,369 | 1,252 | Retained the web latency peak and mitigation/recovery times. The summary stated that the new validation path triggered the incident more confidently than the evidence supports. |
| Inventory report delay | 2,369 | 1,388 | Retained the 04:37 publication and the partial check of 20 items. The summary confused the missed 03:45 target with the operator's 03:52 detection, though the timeline listed both correctly. |
| Notification backlog | 2,355 | 1,257 | Retained the 09:29 mitigation and 09:47 return to normal queue age. The timeline gave a 09:10 rollout completion time, although the record only times the start. |

All replies had the intended seven sections in order, but numbered the headings and sometimes changed their case, so none passed the exact-heading check. The cases are suitable for a longer-output performance workload, but this pilot did not establish reliable factual accuracy or exact format adherence.

**Evidence and reproduction:** The [8K server environment](benchmark_results/postmortem/2026-11-29-postmortem-pilot/environment.txt) records the switch from the stopped 96-slot container to `vllm-qwen3-4b-postmortem-8k` and the exact launch command. The new server uses the same cached Qwen3-4B-AWQ checkpoint and vLLM 0.34.0, with four server slots and a 256-token scheduling budget. Its [startup log](benchmark_results/postmortem/2026-11-29-postmortem-pilot/server-startup-excerpt.txt) reports a KV pool of 18,432 tokens (2.53 GiB). The [server counters](benchmark_results/postmortem/2026-11-29-postmortem-pilot/metrics-after-pilot.txt) show zero hits out of 7,093 queried prompt tokens and zero preemptions in this sequential pilot. The [sample answers](benchmark_results/postmortem/2026-11-29-postmortem-pilot/responses/responses.md) and [token/format summary](benchmark_results/postmortem/2026-11-29-postmortem-pilot/responses/summary.json) are archived alongside the raw responses.

```powershell
uv run --locked validate_postmortem.py --count-only
uv run --locked validate_postmortem.py --max-tokens 2048
```

The 8K server was left running. **Next suggested step:** Refine the timeline and evidence instructions, then expand and freeze the case set before defining the prefix-caching and chunked-prefill controls.

### November 29, 2026 — Postmortem case-set expansion

Expanded the [postmortem workload](benchmark_workloads/postmortem/README.md) to **32 distinct cases**: the three original cases plus 29 new synthetic records. At four clients in flight, this gives the server several opportunities to refill its active slots without paying to generate hundreds of long replies per run. It is a starting size for repeated comparisons of throughput and median latency, not for precise tail estimates: with 32 requests, the script's nearest-rank p95 is the second-slowest request and p99 is the maximum.

The [token-count check](benchmark_results/postmortem/2026-11-29-case-set-validation/token-counts.txt) confirmed that all formatted prompts are **2,276–2,369 tokens** and share the same **1,989 leading tokens**. With the 2,048-token output cap, the largest request budget is **4,417 of 8,192 context tokens**. The 1,975-token handbook and original case texts match the archived pilot. The validator still defaults to the three pilot cases; `--case-set all --count-only` checks all 32 without generating replies.

No new postmortems were generated and no performance benchmark was run. **Next suggested step:** Sample replies from the new cases to confirm they still exercise long generation before fixing the workload for the two comparisons.

**Prompt wording update:** All 32 model-facing cases now say “Use only this incident record,” and the system handbook no longer calls the service fictional. The workload documentation still identifies the source data as synthetic; it is not sent to the model. The [updated token check](benchmark_results/postmortem/2026-11-29-case-set-validation/token-counts-neutral-wording.txt) found that the 1,975-token system prompt and 1,989-token shared prefix stayed the same length. The formatted inputs now span 2,276–2,367 tokens. Earlier prompt versions and replies remain in the pilot archive; no replies were regenerated.

### November 29, 2026 — Postmortem benchmark client

Added [`benchmark_postmortem.py`](benchmark_postmortem.py) with explicit `--prefix-caching enabled|disabled` and configurable `--concurrency`. It runs the 32 cases by default with the same streaming metrics as the short-chat benchmark, plus an output-length summary and the server's preemption counter. The client checks the 8K context and token budget, and fingerprints the prompt set for later comparisons.

Leave vLLM's prefix-caching capability enabled in both modes. An unmeasured, one-output-token warmup uses the same handbook but a user prompt outside the measured case set. With reuse enabled, all requests in one run share a fresh salt so the warmup can prime the prefix without reusing entries from earlier runs. With reuse disabled, unique salts prevent sharing. The server counters must confirm the selected mode; a missing or unexpected hit count makes the command fail.

**Smoke test:** At concurrency 2 with a 16-token output cap, both modes completed two requests and processed 4,662 prompt tokens and 32 output tokens. The disabled run recorded **0** prefix-hit tokens; enabled recorded **3,968**. A one-request check of the short-chat client also passed. The smoke tests verified the implementation, not performance at the intended workload.

```powershell
uv run --locked benchmark_postmortem.py --prefix-caching disabled --concurrency 2 --requests 2 --max-tokens 16 --seed 42
uv run --locked benchmark_postmortem.py --prefix-caching enabled  --concurrency 2 --requests 2 --max-tokens 16 --seed 42
uv run --locked benchmark_vllm.py --requests 1 --concurrency 1 --max-tokens 8
```

**Next suggested step:** Agree the matched run protocol before running the full prefix-caching comparison.

### November 29, 2026 — Postmortem baseline protocol

**Question and control:** How long do the postmortem requests take when vLLM must process the full prompt for every request? This is a new control for the long-prompt workload, not a replacement for the short-chat baseline. I expect zero prefix-cache hits even though the prompts share 1,989 leading tokens. For a later matched comparison, I expect allowing reuse to reduce prefill time and the wait for first text more directly than it changes token-by-token decode.

**Fixed settings:** Use the existing `vllm-qwen3-4b-postmortem-8k` container (`Qwen/Qwen3-4B-AWQ`, vLLM `0.34.0`, RTX 4060 Laptop GPU). The server uses `--dtype float16 --max-model-len 8192 --max-num-seqs 4 --max-num-batched-tokens 256 --gpu-memory-utilization 1.0`. Keep four client requests in flight, use all 32 distinct cases in the same seed-42 order, and cap replies at 2,048 output tokens with temperature `0` and thinking disabled. Leave vLLM's prefix-caching capability on, but isolate every request with its own salt. Each repetition has the client's separate one-output-token warmup, excluded from measured time and counters. No goodput target is supplied.

**Measurements:** Run three repetitions without restarting the server. Compare workload fingerprints, prompt and output token counts, output lengths, cap hits, failures, and cache-hit counters before summarising variability. Record throughput, client TTFT, end-to-end latency and TPOT, server queue, prefill, decode and ITL, and sampled KV-cache occupancy and VRAM. At 32 requests, treat p99 as the run maximum, not a stable tail estimate.

**Measured command (PowerShell; repeat three times):**

```powershell
uv run --locked benchmark_postmortem.py --model Qwen/Qwen3-4B-AWQ --prefix-caching disabled --concurrency 4 --requests 32 --max-tokens 2048 --seed 42
```

### November 29, 2026 — Official postmortem baseline results

**The cache-disabled control delivered 183.33 output tokens/s and 0.1367 requests/s.** All 96 measured requests completed. Every reply reached at least 1,024 output tokens, none hit the 2,048-token cap, and vLLM recorded zero prefix hits and zero KV-cache preemptions.

The runs took place from 23:13 to 23:25 (UTC+05:30). The [environment record](benchmark_results/postmortem/2026-11-29-prefix-caching-baseline/environment.txt) records the exact command, container and checkpoint IDs, software versions, and hashes of the client code and prompt files. The server did not restart or change configuration. All three runs reported the same workload fingerprint.

| Metric | [Run 1](benchmark_results/postmortem/2026-11-29-prefix-caching-baseline/run-01.txt) | [Run 2](benchmark_results/postmortem/2026-11-29-prefix-caching-baseline/run-02.txt) | [Run 3](benchmark_results/postmortem/2026-11-29-prefix-caching-baseline/run-03.txt) |
|---|---:|---:|---:|
| Requests completed / failed | 32 / 0 | 32 / 0 | 32 / 0 |
| Wall time (s) | 233.08 | 234.27 | 234.88 |
| Prompt / output tokens | 73,482 / 42,768 | 73,482 / 43,103 | 73,482 / 42,871 |
| Output tokens/s | 183.5 | 184.0 | 182.5 |
| Output length, median / max (tokens) | 1,336 / 1,543 | 1,329.5 / 1,603 | 1,338.5 / 1,655 |
| Client TTFT, p50 / p95 / p99 (s) | 0.947 / 2.396 / 3.181 | 0.950 / 2.423 / 3.219 | 0.949 / 2.421 / 3.214 |
| Client end-to-end, p50 / p95 / p99 (s) | 28.08 / 32.13 / 34.00 | 28.14 / 34.02 / 35.31 | 28.40 / 32.22 / 36.24 |
| Estimated client TPOT, p50 / p95 / p99 (ms/token) | 20.7 / 21.4 / 21.6 | 20.7 / 21.5 / 21.6 | 20.8 / 21.6 / 21.7 |
| Server mean queue / prefill time (ms) | 149.23 / 910.10 | 154.31 / 915.73 | 154.00 / 918.13 |
| Server mean decode (s) / ITL (ms) | 27.52 / 20.61 | 27.73 / 20.61 | 27.58 / 20.60 |
| Prefix-cache hits / queried tokens | 0 / 73,482 | 0 / 73,482 | 0 / 73,482 |
| Peak sampled KV-cache occupancy | 78.0% | 78.4% | 78.0% |
| KV-cache preemptions | 0 | 0 | 0 |
| Peak device-wide VRAM (MiB) | 5,453 | 5,453 | 5,453 |

**Repeatability:** Combined rates use 96 requests and 128,742 output tokens over 702.23 s of measured wall time. Client and server token counts agreed in each run. Output counts varied by 335 tokens between the lowest and highest run (less than 0.8%), despite identical input and generation settings. Keep tracking output length and cap hits when comparing against reuse, rather than comparing requests/s alone. Percentiles are per run; p99 equals the slowest request with 32 samples.

**Interpretation:** Users waited about **0.95 s** for first text and **28 s** for a complete reply at the median. Server prefill averaged about **0.91 s** per request, while decode averaged **27.5–27.7 s**. That makes TTFT and server prefill the most direct indicators for a prefix-caching test. The average sampled active count was 3.9, and peak KV occupancy was 78.4% of the 18,432-token pool without preemptions. Peak device-wide VRAM was 66.6% of the GPU's capacity; it is a different measure from occupation of the reserved KV pool.

**Next suggested step:** Repeat the same three-run protocol with `--prefix-caching enabled` as the only intended change. No cache-enabled full runs were launched.

### November 29, 2026 — Postmortem prefix-caching comparison protocol

**Hypothesis:** Reusing the common prefix will reduce server prefill time and client time to first text. The control spent much more time decoding than processing the prompt, so I expect a smaller improvement in end-to-end latency and whole-run throughput.

**Single intended change:** Repeat the [official cache-disabled baseline](#november-29-2026--official-postmortem-baseline-results) with `--prefix-caching enabled`. Keep the same 8K server process, four active server slots, four client requests in flight, 256-token scheduling budget, prompt files, seed, temperature, thinking setting, and 2,048-output-token cap. Each run still has one unmeasured warmup with a one-token cap. This time the warmup and measured requests use a fresh shared salt, allowing reuse within that run but not across runs.

**Checks and metrics:** Run three repetitions. Check that the workload fingerprint and prompt token counts match, then track output counts, cap hits, failures, prefix hits, and preemptions. Compare prefill and TTFT first, then end-to-end latency, throughput and ITL, and sampled cache and device memory. Report per-run variation rather than pooling latency percentiles.

**Measured command (PowerShell; repeat three times):**

```powershell
uv run --locked benchmark_postmortem.py --model Qwen/Qwen3-4B-AWQ --prefix-caching enabled --concurrency 4 --requests 32 --max-tokens 2048 --seed 42
```

### November 29, 2026 — Postmortem prefix-caching results

**Prefix reuse cut median time to first text by 80% and raised output throughput by 19%.** The server reused 86.4% of queried prompt tokens in all three enabled runs. Median end-to-end latency fell by 14%, a smaller improvement because generating the long reply still dominates the total time.

The enabled runs took place from 23:32 to 23:42 (UTC+05:30). The [environment record](benchmark_results/postmortem/2026-11-29-prefix-caching-enabled/environment.txt) confirms that the server process, checkpoint, client code, dependency lock, and prompt hashes matched the control. All runs reported the same workload fingerprint. Raw enabled logs: [run 1](benchmark_results/postmortem/2026-11-29-prefix-caching-enabled/run-01.txt), [run 2](benchmark_results/postmortem/2026-11-29-prefix-caching-enabled/run-02.txt), and [run 3](benchmark_results/postmortem/2026-11-29-prefix-caching-enabled/run-03.txt).

| Metric | Prefix reuse disabled | Prefix reuse enabled |
|---|---:|---:|
| Completed / failed, all runs | 96 / 0 | 96 / 0 |
| Prompt tokens, each run | 73,482 | 73,482 |
| Output tokens, all runs | 128,742 | 128,614 |
| Replies with at least 1,024 output tokens / cap hits | 96 / 0 | 96 / 0 |
| Prefix hits / queried tokens, each run | 0 / 73,482 | 63,488 / 73,482 (86.4%) |
| Wall time per run (s) | 233.08–234.88 | 195.72–196.00 |
| Output tokens/s, combined | 183.33 | 218.86 |
| Requests/s, combined | 0.1367 | 0.1634 |
| Client TTFT, p50 / p95 / p99 (ms) | 946.8–950.1 / 2,395.9–2,423.0 / 3,181.0–3,218.9 | 187.3–193.1 / 389.0–389.3 / 523.2–526.5 |
| Client end-to-end latency, p50 / p95 / p99 (s) | 28.08–28.40 / 32.13–34.02 / 34.00–36.24 | 23.94–24.43 / 26.32–28.08 / 27.79–30.01 |
| Estimated client TPOT, p50 (ms/token) | 20.7–20.8 | 17.8 |
| Server mean prefill (ms) | 910.10–918.13 | 172.73–172.79 |
| Server mean queue (ms) | 149.23–154.31 | 6.83–7.10 |
| Server mean decode (s) / ITL (ms) | 27.52–27.73 / 20.60–20.61 | 23.73–23.85 / 17.77–17.78 |
| Peak sampled KV-cache occupancy | 78.0–78.4% | 46.0% |
| KV-cache preemptions, each run | 0 | 0 |
| Peak sampled device-wide VRAM (MiB) | 5,453 | 5,453 |

Ranges span the three run-level statistics. Combined rates divide total counts by summed measured wall time (702.23 s disabled, 587.66 s enabled). The headline latency changes use the median of the three run medians, not pooled percentiles. Output volume differed by only 0.1%, so the throughput gain did not come from materially shorter replies. At 32 requests per run, p99 is still the run maximum.

**Interpretation:** vLLM reported an average of **1,984 cached tokens per request**, consistent with reusing 31 full 64-token blocks of the 1,989-token shared prefix. Mean server prefill dropped from **915 ms to 173 ms** (81%), and median client TTFT fell from **949 ms to 193 ms**. Server token gaps also fell from about **20.61 ms to 17.78 ms**. Prefix caching does not skip generating output tokens. Less prompt work competing with decode is one possible explanation for the shorter gaps, but this comparison does not isolate that mechanism. The same GPU memory remained allocated, while less of the reserved KV pool was occupied.

**Scope:** This measures a deliberately warmed prefix and a workload in which every request shares it. It does not measure the cost of a cold prefix, cache eviction under a mixed workload, or output correctness. **Next suggested step:** Design the chunked-prefill comparison with prefix reuse held fixed.

### December 4, 2026 — Chunked prefill: 256-token control protocol

**Question and hypothesis:** Establish a fresh control for measuring the effect of vLLM's `--max-num-batched-tokens` at four server slots and four concurrent clients. The roughly 2,300-token prompts exceed the 256-token scheduling budget, so their prefill work must be split across steps. A larger budget may shorten time to first text by processing more prompt tokens per step, but could change the gaps between output tokens. This run measures the 256-token configuration only.

**Fixed settings:** Start the existing `vllm-qwen3-4b-postmortem-8k` container with the cached `Qwen/Qwen3-4B-AWQ` checkpoint, vLLM `0.34.0`, FP16 compute, `--max-model-len 8192 --max-num-seqs 4 --max-num-batched-tokens 256 --gpu-memory-utilization 1.0`, and the RTX 4060 Laptop GPU. Run the same 32 postmortem cases three times (seed `42`, 2,048-output-token cap, temperature `0`, thinking disabled). Use unique salts so requests cannot reuse another request's prefix, and exclude the one-output-token warmup before each repetition. The client refills slots as requests finish; it does not deliberately stagger arrivals.

**Measurements:** Verify matching prompt fingerprints and token counts, zero prefix hits, and whether KV-cache preemptions occur. Record client TTFT, end-to-end latency and TPOT, server prefill, queue and ITL, throughput, and sampled memory. Retain the startup cache allocation so a future budget change can be checked for memory differences.

```powershell
docker start vllm-qwen3-4b-postmortem-8k
# After /health and /v1/models confirm readiness, repeat three times:
uv run --locked benchmark_postmortem.py --model Qwen/Qwen3-4B-AWQ --prefix-caching disabled --concurrency 4 --requests 32 --max-tokens 2048 --seed 42
```

### December 4, 2026 — Chunked prefill: 256-token control results

**The four-slot, four-client control delivered 184.15 output tokens/s and 0.1359 requests/s.** All 96 requests completed, every reply generated at least 1,024 tokens, and there were no output-cap hits, prefix-cache hits, or KV-cache preemptions.

The measured runs took place from 20:51 to 21:03 (UTC+05:30) on the same server process. The [environment record](benchmark_results/postmortem/2026-12-04-chunked-prefill-256/environment.txt) contains the launch and client commands, Docker image and model revision, and hashes of the code, lockfile, and prompt files. The [startup log](benchmark_results/postmortem/2026-12-04-chunked-prefill-256/server-startup-excerpt.txt) confirms chunked prefill was enabled with a 256-token budget and an automatic KV pool of **22,528 tokens (3.09 GiB)**.

| Metric | [Run 1](benchmark_results/postmortem/2026-12-04-chunked-prefill-256/run-01.txt) | [Run 2](benchmark_results/postmortem/2026-12-04-chunked-prefill-256/run-02.txt) | [Run 3](benchmark_results/postmortem/2026-12-04-chunked-prefill-256/run-03.txt) |
|---|---:|---:|---:|
| Requests completed / failed | 32 / 0 | 32 / 0 | 32 / 0 |
| Wall time (s) | 235.85 | 234.71 | 235.80 |
| Prompt / output tokens | 73,482 / 43,468 | 73,482 / 43,275 | 73,482 / 43,336 |
| Output tokens/s | 184.3 | 184.4 | 183.8 |
| Output length, p50 / max (tokens) | 1,354 / 1,656 | 1,350 / 1,543 | 1,344 / 1,656 |
| Client TTFT, p50 / p95 / p99 (s) | 0.941 / 2.381 / 3.185 | 0.944 / 2.376 / 3.161 | 0.940 / 2.387 / 3.183 |
| Client end-to-end, p50 / p95 / p99 (s) | 28.89 / 34.51 / 36.21 | 28.65 / 32.64 / 34.06 | 28.39 / 34.68 / 36.25 |
| Estimated client TPOT, p50 / p95 / p99 (ms/token) | 20.7 / 21.3 / 21.6 | 20.7 / 21.5 / 21.6 | 20.8 / 21.3 / 21.7 |
| Server mean queue / prefill (ms) | 160.66 / 913.06 | 169.49 / 912.34 | 127.12 / 908.97 |
| Server mean decode (s) / ITL (ms) | 27.96 / 20.60 | 27.81 / 20.58 | 27.93 / 20.64 |
| Prefix hits / queried tokens | 0 / 73,482 | 0 / 73,482 | 0 / 73,482 |
| Peak sampled active / waiting requests | 4 / 3 | 4 / 3 | 4 / 3 |
| Peak sampled KV occupancy / preemptions | 64.1% / 0 | 64.1% / 0 | 63.5% / 0 |
| Peak sampled device-wide VRAM (MiB) | 6,029 | 6,029 | 6,029 |

**Repeatability and scope:** Combined rates use 130,079 output tokens and 96 completions over 706.36 s. Prompt fingerprints and counts matched, and client and server token totals agreed. The median of the run medians was **0.941 s** for TTFT and **28.65 s** end to end. These are run-level percentiles: with 32 requests, p99 is the run maximum. Whole-reply TPOT and server ITL do not specifically measure what happens to an individual stream when a new prompt is admitted.

**Memory and next step:** Peak KV occupancy stayed below 65% with zero preemptions. The new startup reserved more KV capacity than the November 29 prefix-caching control (22,528 vs 18,432 tokens), despite the same explicit flags. A larger-budget comparison should use this December 4 control and check its actual cache allocation and preemption counts rather than assuming the automatic pool stays fixed. The four-slot server was left running after the control.

### December 4, 2026 — Chunked prefill: 512-token comparison protocol

**Hypothesis:** Doubling the per-step scheduling budget from 256 to 512 tokens may reduce server prefill time and client TTFT. Larger prefill chunks may also change token gaps for replies already streaming. The ~2,300-token prompts are still too long for one step at 512, so this is a budget comparison with chunked prefill enabled in both cases.

**Single intended change:** Use the [December 4 control](#december-4-2026--chunked-prefill-256-token-control-results) and change only `--max-num-batched-tokens` on the server. Keep the four server slots, four clients, 8K context, checkpoint, image, 32 seed-42 cases, 2,048-output-token cap, disabled prefix reuse, and unmeasured one-token warmup. Run three repetitions. Record the new server's actual KV-cache allocation, then check cache occupancy, preemptions, prompt and output counts, cap hits, and failures before comparing TTFT, prefill, token timing, and throughput.

```powershell
docker stop vllm-qwen3-4b-postmortem-8k
wsl -d Ubuntu-26.04 -e docker run -d --pull=never --name vllm-qwen3-4b-postmortem-8k-budget512 --gpus all `
    -v '/home/rahul/.cache/huggingface:/root/.cache/huggingface' --env HF_HUB_OFFLINE=1 `
    -p 127.0.0.1:8000:8000 --ipc=host vllm/vllm:v0.34.0 `
    --model Qwen/Qwen3-4B-AWQ --dtype float16 --max-model-len 8192 --max-num-seqs 4 `
    --max-num-batched-tokens 512 --gpu-memory-utilization 1.0
# After /health and /v1/models confirm readiness, repeat three times:
uv run --locked benchmark_postmortem.py --model Qwen/Qwen3-4B-AWQ --prefix-caching disabled --concurrency 4 --requests 32 --max-tokens 2048 --seed 42
```

### December 4, 2026 — Chunked prefill: 512-token comparison results

**Doubling the token budget reduced median time to first text by 11% and mean server prefill time by 10%, with no material change in output throughput or mean server inter-token latency.**

The measured runs took place from 21:12 to 21:24 (UTC+05:30). The [environment record](benchmark_results/postmortem/2026-12-04-chunked-prefill-512/environment.txt) records both commands and the matching image, checkpoint, client, lockfile, and prompt hashes. The explicit server flags matched except for the token budget. Raw 512-token logs: [run 1](benchmark_results/postmortem/2026-12-04-chunked-prefill-512/run-01.txt), [run 2](benchmark_results/postmortem/2026-12-04-chunked-prefill-512/run-02.txt), and [run 3](benchmark_results/postmortem/2026-12-04-chunked-prefill-512/run-03.txt).

| Metric | 256-token control | 512-token budget |
|---|---:|---:|
| Requests completed / failed, all runs | 96 / 0 | 96 / 0 |
| Prompt tokens, each run | 73,482 | 73,482 |
| Output tokens, all runs | 130,079 | 128,346 |
| Replies with at least 1,024 output tokens / cap hits, all runs | 96 / 0 | 96 / 0 |
| Wall time per run (s) | 234.71–235.85 | 231.57–233.83 |
| Output tokens/s, combined | 184.15 | 184.13 |
| Requests/s, combined | 0.1359 | 0.1377 |
| Client TTFT, p50 / p95 / p99 (s) | 0.940–0.944 / 2.376–2.387 / 3.161–3.185 | 0.833–0.840 / 2.251–2.267 / 2.942–2.974 |
| Client end-to-end, p50 / p95 / p99 (s) | 28.39–28.89 / 32.64–34.68 / 34.06–36.25 | 27.90–28.38 / 33.20–33.82 / 33.95–36.06 |
| Estimated client TPOT, p50 (ms/token) | 20.7–20.8 | 20.7 |
| Server mean queue / prefill (ms) | 127.12–169.49 / 908.97–913.06 | 97.86–109.91 / 820.01–820.30 |
| Server mean decode (s) / ITL (ms) | 27.81–27.96 / 20.58–20.64 | 27.40–27.64 / 20.59–20.60 |
| Prefix hits / queried tokens, each run | 0 / 73,482 | 0 / 73,482 |
| Final reserved KV capacity | 22,528 tokens (3.09 GiB) | 17,920 tokens (2.46 GiB) |
| Peak sampled KV occupancy | 64.1% | 79.9% |
| KV-cache preemptions, each run | 0 | 0 |
| Peak sampled device-wide VRAM (MiB) | 6,029 | 5,419 |

Combined rates divide total counts by summed wall time (706.36 s vs 697.04 s). Ranges span the three runs; the headline TTFT comparison uses the median of the three run medians (**941 ms vs 833 ms**). Mean prefill averaged **911 ms vs 820 ms**. Total output at 512 was **1.33% lower**, so the small requests/s and end-to-end improvements are not evidence of faster token generation. Mean server ITL stayed about **20.6 ms**. The aggregate timing cannot rule out individual streaming stalls when a new prompt is admitted.

**Memory trade-off:** The [512-token startup log](benchmark_results/postmortem/2026-12-04-chunked-prefill-512/server-startup-excerpt.txt) reports 0.72 GiB set aside for transient activations, versus 0.09 GiB in the control. The allocator reserved a smaller KV pool on the new start, so occupancy rose even though peak device-wide VRAM fell. Neither pool filled and neither configuration preempted requests. This compares the two budgets with vLLM's automatic allocation, not with cache size fixed independently.

The 512-token server was left running after this comparison.

### December 4, 2026 — Chunked prefill: 1,024-token comparison protocol

**Question and hypothesis:** Does raising the scheduling budget from 512 to 1,024 tokens reduce prefill time and client TTFT further, or does the improvement level off? At 512 the median TTFT improved without a material throughput change. With replies still around 1,300 tokens, I expect any gain to be clearer in TTFT than in whole-run throughput. Larger steps could also change server token gaps or available KV capacity.

**Single intended change:** Set `--max-num-batched-tokens 1024`. Keep the same server image and checkpoint, four server slots, 8K context, four clients, disabled prefix reuse, 32 seed-42 cases, 2,048-output-token cap, and one unmeasured one-token warmup per run. Repeat three times. Compare against both [256](#december-4-2026--chunked-prefill-256-token-control-results) and [512](#december-4-2026--chunked-prefill-512-token-comparison-results). Verify token counts, cap hits, failures, KV capacity and preemptions before interpreting timing. This is still chunked prefill: the full prompts exceed 1,024 tokens.

```powershell
docker stop vllm-qwen3-4b-postmortem-8k-budget512
wsl -d Ubuntu-26.04 -e docker run -d --pull=never --name vllm-qwen3-4b-postmortem-8k-budget1024 --gpus all `
    -v '/home/rahul/.cache/huggingface:/root/.cache/huggingface' --env HF_HUB_OFFLINE=1 `
    -p 127.0.0.1:8000:8000 --ipc=host vllm/vllm:v0.34.0 `
    --model Qwen/Qwen3-4B-AWQ --dtype float16 --max-model-len 8192 --max-num-seqs 4 `
    --max-num-batched-tokens 1024 --gpu-memory-utilization 1.0
# After /health and /v1/models confirm readiness, repeat three times:
uv run --locked benchmark_postmortem.py --model Qwen/Qwen3-4B-AWQ --prefix-caching disabled --concurrency 4 --requests 32 --max-tokens 2048 --seed 42
```

### December 4, 2026 — Chunked prefill: 1,024-token comparison results

**At 1,024 tokens, median time to first text fell to 798 ms: 4.3% below 512 and 15.2% below 256.** The extra improvement in mean server prefill time was only 9 ms versus 512, and output throughput and mean server inter-token latency stayed essentially flat across all three settings.

The measured runs took place from 21:33 to 21:45 (UTC+05:30). The [environment record](benchmark_results/postmortem/2026-12-04-chunked-prefill-1024/environment.txt) contains the launch and client commands and the verified image, checkpoint, and file hashes. Raw 1,024-token logs: [run 1](benchmark_results/postmortem/2026-12-04-chunked-prefill-1024/run-01.txt), [run 2](benchmark_results/postmortem/2026-12-04-chunked-prefill-1024/run-02.txt), and [run 3](benchmark_results/postmortem/2026-12-04-chunked-prefill-1024/run-03.txt).

| Metric | 256 tokens | 512 tokens | 1,024 tokens |
|---|---:|---:|---:|
| Requests completed / failed, all runs | 96 / 0 | 96 / 0 | 96 / 0 |
| Prompt tokens, each run | 73,482 | 73,482 | 73,482 |
| Output tokens, all runs | 130,079 | 128,346 | 129,606 |
| Wall time per run (s) | 234.71–235.85 | 231.57–233.83 | 234.07–235.61 |
| Output tokens/s, combined | 184.15 | 184.13 | 183.83 |
| Requests/s, combined | 0.1359 | 0.1377 | 0.1362 |
| Client TTFT, p50 / p95 / p99 (s) | 0.940–0.944 / 2.376–2.387 / 3.161–3.185 | 0.833–0.840 / 2.251–2.267 / 2.942–2.974 | 0.798 / 2.185–2.193 / 2.859–2.872 |
| Client end-to-end, p50 / p95 / p99 (s) | 28.39–28.89 / 32.64–34.68 / 34.06–36.25 | 27.90–28.38 / 33.20–33.82 / 33.95–36.06 | 28.47–28.87 / 32.80–33.99 / 35.98–38.50 |
| Estimated client TPOT, p50 (ms/token) | 20.7–20.8 | 20.7 | 20.7–20.8 |
| Server mean prefill (ms) | 908.97–913.06 | 820.01–820.30 | 810.44–811.90 |
| Server mean queue (ms) | 127.12–169.49 | 97.86–109.91 | 57.94–83.77 |
| Server mean decode (s) / ITL (ms) | 27.81–27.96 / 20.58–20.64 | 27.40–27.64 / 20.59–20.60 | 27.72–27.90 / 20.58–20.64 |
| Prefix hits / queried tokens, each run | 0 / 73,482 | 0 / 73,482 | 0 / 73,482 |
| Reserved KV capacity / peak sampled occupancy | 22,528 / 64.1% | 17,920 / 79.9% | 17,920 / 80.6% |
| KV-cache preemptions, each run | 0 | 0 | 0 |
| Peak sampled device-wide VRAM (MiB) | 6,029 | 5,419 | 5,481 |

Ranges span run-level statistics; headline TTFT values are the medians of the three run medians. All nine runs had the same workload fingerprint, no cap hits, and every reply generated at least 1,024 tokens. The 1,024-token results account for 129,606 output tokens over 705.03 measured seconds. Total output at 1,024 was about 1% higher than at 512, so the small end-to-end difference is not a clean measure of decode cost. With 32 requests per run, p99 equals the maximum.

**Interpretation:** The larger step budget improved responsiveness, with diminishing returns: median TTFT improved by **108 ms** from 256 to 512 and by **36 ms** from 512 to 1,024. The second step changed mean prefill much less (**820 to 811 ms**); measured queue time also fell. The [1,024-token startup log](benchmark_results/postmortem/2026-12-04-chunked-prefill-1024/server-startup-excerpt.txt) shows the same 17,920-token reserved KV pool as at 512 (2.46 GiB), with no observed preemptions. Of the settings tested, 1,024 gave the fastest first text for this workload, but did not make long replies stream faster on average. These runs do not isolate short stalls on individual streams.

The 1,024-token server was left running. No smaller-budget or unchunked-prefill runs were started.

### December 4, 2026 — Postmortem comparison plots

- [Prefix caching](benchmark_plots/postmortem/prefix_caching/): eight figures from the six matched November 29 runs, with prefix reuse disabled versus warmed and enabled at a fixed 256-token budget.
- [Chunked prefill](benchmark_plots/postmortem/chunked_prefill/): seven figures from the nine December 4 runs at 256, 512, and 1,024 tokens per scheduling step, with prefix reuse disabled throughout.

Both sets show TTFT, end-to-end latency, estimated TPOT, server ITL, throughput, KV occupancy, and server prefill and queue time. The prefix-caching set also shows the hit rate. Client percentiles are summaries of the run-level statistics, not pooled, and whiskers show the observed range across the three repetitions. The plots use only the selected isolated comparisons, not the combined-settings baseline.

Regenerate both sets with `uv run --locked plot_postmortem_results.py` in PowerShell. No benchmarks were rerun.

## 9. Workload Optimisation

The earlier experiments changed one serving setting at a time or explored scaling. This phase combines the techniques on a specific application workload and measures the trade-off between throughput and user-facing latency. Each workload needs its own reference configuration; the earlier short-chat and isolated postmortem controls remain separate.

### December 4, 2026 — Postmortem combined-settings baseline protocol

**Question:** What performance does the postmortem application achieve with continuous batching, warmed prefix reuse, and chunked prefill working together on the RTX 4060 Laptop GPU? This is the starting reference for tuning the combined settings, not a claim that the configuration is already optimal.

**Configuration:** Use `Qwen/Qwen3-4B-AWQ` on vLLM `0.34.0` with its paged KV cache and 8,192-token context. Restart the existing four-slot container at `--max-num-batched-tokens 256` and send up to four concurrent client requests. Keep all 32 postmortem cases, seed `42`, the 2,048-output-token cap, temperature `0`, and thinking disabled. Enable prefix reuse with the client's one-token, unmeasured warmup and a fresh shared salt per repetition. Confirm the startup budget, reserved KV pool, and measured prefix hits. No goodput target is set.

**Measurements:** Run three repetitions and record throughput, TTFT, end-to-end latency, TPOT and server ITL, server prefill and queue time, output lengths, failures, cap hits, and cache occupancy and preemptions. Use the actual token counts and run-to-run spread when comparing future configurations.

```powershell
docker stop vllm-qwen3-4b-postmortem-8k-budget1024
docker start vllm-qwen3-4b-postmortem-8k
# After /health and /v1/models confirm readiness, repeat three times:
uv run --locked benchmark_postmortem.py --model Qwen/Qwen3-4B-AWQ --prefix-caching enabled --concurrency 4 --requests 32 --max-tokens 2048 --seed 42
```

### December 4, 2026 — Official postmortem combined-settings baseline

**The combined-settings baseline delivered 218.60 output tokens/s and 0.1628 requests/s.** Median time to first text was **195 ms** and median end-to-end latency was **23.96 s**. All 96 requests completed, every reply reached at least 1,024 output tokens, and none hit the output cap.

The measured runs took place from 21:58 to 22:08 (UTC+05:30). The [environment record](benchmark_results/postmortem/2026-12-04-workload-optimization-baseline/environment.txt) records the exact commands and matching postmortem inputs. The [startup log](benchmark_results/postmortem/2026-12-04-workload-optimization-baseline/server-startup-excerpt.txt) confirms chunked prefill at 256 tokens and the reserved **22,528-token KV pool (3.09 GiB)**. The server process stayed unchanged during the repetitions.

| Metric | [Run 1](benchmark_results/postmortem/2026-12-04-workload-optimization-baseline/run-01.txt) | [Run 2](benchmark_results/postmortem/2026-12-04-workload-optimization-baseline/run-02.txt) | [Run 3](benchmark_results/postmortem/2026-12-04-workload-optimization-baseline/run-03.txt) |
|---|---:|---:|---:|
| Requests completed / failed | 32 / 0 | 32 / 0 | 32 / 0 |
| Wall time (s) | 197.14 | 195.72 | 197.00 |
| Prompt / output tokens | 73,482 / 42,864 | 73,482 / 42,727 | 73,482 / 43,354 |
| Output tokens/s | 217.4 | 218.3 | 220.1 |
| Output length, p50 / max (tokens) | 1,357 / 1,655 | 1,320 / 1,655 | 1,347 / 1,655 |
| Client TTFT, p50 / p95 / p99 (ms) | 197.6 / 461.1 / 569.9 | 195.0 / 393.6 / 532.3 | 194.8 / 393.9 / 530.8 |
| Client end-to-end latency, p50 / p95 / p99 (s) | 23.96 / 28.19 / 29.76 | 23.77 / 26.36 / 29.96 | 24.35 / 29.06 / 29.88 |
| Estimated client TPOT, p50 / p95 / p99 (ms/token) | 17.8 / 18.0 / 18.1 | 17.8 / 17.9 / 18.0 | 17.8 / 18.0 / 18.0 |
| Server mean queue / prefill (ms) | 3.90 / 172.41 | 7.10 / 172.83 | 7.32 / 177.24 |
| Server mean decode (s) / ITL (ms) | 23.77 / 17.76 | 23.70 / 17.76 | 24.06 / 17.77 |
| Prefix hits / queried tokens | 63,488 / 73,482 | 63,488 / 73,482 | 63,488 / 73,482 |
| Peak sampled KV occupancy / preemptions | 37.6% / 0 | 37.6% / 0 | 37.6% / 0 |
| Peak sampled device-wide VRAM (MiB) | 6,029 | 6,029 | 6,029 |

Combined rates use 128,945 output tokens and 96 completions over 589.86 measured seconds. The headline latencies are medians of the run medians; p99 is the maximum within each group of 32. Prompt fingerprints and counts matched, and client and server token totals agreed. The warmed prefix covered **86.4%** of prompt tokens in every run. Mean prefill was about **174 ms**, while decode still took roughly **24 s**. This baseline describes the warmed postmortem workload, not cold-cache traffic or maximum achievable throughput.

This is the reference for the next postmortem tuning comparison. The four-slot, 256-token server was left running.

### December 4, 2026 — Postmortem scaling: 8 and 16 slots protocol

**Question and hypothesis:** Does serving more postmortems at once increase aggregate output throughput, and what does it cost in response time? Compared with the [four-slot, four-client baseline](#december-4-2026--official-postmortem-combined-settings-baseline), I expect higher throughput while the extra requests fit in the GPU's KV cache. More active replies can lengthen the gap between tokens for each user. The 16-slot setting may also run short of cache space as the long replies grow.

**What changes:** Run once at 8 server slots and 8 clients, then once at 16 slots and 16 clients. Changing both limits exercises the larger batches, but does not isolate either limit. These are exploratory runs, not estimates of run-to-run variability. Keep the same RTX 4060, image, checkpoint, 8K context, 256-token scheduling budget, 32 seed-42 cases, 2,048-output-token cap, temperature `0`, and thinking disabled. Keep prefix reuse enabled, with a fresh shared salt and one unmeasured one-token warmup per run. No goodput target is set.

**Checks:** Verify workload fingerprint, token counts, completions, cap hits, and cache hits. Compare throughput, time to first text, full-reply and per-token latency, and sampled active requests. Check actual KV-cache capacity, occupancy and preemptions, since separate server starts can reserve different amounts of GPU memory. With 32 requests, p99 is the slowest observed request, not a stable tail estimate.

```powershell
docker stop vllm-qwen3-4b-postmortem-8k
docker start vllm-qwen3-4b-postmortem-8k-batch8
# After /health and /v1/models confirm readiness:
uv run --locked benchmark_postmortem.py --model Qwen/Qwen3-4B-AWQ --prefix-caching enabled --concurrency 8 --requests 32 --max-tokens 2048 --seed 42

docker stop vllm-qwen3-4b-postmortem-8k-batch8
wsl -d Ubuntu-26.04 -e docker run -d --pull=never --name vllm-qwen3-4b-postmortem-8k-batch16 --gpus all `
    -v '/home/rahul/.cache/huggingface:/root/.cache/huggingface' --env HF_HUB_OFFLINE=1 `
    -p 127.0.0.1:8000:8000 --ipc=host vllm/vllm:v0.34.0 `
    --model Qwen/Qwen3-4B-AWQ --dtype float16 --max-model-len 8192 --max-num-seqs 16 `
    --max-num-batched-tokens 256 --gpu-memory-utilization 1.0
# After /health and /v1/models confirm readiness:
uv run --locked benchmark_postmortem.py --model Qwen/Qwen3-4B-AWQ --prefix-caching enabled --concurrency 16 --requests 32 --max-tokens 2048 --seed 42
```

### December 4, 2026 — Postmortem scaling: 8 and 16 slots results

**At 8 slots, throughput rose 48% over the four-slot baseline, with no KV-cache preemptions. At 16 slots, throughput rose another 14%, but the KV cache filled and vLLM recorded 22 preemption events.** Median full-reply latency rose from **32.34 s** at 8 slots to **47.58 s** at 16.

The [8-slot run](benchmark_results/postmortem/2026-12-04-workload-optimization-scaling/batch8-run-01.txt) ran from 22:38:49 to 22:41:06 (UTC+05:30). Its server was stopped before the 16-slot server started. The [16-slot run](benchmark_results/postmortem/2026-12-04-workload-optimization-scaling/batch16-run-01.txt) ran from 22:43:14 to 22:45:14. The [environment record](benchmark_results/postmortem/2026-12-04-workload-optimization-scaling/environment.txt) confirms matching image, checkpoint, client, lockfile, and prompt hashes against the baseline. Both runs matched the workload fingerprint and prompt count; client and server token totals agreed. All 32 replies per run generated at least 1,024 tokens and none reached the cap. The two runs differed by only 24 output tokens (0.06%).

| Metric | 4 slots / 4 clients (baseline) | 8 slots / 8 clients | 16 slots / 16 clients |
|---|---:|---:|---:|
| Requests completed / failed per run | 32 / 0 | 32 / 0 | 32 / 0 |
| Prompt / output tokens per run | 73,482 / 42,727–43,354 | 73,482 / 43,359 | 73,482 / 43,335 |
| Measured wall time (s) | 195.72–197.14 | 134.28 | 117.30 |
| Aggregate output tokens/s | 218.60 | 322.9 | 369.4 |
| Successful requests/s | 0.1628 | 0.2383 | 0.2728 |
| Client time to first text, p50 / p95 / p99 (ms) | 195 / 394 / 532 | 271 / 1,021 / 1,103 | 873 / 4,787 / 9,406 |
| Client end-to-end, p50 / p95 / p99 (s) | 23.96 / 28.19 / 29.88 | 32.34 / 37.37 / 38.37 | 47.58 / 66.82 / 69.82 |
| Estimated client TPOT, p50 (ms/token) | 17.8 | 23.9 | 33.2 |
| Server mean queue / prefill (ms) | 3.90–7.32 / 172.41–177.24 | 65.50 / 233.76 | 1,086.70 / 376.58 |
| Server mean decode (s) / inter-token latency (ms) | 23.70–24.06 / 17.76–17.77 | 32.14 / 23.74 | 47.58 / 35.16 |
| Average / peak sampled active requests | 3.9 / 4 | 7.7 / 8 | 11.6 / 16 |
| Peak sampled waiting requests | 1–2 | 4 | 12 |
| Prefix hits / queried tokens per run | 63,488 / 73,482 (86.4%) | 63,488 / 73,482 (86.4%) | 63,488 / 73,482 (86.4%) |
| Reserved KV capacity / peak sampled occupancy | 22,528 / 37.6% | 22,528 / 64.4% | 17,408 / 100% |
| KV-cache preemption events per run | 0 | 0 | 22 |
| Peak sampled device-wide VRAM (MiB) | 6,029 | 6,081 | 5,397 |

Baseline rates combine three runs; baseline client percentiles are medians of the three run-level percentiles. The new columns each represent one run, and with 32 requests p99 equals the maximum.

**Interpretation:** Eight slots completed the workload sooner than four, but each user's reply streamed more slowly. At 16 slots the engine reached its limit briefly and averaged only 11.6 active requests. It took longer to admit prompts and the token gaps grew. The [16-slot startup log](benchmark_results/postmortem/2026-12-04-workload-optimization-scaling/batch16-server-startup-excerpt.txt) shows 0.72 GiB set aside for transient activations versus 0.09 GiB at [8 slots](benchmark_results/postmortem/2026-12-04-workload-optimization-scaling/batch8-server-startup-excerpt.txt), and a smaller automatically reserved KV pool (2.39 vs 3.09 GiB). Lower device-wide VRAM usage did not prevent that pool from filling. The preemptions show cache pressure; they count events, not distinct requests, and this test does not isolate their contribution to the slowdown.

**Learning: The useful batch size depends on the workload.** The [short-chat test](#november-29-2026--continuous-batching-24-slot-scaling-results), with replies capped at 128 tokens, used only 25.5% of its reserved KV pool at 24 slots. It [also hit the cache limit at 96 slots](#november-29-2026--continuous-batching-96-slot-scaling-results). For postmortems, even though requests reused most of the prompt, each reply still added its own attention data to the cache as it generated over 1,000 tokens. Here the pool filled at 16 slots: another 14% throughput over 8 slots came with a rise in median completion time from 32 to 48 seconds.

Tune concurrency for the expected prompt and reply lengths, and judge throughput alongside user-facing latency and cache pressure. These are observations from two different benchmark setups, not a controlled test of reply length alone: context limits, prefix reuse, and reserved cache capacity also differed.

The 16-slot server was left running. **Next suggested step:** Repeat these configurations before choosing a serving default. Eight slots is the better candidate so far if the goal is higher throughput without the cache pressure and long waits observed at 16.

### December 4, 2026 — Eight-slot postmortem: 512-token budget protocol

**Question and hypothesis:** Can a 512-token scheduling budget improve time to first text without slowing replies that are already streaming? The warmed prefix covers 1,984 tokens per request, leaving roughly 300–380 prompt tokens to process. This does not fit in one 256-token step, but one request's remaining prompt can fit at 512 if the scheduler has room. I expect the gain, if any, to show up more in first-text latency than in whole-run throughput. Larger steps could still lengthen gaps between streamed tokens or lead vLLM to reserve a smaller KV pool.

**Single intended change:** Compare one 512-token trial with the [existing 256-token run at eight slots and eight clients](benchmark_results/postmortem/2026-12-04-workload-optimization-scaling/batch8-run-01.txt). Keep the same GPU, image, checkpoint, 8K context, warmed prefix reuse, 32 seed-42 cases, 2,048-output-token cap, temperature `0`, and thinking disabled. The client uses a fresh shared salt and one unmeasured one-token warmup. This is one run per setting, not a repeatability test.

**Checks:** Verify workload fingerprint, token totals, cap hits, failures, and prefix hits. Compare median and p95 first-text and completion times, estimated client time per output token, server inter-token latency, and throughput. Check actual reserved KV capacity, occupancy, and preemptions rather than assuming the 256-token run's headroom carries over.

```powershell
docker stop vllm-qwen3-4b-postmortem-8k-batch16
wsl -d Ubuntu-26.04 -e docker run -d --pull=never --name vllm-qwen3-4b-postmortem-8k-batch8-budget512 --gpus all `
    -v '/home/rahul/.cache/huggingface:/root/.cache/huggingface' --env HF_HUB_OFFLINE=1 `
    -p 127.0.0.1:8000:8000 --ipc=host vllm/vllm:v0.34.0 `
    --model Qwen/Qwen3-4B-AWQ --dtype float16 --max-model-len 8192 --max-num-seqs 8 `
--max-num-batched-tokens 512 --gpu-memory-utilization 1.0
# After /health and /v1/models confirm readiness:
uv run --locked benchmark_postmortem.py --model Qwen/Qwen3-4B-AWQ --prefix-caching enabled --concurrency 8 --requests 32 --max-tokens 2048 --seed 42
```

### December 4, 2026 — Eight-slot postmortem: 512-token budget results

**At 512 tokens, median time to first text fell 19% (271 to 219 ms), but p95 rose 6% (1,021 to 1,085 ms).** Output throughput and mean server inter-token latency barely changed. The workload fit in the smaller KV pool without preemptions, but with less room to spare.

The [512-token run](benchmark_results/postmortem/2026-12-04-workload-optimization-batch8-budget512/run-01.txt) ran from 23:54:11 to 23:56:24 (UTC+05:30). The [environment record](benchmark_results/postmortem/2026-12-04-workload-optimization-batch8-budget512/environment.txt) confirms that the image, checkpoint, client, lockfile, and prompt hashes matched the 256-token run. Both runs reported the same workload fingerprint and prompt and cache-hit counts. Client and server token totals agreed in each run, and all replies generated at least 1,024 tokens without hitting the cap.

| Metric | [256-token budget](benchmark_results/postmortem/2026-12-04-workload-optimization-scaling/batch8-run-01.txt) | [512-token budget](benchmark_results/postmortem/2026-12-04-workload-optimization-batch8-budget512/run-01.txt) |
|---|---:|---:|
| Requests completed / failed | 32 / 0 | 32 / 0 |
| Prompt / output tokens | 73,482 / 43,359 | 73,482 / 42,715 |
| Wall time (s) | 134.28 | 131.09 |
| Aggregate output tokens/s | 322.9 | 325.8 |
| Successful requests/s | 0.2383 | 0.2441 |
| Client time to first text, p50 / p95 / p99 (ms) | 271.2 / 1,021.4 / 1,102.9 | 219.2 / 1,085.1 / 1,130.2 |
| Client end-to-end, p50 / p95 / p99 (s) | 32.34 / 37.37 / 38.37 | 31.50 / 37.21 / 38.76 |
| Estimated client TPOT, p50 (ms/token) | 23.9 | 23.7 |
| Server mean queue / prefill (ms) | 65.50 / 233.76 | 31.74 / 227.54 |
| Server mean inter-token latency (ms) | 23.74 | 23.64 |
| Prefix hits / queried tokens | 63,488 / 73,482 (86.4%) | 63,488 / 73,482 (86.4%) |
| Reserved KV capacity / peak sampled occupancy | 22,528 / 64.4% | 17,920 / 81.0% |
| KV-cache preemptions | 0 | 0 |
| Peak sampled device-wide VRAM (MiB) | 6,081 | 5,451 |

**Interpretation:** Mean queue time fell by about 34 ms, while mean prefill fell by only 6 ms. These are server means, not a breakdown of client median latency. The 512-token run generated 1.5% fewer output tokens, so the shorter wall time and median completion time are not clean evidence of faster generation. Throughput rose by less than 1%, and p95 completion time was similar. At 32 requests per run, p95 is the second-slowest request and p99 is the slowest, so the apparent first-text tail regression needs a repeat.

**Memory trade-off:** The [512-token startup log](benchmark_results/postmortem/2026-12-04-workload-optimization-batch8-budget512/server-startup-excerpt.txt) reports 0.72 GiB set aside for transient activations, up from 0.09 GiB at 256. The automatic KV pool shrank from 3.09 to 2.46 GiB. Both runs occupied roughly 14,500 token slots at the sampled peak, based on the reported occupancy and pool capacity. The higher occupancy percentage at 512 mostly reflects the smaller pool, not more attention data in use.

The 512-token server was left running. **Next suggested step:** Repeat both budgets before choosing a default. In this trial, 512 improved typical first-text latency but did not show a clear throughput or tail-latency win; 256 retained more cache headroom.

### December 5, 2026 — Eight-slot postmortem: 512-token repeat protocol

**Question:** Does the 512-token pilot's small throughput gain over the [256-token run](benchmark_results/postmortem/2026-12-04-workload-optimization-scaling/batch8-run-01.txt) recur, and what happens to median and p95 first-text latency?

Run three fresh repetitions in sequence on the same eight-slot 512-token server process, with eight clients, warmed prefix reuse, and all other settings unchanged from the pilot. Each repetition uses its own shared salt and one unmeasured one-token warmup. Keep the pilot separate from the three-run summary. Compare the observed range and combined throughput against the one existing 256-token measurement; this checks repeatability on the 512 side only and cannot establish run-to-run variation at 256. Check token counts, cap hits, failures, prefix hits, latency, and KV-cache occupancy and preemptions.

```powershell
# Run three times, sequentially, without restarting the server:
uv run --locked benchmark_postmortem.py --model Qwen/Qwen3-4B-AWQ --prefix-caching enabled --concurrency 8 --requests 32 --max-tokens 2048 --seed 42
```

### December 5, 2026 — Eight-slot postmortem: repeated 256 vs. 512 comparison

**The first-text gain repeated: median time to first text fell from 263 to 211 ms (19.5%) at 512 tokens, and every 512-token run had a lower median than every 256-token run.** Combined output throughput also edged up from **322.68 to 324.74 tokens/s (+0.64%)**, but the per-run ranges overlapped. This confirms a first-text improvement in the tested setup, not a clear throughput win.

After the three 512-token runs (00:03–00:10 UTC+05:30) finished, I stopped that server with `docker stop vllm-qwen3-4b-postmortem-8k-batch8-budget512` and restarted the existing 256-token container with `docker start vllm-qwen3-4b-postmortem-8k-batch8`. Once `/health` and `/v1/models` confirmed readiness, I ran the same command and warmup protocol three times (00:12–00:19). The [256-token environment record](benchmark_results/postmortem/2026-12-05-workload-optimization-batch8-budget256-repeats/environment.txt) and [512-token environment record](benchmark_results/postmortem/2026-12-05-workload-optimization-batch8-budget512-repeats/environment.txt) confirm matching image, checkpoint, and file hashes, with no restarts within either run set.

- **256-token raw logs:** [run 1](benchmark_results/postmortem/2026-12-05-workload-optimization-batch8-budget256-repeats/run-01.txt), [run 2](benchmark_results/postmortem/2026-12-05-workload-optimization-batch8-budget256-repeats/run-02.txt), [run 3](benchmark_results/postmortem/2026-12-05-workload-optimization-batch8-budget256-repeats/run-03.txt).
- **512-token raw logs:** [run 1](benchmark_results/postmortem/2026-12-05-workload-optimization-batch8-budget512-repeats/run-01.txt), [run 2](benchmark_results/postmortem/2026-12-05-workload-optimization-batch8-budget512-repeats/run-02.txt), [run 3](benchmark_results/postmortem/2026-12-05-workload-optimization-batch8-budget512-repeats/run-03.txt).

| Metric | 256 tokens (3 runs) | 512 tokens (3 runs) |
|---|---:|---:|
| Requests completed / failed, total | 96 / 0 | 96 / 0 |
| Prompt tokens / prefix hits, each run | 73,482 / 63,488 (86.4%) | 73,482 / 63,488 (86.4%) |
| Output tokens / measured wall time, total | 130,584 / 404.68 s | 128,497 / 395.69 s |
| Output tokens/s, combined (per-run range) | 322.68 (322.0–323.4) | 324.74 (323.3–327.5) |
| Successful requests/s, combined | 0.2372 | 0.2426 |
| Client first text, p50 (ms) | 262.6 (249.5–267.8) | 211.3 (207.3–211.4) |
| Client first text, p95 (ms) | 924.0 (919.9–1,043.4) | 888.7 (886.2–889.3) |
| Client completion, p50 / p95 (s) | 32.22 / 38.63 | 31.43 / 37.28 |
| Estimated client TPOT, p50 (ms/token) | 23.9 | 23.7–23.8 |
| Server mean queue / prefill (ms) | 46.44–69.08 / 232.33–244.63 | 36.44–38.31 / 221.06–222.90 |
| Server mean inter-token latency (ms) | 23.80–23.84 | 23.62–23.69 |
| Reserved KV capacity / highest sampled occupancy | 22,528 / 65.0% | 17,920 / 81.4% |
| KV-cache preemptions, total | 0 | 0 |
| Peak sampled device-wide VRAM (MiB) | 6,081 | 5,451 |

Combined rates divide total counts by summed wall time. Client first-text and completion percentiles summarise run-level percentiles using the median across runs, not pooled requests; TPOT is shown as a run-level range. Both December 4 pilot observations are excluded. All six repeats had the same workload fingerprint, matching client and server token totals, no cap hits, and at least 1,024 generated tokens per reply.

**Interpretation:** First-text p95 was also lower in all three 512-token repeats, unlike the 512-token pilot. With 32 requests per run, p95 depends on the second-slowest request, so the median is the stronger result. The 512-token runs generated 1.6% fewer output tokens; the 2.3% gain in requests/s and shorter completion times are not equivalent to faster token generation. Also, the budgets ran in blocks (512 first, then 256), with one server process per budget, not in alternating order. Treat the sub-1% output-throughput difference as small relative to observed variability.

The [256-token startup log](benchmark_results/postmortem/2026-12-05-workload-optimization-batch8-budget256-repeats/server-startup-excerpt.txt) confirms a 3.09 GiB KV pool, versus the [512-token server's](benchmark_results/postmortem/2026-12-04-workload-optimization-batch8-budget512/server-startup-excerpt.txt) 2.46 GiB pool. For this warmed workload at eight slots, 512 is the better candidate if faster first text matters; 256 gives more cache headroom for longer or more varied requests, which were not tested here. The 256-token server was left running.

### December 5, 2026 — Workload optimisation plots

- [Batching scaling](benchmark_plots/postmortem/workload_optimization/batching_scaling/): eight figures from the December 4 runs at 4, 8, and 16 slots and matching client concurrency, with a fixed 256-token budget and warmed prefix reuse. The labels distinguish the three-run baseline from the single runs at 8 and 16. The [preemption plot](benchmark_plots/postmortem/workload_optimization/batching_scaling/kv_cache_preemptions.png) shows where the reserved cache filled.
- [Token-budget comparison](benchmark_plots/postmortem/workload_optimization/chunked_prefill/): seven figures from the six December 5 runs at 8 slots and 8 clients, with warmed prefix reuse. The December 4 pilot observations are excluded. Compare [time to first text](benchmark_plots/postmortem/workload_optimization/chunked_prefill/ttft.png), [output throughput](benchmark_plots/postmortem/workload_optimization/chunked_prefill/throughput.png), and [KV-cache occupancy](benchmark_plots/postmortem/workload_optimization/chunked_prefill/kv_cache_occupancy.png) together to see the gain in responsiveness, nearly flat throughput, and reduced cache headroom.

Client percentiles summarise run-level percentiles, not pooled requests; whiskers show the observed minimum and maximum, not confidence intervals. One-run configurations do not show run-to-run variation. Regenerate the figures in PowerShell with `uv run --locked plot_postmortem_results.py --suite workload-optimization`. No benchmarks were rerun.

## 10. Overload Scenarios

### December 5, 2026 — Postmortem burst at 30 clients: test protocol

**Question and hypothesis:** Under a burst of 30 postmortem clients, how does raising the server's active-sequence limit change queue depth and delay, tail latency, throughput, and failures? This adapts the [README overload stretch goal](README.md#stretch-goals) to 30 rather than 100 client requests in flight. I expect 8 slots to drain the queue faster than the 4-slot control. At 12, more requests can start together, but longer gaps between tokens or KV-cache pressure could offset some of that gain.

**Control and single intended change:** Hold client concurrency at 30 and test `--max-num-seqs` of 4, 8, and 12 in that order. Keep the RTX 4060, `Qwen/Qwen3-4B-AWQ`, vLLM `0.34.0`, FP16 compute, the 8,192-token context and 256-token scheduling budget, and automatic KV allocation. Use the same 32 postmortem cases, seed `42`, a 2,048-output-token cap, temperature `0`, and thinking disabled. Keep prefix reuse enabled, with a fresh shared salt and one unmeasured one-token warmup before each repetition. Run three trials sequentially per setting without restarting between trials. Use the same 300-second socket timeout throughout so the 4-slot configuration can report long queue waits instead of cutting them off at the default 120 seconds. This is a socket inactivity timeout, not a latency target.

**Measurements and scope:** Check workload fingerprints, input and output totals, output-cap hits, prefix hits, and failures. Compare client time to first text and end-to-end p50/p95/p99, requests/s and output tokens/s, sampled server queue depth, server queue/prefill/ITL, and actual KV capacity, occupancy, and preemptions. Sampled waiting depth can miss brief peaks; server queue time is measured separately. With 30 client slots and only 32 requests, this closed-loop test mostly measures the initial burst and how quickly it drains, not steady-state overload or a fixed arrival rate. Each run's p99 is its slowest request. No goodput target is set.

```powershell
docker stop vllm-qwen3-4b-postmortem-8k-batch8
docker start vllm-qwen3-4b-postmortem-8k       # 4 slots
# After all three 4-slot trials finish:
docker stop vllm-qwen3-4b-postmortem-8k
docker start vllm-qwen3-4b-postmortem-8k-batch8
# After all three 8-slot trials finish:
docker stop vllm-qwen3-4b-postmortem-8k-batch8
wsl -d Ubuntu-26.04 -e docker run -d --pull=never --name vllm-qwen3-4b-postmortem-8k-batch12 --gpus all `
    -v '/home/rahul/.cache/huggingface:/root/.cache/huggingface' --env HF_HUB_OFFLINE=1 `
    -p 127.0.0.1:8000:8000 --ipc=host vllm/vllm:v0.34.0 `
    --model Qwen/Qwen3-4B-AWQ --dtype float16 --max-model-len 8192 --max-num-seqs 12 `
    --max-num-batched-tokens 256 --gpu-memory-utilization 1.0
```

After `/health` and `/v1/models` confirm readiness for each setting, run the following command three times before switching servers:

```powershell
uv run --locked benchmark_postmortem.py --model Qwen/Qwen3-4B-AWQ --prefix-caching enabled --concurrency 30 --requests 32 --max-tokens 2048 --seed 42 --timeout 300
```

### December 5, 2026 — Postmortem burst at 30 clients: results

**Twelve slots drained the burst fastest and produced the lowest first-text and completion latencies of the three settings, even though its KV cache filled.** Aggregate output throughput rose from **216.89 tokens/s** at 4 slots to **318.64** at 8 and **378.95** at 12. Median time to first text fell from **82.33 s** to **45.09 s** to **37.25 s**. All **288 requests** completed without failures.

The three sets ran sequentially from 00:33 to 01:00 (UTC+05:30), in 4, 8, 12 order. The [environment record](benchmark_results/postmortem/2026-12-05-overload-30-clients/environment.txt) contains the exact commands, matching image, checkpoint, and client and workload hashes, and the unchanged server start times within each set. Raw logs and startup evidence: [4 slots](benchmark_results/postmortem/2026-12-05-overload-30-clients/batch4/), [8 slots](benchmark_results/postmortem/2026-12-05-overload-30-clients/batch8/), [12 slots](benchmark_results/postmortem/2026-12-05-overload-30-clients/batch12/).

| Metric | 4 slots / 30 clients | 8 slots / 30 clients | 12 slots / 30 clients |
|---|---:|---:|---:|
| Requests completed / failed, total | 96 / 0 | 96 / 0 | 96 / 0 |
| Output tokens / measured wall time, total | 129,274 / 596.03 s | 129,741 / 407.17 s | 130,220 / 343.63 s |
| Wall time per run (s) | 196.71–200.56 | 133.32–137.81 | 113.18–115.58 |
| Aggregate output tokens/s, combined (per-run range) | 216.89 (215.2–218.6) | 318.64 (314.1–321.6) | 378.95 (375.3–383.1) |
| Successful requests/s, combined | 0.1611 | 0.2358 | 0.2794 |
| Client first text, p50 / p95 / p99 (s) | 82.33 / 162.94 / 167.88 | 45.09 / 99.72 / 101.64 | 37.25 / 76.99 / 78.01 |
| Client completion, p50 / p95 / p99 (s) | 108.67 / 187.68 / 192.05 | 80.60 / 130.35 / 132.08 | 76.13 / 111.75 / 112.19 |
| Estimated client TPOT, p50 (ms/token) | 17.8 | 23.8–24.0 | 28.2–28.4 |
| Server mean queue time (s) | 82.37–82.62 | 46.36–47.13 | 31.93–31.98 |
| Server mean prefill / inter-token latency (ms) | 170.56–173.89 / 17.76–17.78 | 229.14–235.57 / 23.66–23.84 | 316.88–335.42 / 27.58–27.90 |
| Average / peak sampled active requests | 3.8–3.9 / 4 | 7.5–7.6 / 8 | 10.3–10.5 / 12 |
| Average / peak sampled waiting requests | 13.2–13.3 / 26–27 | 10.9–11.1 / 26 | 9.0–9.1 / 26 |
| Reserved KV capacity / highest sampled occupancy | 22,528 / 37.9% | 22,528 / 65.0% | 17,920 / 100% |
| KV-cache preemptions, per run | 0 / 0 / 0 | 0 / 0 / 0 | 5 / 5 / 7 |
| Peak sampled device-wide VRAM (MiB) | 6,029 | 6,081 | 5,449 |

Combined rates divide total counts by summed wall time. Client latency percentiles are medians of the three run-level percentiles, not pooled values; with 32 requests, each run's p99 is its slowest request. Ranges show run-level variation. The workload fingerprint matched in all nine trials: each processed **73,482 prompt tokens**, with **63,488 prefix hits (86.4%)**. Client and server token totals agreed. Every reply reached at least 1,024 output tokens, none hit the cap, and total output volume differed by less than 0.8% between settings.

**Interpretation:** Moving from 8 to 12 slots added **19% throughput** and reduced p95 completion time from **130.35 s to 111.75 s**. Each reply streamed more slowly at 12 once it started, but the queue moved faster, so users still finished sooner overall. The initial burst could leave roughly as many requests waiting at the sampled peak regardless of the slot limit; average sampled depth and measured queue delay separated the settings more clearly. The [12-slot startup log](benchmark_results/postmortem/2026-12-05-overload-30-clients/batch12/server-startup-excerpt.txt) shows a smaller automatic KV pool (2.46 GiB versus 3.09 GiB at 4 and 8) and a larger allowance for transient activations. It preempted requests in every run despite lower device-wide VRAM usage. The 17 events are not necessarily 17 distinct requests or failures.

The [four-client, four-slot baseline](#december-4-2026--official-postmortem-combined-settings-baseline) delivered about the same throughput (218.60 tokens/s) as four slots under this burst (216.89), but its median first text was **195 ms** rather than **82.33 s**. That is a cross-session comparison, but it illustrates why throughput alone misses overload: more waiting clients can leave the GPU doing about the same amount of work per second. Twelve slots was best for draining this burst, not proof of acceptable interactive latency or a sustainable arrival rate. Eight slots avoided preemptions but left users waiting longer. The 12-slot server was left running.

### December 5, 2026 — 30-client burst plots

Generated [nine PNGs](benchmark_plots/postmortem/overload_30_clients/) from the nine measured burst trials (three each at 4, 8, and 12 server slots with 30 client requests in flight). No benchmarks were rerun.

- [Throughput](benchmark_plots/postmortem/overload_30_clients/throughput.png), [first text](benchmark_plots/postmortem/overload_30_clients/ttft.png), and [completion latency](benchmark_plots/postmortem/overload_30_clients/end_to_end_latency.png) show how faster burst drain reduced user waits. Both client latency charts use seconds; percentiles are medians of run-level percentiles, not pooled, and p99 is each run's maximum before summarising across runs.
- [Server prefill and queue time](benchmark_plots/postmortem/overload_30_clients/server_prompt_timing.png) and [sampled queue depth](benchmark_plots/postmortem/overload_30_clients/queue_depth.png) separate time spent waiting from the number of waiting requests. Peak depth was similar across configurations, but typical depth and mean queue time fell as slots increased.
- [Estimated client TPOT](benchmark_plots/postmortem/overload_30_clients/tpot.png) and [server inter-token latency](benchmark_plots/postmortem/overload_30_clients/server_itl.png) show slower individual streams at higher slot limits. [KV occupancy](benchmark_plots/postmortem/overload_30_clients/kv_cache_occupancy.png) and [preemptions](benchmark_plots/postmortem/overload_30_clients/kv_cache_preemptions.png) show where the 12-slot server filled its smaller reserved pool and recorded five to seven preemption events per run.

Whiskers show observed minimum and maximum across runs, not confidence intervals. Regenerate the figures in PowerShell:

```powershell
uv run --locked plot_postmortem_results.py --suite overload
```
