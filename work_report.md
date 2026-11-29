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
4. **Review sample answers.** I tested Qwen3 4B AWQ on the running batch-1 container with three prompts: a plain-English explanation, a Python coding task, and a support-ticket extraction task that requested JSON. I found all three answers satisfactory. Each finished naturally within the 1,024-output-token cap. The [prompt samples](batch1_prompt_samples.md) record the exact prompts and answers.

**Final choice:** Use [`Qwen/Qwen3-4B-AWQ`](https://huggingface.co/Qwen/Qwen3-4B-AWQ) for the serving experiments. AWQ is a weight quantisation method; here it stores most weights at 4-bit precision. This checkpoint left room for the cache and completed all 100 requests in the [November 29 reference run](local_llm_journal.md#8-conclusion-baseline-for-progressive-optimization). The sample answers supported the choice, but this was not a comparison of answer quality across models or a broader validation of extraction accuracy.

**Next step:** Workload selection. Choose which workload to benchmark first.

## 3. Inference Workload Selection

### November 29, 2026

**Decision:** Start with real-time, interactive chat. It keeps the first benchmark simple: send independent prompts, stream the replies, and see how long users wait when several requests are in flight. A batch extraction workload can be added later with its own baseline and correctness checks.

**How I simulate users:** My custom Python script, [`benchmark_vllm.py`](benchmark_vllm.py), draws from [`benchmark_prompts.txt`](benchmark_prompts.txt) in a reproducibly shuffled order. It keeps up to a configurable number of requests in flight, starting another as a slot opens until the prompts are exhausted. It records the wait for the first nonempty streamed text and the time to finish each reply. This simulates concurrent single-turn requests, not multi-turn conversations or users pausing between messages.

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
- **Client:** Stream independent chat prompts from [benchmark_prompts.txt](benchmark_prompts.txt), with seed `42`, temperature `0`, thinking disabled, and at most 128 output tokens. Record request and token counts, cap hits, failures, latency percentiles, throughput, and server timing. No goodput target was supplied, so goodput is not measured.
- **Warmup and cache policy:** Send four warmup requests (excluded from the baseline), then run three measured repetitions on the same container without restarting it. Each request gets a unique salt to prevent reuse of prompt prefixes across requests; the KV cache within each request, compiled code, and CUDA graphs remain in use. Check that the runs processed comparable token counts and that prefix-cache hits remained zero.

**Commands (PowerShell):**

```powershell
# Warmup; excluded from baseline results
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 4 --max-tokens 128 --seed 42

# Measured command; run three times
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 100 --max-tokens 128 --seed 42
```

### November 29, 2026 — Official baseline results

**These three repetitions are the baseline for future comparisons.** They ran from 19:42 to 19:50 (UTC+05:30), after the [four-request warmup](benchmark_results/2026-11-29-baseline/warmup.txt) completed in 6.56 s. The [environment record](benchmark_results/2026-11-29-baseline/environment.txt) confirms the container did not restart. It records the vLLM image ID and cached model revision (not pinned at launch), Docker 29.9.3, NVIDIA driver 621.40, Python 3.14.4, uv 0.11.7, and hashes of the client script, prompts, and dependency lock.

| Metric | [Run 1](benchmark_results/2026-11-29-baseline/run-01.txt) | [Run 2](benchmark_results/2026-11-29-baseline/run-02.txt) | [Run 3](benchmark_results/2026-11-29-baseline/run-03.txt) |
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

**Difference from the journal run:** The workload and server flags matched, but the new [server startup log](benchmark_results/2026-11-29-baseline/server-startup-excerpt.txt) shows a final KV cache of **23,040 tokens (3.16 GiB)**, compared with **18,432 tokens (2.53 GiB)** in the journal. Device-wide VRAM peaked at **6,061 MiB**, versus **5,413 MiB** in the journal. Even with this difference, peak cache occupancy was only 0.8% in the new runs, and throughput was close to the earlier 81.8 tokens/s. This was not a controlled test of cache sizing; the older measurements remain historical context, not comparison denominators.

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

There are `36 × (2 × 2,560 + 2 × 128) + 2,560 = 196,096` normalisation weights. The [cached Safetensors header](benchmark_results/2026-11-29-baseline/model-memory-evidence.txt) independently confirms the payload and shows that the 16-bit embeddings and normalisation weights are stored as BF16, while the AWQ scales are FP16. The file itself also includes a roughly 100 KiB header. On disk, the checkpoint size is not a GPU allocation; the measured **2.50 GiB** vLLM model-loading figure is the runtime comparison and excludes the later KV-cache allocation.

#### KV cache per token

Using the supplied formula:

```text
KV bytes/token = 2 × layers × KV heads × head dimension × bytes/element
               = 2 × 36 × 8 × 128 × 2
               = 147,456 bytes/token = 144 KiB/token
```

The first `2` counts the key and the value; the last `2` is the number of bytes per FP16 element. Use **8 KV heads**, not 32 query heads: Qwen3 uses grouped-query attention, so four query heads share each KV head. The [engine log](benchmark_results/2026-11-29-baseline/model-memory-evidence.txt) shows `kv_cache_dtype=auto` with `dtype=torch.float16`. AWQ's 4-bit weight storage does not make the KV cache 4-bit.

| Capacity | Estimated KV memory |
|---|---:|
| One 64-token cache block | 9 MiB |
| One full 2,048-token sequence (prompt and reply combined) | 288 MiB |
| The baseline's 23,040-token pool (360 blocks) | 3,240 MiB = **3.164 GiB** |

**Check against the official baseline:** The calculated pool size matches the [vLLM startup allocation of 3.16 GiB](benchmark_results/2026-11-29-baseline/server-startup-excerpt.txt). Adding that pool to the reported model-loading figure gives roughly **5,800 MiB**, versus **6,061 MiB** sampled device-wide in the benchmark. The remaining **~261 MiB** is not a direct measurement of one component: the device reading includes memory outside the weights and KV cache, and the two figures use different accounting scopes. The server allocates the pool to serve requests; the benchmark's 0.8% peak occupancy measures how much of the pool was in use, not how much GPU memory was allocated. No new benchmark was needed for this check.

#### Batch-1 decode bandwidth estimate

The [RTX 4060 Laptop GPU](https://www.notebookcheck.net/NVIDIA-GeForce-RTX-4060-Laptop-GPU-Benchmarks-and-Specs.675692.0.html) has a theoretical peak VRAM bandwidth of **256 GB/s** (`16 Gbit/s per pin × 128 bits ÷ 8`). If each decode step for one active sequence reads the model weights and quantisation data from VRAM once and sustains that peak bandwidth, the supplied formula gives:

```text
Batch-1 decode ceiling ≈ peak VRAM bandwidth ÷ weight bytes per token
                      = 256,000,000,000 bytes/s ÷ 2,665,925,632 bytes/token
                      ≈ 96.0 output tokens/s
```

The [official baseline](#november-29-2026--official-baseline-results) measured **82.37 output tokens/s** across the full workload, about **86% of this estimate**. That ratio is not a bandwidth measurement: the baseline includes prompt processing and request overhead, and the estimate ignores other VRAM traffic such as KV-cache reads and writes. It also assumes the full weight payload comes from VRAM on every decode step, rather than measuring how much is served from on-chip cache.

The full roofline analysis is deferred until the end of the project.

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

The one-slot container was stopped and the four-slot container was started on the same port. The [environment record](benchmark_results/2026-11-29-continuous-batching/environment.txt) confirms matching image, cached checkpoint revision, software versions, and client file hashes. After the [four-request warmup](benchmark_results/2026-11-29-continuous-batching/warmup.txt) completed in 1.97 s, the three measured runs took place from 20:38 to 20:41 (UTC+05:30). Raw outputs: [run 1](benchmark_results/2026-11-29-continuous-batching/run-01.txt), [run 2](benchmark_results/2026-11-29-continuous-batching/run-02.txt), and [run 3](benchmark_results/2026-11-29-continuous-batching/run-03.txt).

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

**Runtime differences and limits:** The [four-slot startup log](benchmark_results/2026-11-29-continuous-batching/server-startup-excerpt.txt) shows 0.04 GiB for CUDA graphs and a final cache pool of 22,528 tokens (3.09 GiB), versus 0.02 GiB and 23,040 tokens (3.16 GiB) in the baseline. These were automatic allocations in separate server starts, not independently controlled settings. Neither test came close to filling its cache. The result applies to four clients on this short, capped workload; it does not establish behaviour under higher concurrency or longer contexts.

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

After the [four-request warmup](benchmark_results/2026-11-29-continuous-batching-12/warmup.txt), the 12-slot container completed three measured runs: [run 1](benchmark_results/2026-11-29-continuous-batching-12/run-01.txt), [run 2](benchmark_results/2026-11-29-continuous-batching-12/run-02.txt), and [run 3](benchmark_results/2026-11-29-continuous-batching-12/run-03.txt). The [environment record](benchmark_results/2026-11-29-continuous-batching-12/environment.txt) confirms matching image, checkpoint revision, and benchmark file hashes. Each run completed 100/100 requests with 2,518 prompt tokens, 12,517 output tokens, 93 replies reaching the cap, and zero prefix-cache hits, all matching the four-slot control.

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

**Memory caveat:** The [12-slot startup log](benchmark_results/2026-11-29-continuous-batching-12/server-startup-excerpt.txt) shows more memory kept for transient activations (0.72 vs 0.09 GiB) and a smaller automatic KV pool: **17,920 tokens (2.46 GiB)** versus **22,528 tokens (3.09 GiB)**. The lower device-wide VRAM reading does not mean larger batches inherently save memory. The 12-slot case fit these short requests, but 12 full 2,048-token sequences would exceed its KV pool.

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

After the [four-request warmup](benchmark_results/2026-11-29-continuous-batching-24/warmup.txt), the 24-slot container completed three measured runs: [run 1](benchmark_results/2026-11-29-continuous-batching-24/run-01.txt), [run 2](benchmark_results/2026-11-29-continuous-batching-24/run-02.txt), and [run 3](benchmark_results/2026-11-29-continuous-batching-24/run-03.txt). The [environment record](benchmark_results/2026-11-29-continuous-batching-24/environment.txt) confirms matching image, cached checkpoint revision, and client file hashes. Each run completed 100/100 requests with 2,518 prompt tokens, 12,517 output tokens, 93 cap hits, and zero prefix-cache hits, matching the 12-slot control.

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

**Memory and scope:** The [24-slot startup log](benchmark_results/2026-11-29-continuous-batching-24/server-startup-excerpt.txt) reports **17,408 KV slots (2.39 GiB)**, down from 17,920 (2.46 GiB). CUDA graph memory rose from 0.06 to 0.10 GiB, while the reported transient activation allowance remained 0.72 GiB. The KV pool did not approach capacity for this workload. The runs lasted under 10 seconds each, so this measures the whole 100-request workload, not sustained throughput at 24 active sequences.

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

After the [four-request warmup](benchmark_results/2026-11-29-continuous-batching-96/warmup.txt), the 96-slot container completed three measured runs: [run 1](benchmark_results/2026-11-29-continuous-batching-96/run-01.txt), [run 2](benchmark_results/2026-11-29-continuous-batching-96/run-02.txt), and [run 3](benchmark_results/2026-11-29-continuous-batching-96/run-03.txt). The [environment record](benchmark_results/2026-11-29-continuous-batching-96/environment.txt) confirms matching image, cached checkpoint revision, and benchmark file hashes. Each run completed all 100 requests with no failures, 2,518 prompt and 12,517 output tokens, 93 cap hits, and zero prefix-cache hits, matching the 24-slot control.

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

Ranges span the three run-level statistics. Combined rates divide summed counts by summed wall time: 29.30 s and 23.00 s respectively. The server reached its 96-slot cap but averaged about 67 active requests. Mean token gaps were about 2.7× longer, and queueing grew. The [preemption counters](benchmark_results/2026-11-29-continuous-batching-96/preemptions.txt) rose by 13 after each run (39 total); these count events, not necessarily distinct requests. This confirms cache pressure, but the experiment does not isolate how much of the latency increase was caused by preemption rather than larger scheduling steps or the larger incoming burst.

**Memory and scope:** The [96-slot startup log](benchmark_results/2026-11-29-continuous-batching-96/server-startup-excerpt.txt) shows a **15,872-token KV pool (2.18 GiB)**, down from 17,408 tokens (2.39 GiB). CUDA graph memory rose from 0.10 to 0.26 GiB; the transient activation allowance remained 0.72 GiB. vLLM filled its reserved pool even though the device-wide VRAM reading was only 66.8%; unused device memory was not available as cache blocks under this configuration. With 96 clients and 100 total requests, these runs measure a short burst and its drain, not sustained 96-way serving.

The 96-slot container was left running. **Next suggested step:** If looking for a better interactive throughput–latency trade-off, test an intermediate setting such as 48 slots before treating 96 as a serving default.

### November 29, 2026 — Benchmark plots

Generated six PNGs from all 15 measured short-chat runs, covering the one-slot baseline and the 4-, 12-, 24-, and 96-slot configurations. Warmups and the older journal runs were excluded. The charts label server slots separately from client concurrency.

- [Time to first text](benchmark_plots/ttft.png), [end-to-end latency](benchmark_plots/end_to_end_latency.png), and [estimated client TPOT](benchmark_plots/tpot.png): p50, p95, and p99, shown as the median of each run-level statistic with its run-to-run range. TTFT uses a logarithmic axis so both the queued baseline and the faster cases are readable.
- [Server inter-token latency](benchmark_plots/server_itl.png): the median of the run-level server means and their range, separate from estimated client TPOT.
- [Throughput](benchmark_plots/throughput.png): combined output tokens/s and requests/s, with per-run ranges. [KV-cache occupancy](benchmark_plots/kv_cache_occupancy.png): sampled mean and highest sampled peak, with each configuration's own reserved pool size shown.

Added Matplotlib with `uv add matplotlib`. Regenerate the figures from the archived logs in PowerShell with `uv run --locked plot_benchmark_results.py`. No new benchmark runs were needed.
