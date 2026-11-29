# Local LLM Experiment Journal

**Through November 29, 2026.** Goal: find out which open-weight models this laptop can run locally, verify GPU use, and compare Ollama with vLLM.

## 1. Hardware and driver baseline

| Component | What we found |
|---|---|
| CPU and architecture | AMD Ryzen 7 7840HS; **AMD64** (`x86_64` / `x64`), not ARM64 |
| Dedicated GPU | NVIDIA GeForce RTX 4060 Laptop GPU; Ada Lovelace, 3,072 CUDA cores, 8 GB GDDR6 on a 128-bit bus. `nvidia-smi` reported 8,188 MiB of usable VRAM. |
| NVIDIA clocks and power | Official boost range is 1,470–2,370 MHz depending on laptop configuration. `nvidia-smi` reported a 60 W default and 140 W maximum power limit; the maximum isn't an observed power draw. |
| Integrated GPU | AMD Radeon 780M; RDNA 3, 12 compute units (768 stream processors), up to 2.7 GHz. Windows reported 512 MiB for the adapter, but it can borrow system RAM. |
| System RAM | 16 GB (2 × 8 GB at 5,600 MT/s) |
| Windows container setup | WSL2 and Docker Desktop installed; the vLLM container reached CUDA model loading and warmup. |

Initially, driver **566.24** reported **CUDA 12.7**. After the update, `nvidia-smi` reported driver **621.40** and **CUDA UMD 13.5**. That is the driver-reported CUDA version, not the version of a CUDA Toolkit installed on Windows. Before the update, we didn't find `nvcc` on `PATH` or a toolkit in the default install directory.

## 2. Ollama: Qwen3 8B at 4K and 8K

With 8 GB of VRAM, a 4B model leaves more room for context, while an 8B model is a reasonable target at 4-bit quantization. We picked **Qwen3 8B** (Apache 2.0) as a general chat and coding model. Alternatives discussed: Qwen3 4B for more headroom, Llama 3.1 8B Instruct as another open-weight 8B option, and Gemma 3 4B for image input in compatible runtimes.

The first `ollama run` attempt failed because the current PowerShell session didn't recognize `ollama` on `PATH`. Running the installed executable directly worked. Ollama downloaded about **5.2 GB**, and the model returned `READY` to the test prompt.

```powershell
$ollama = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
& $ollama run qwen3:8b
```

At the Ollama `>>>` prompt, we set `/set parameter num_ctx 8192` and checked `ollama ps` from a second terminal. `/save qwen3-8b-8k` was discussed as an optional way to reuse the setting; saving a variant was not verified.

| Configured context | Size reported by `ollama ps` | Processor |
|---|---:|---|
| 4,096 tokens | 5.6 GB | 100% GPU |
| 8,192 tokens | 6.2 GB | 100% GPU |

At 8K, `nvidia-smi` showed **6,047 / 8,188 MiB** of total VRAM in use, **0% GPU utilization**, and **52 °C**. This was an idle snapshot, not a throughput benchmark. `100% GPU` in `ollama ps` describes where the model is loaded; it doesn't mean the GPU is actively computing. The weights stay in VRAM while the model waits for a request.

### Where Ollama keeps the model and how it runs it

- **Model store:** `C:\Users\rahul\.ollama\models`
- **Tag manifest, relative to the store:** `manifests\registry.ollama.ai\library\qwen3\8b`
- **Weights, relative to the store:** `blobs\sha256-a3de86cd1c132c822487ededd47a324c50491393e6565cd14bafa40d0b8e686f`

The **5.23 GB** weights blob has a verified **GGUF v3** header and uses **Q4_K_M** quantization. The manifest maps the tag to the weights and companion files such as the prompt template and model settings. A saved variant can reference the same weights. Unloading the model frees VRAM without removing the files from disk.

The Ollama CLI talks to a local server, which resolves the tag and starts or reuses a runner. `ollama ps` identified the runner for this model as **`llamacpp`**. **GGUF is a file format** for tensors and metadata; **llama.cpp performs inference**. The runner processes the prompt, builds a **KV cache** of attention keys and values to avoid recomputing them for previous tokens, and generates new tokens that Ollama streams back. A larger context increases runtime memory needs without changing the weights file.

## 3. Choosing a checkpoint for vLLM

We discussed two routes, neither of which has been tested here for the 8B model:

- **Reuse the Ollama GGUF:** [vLLM's GGUF support](https://docs.vllm.ai/en/stable/features/quantization/gguf/) is experimental and requires `vllm-gguf-plugin`. A `.gguf` symlink in WSL can point at the existing blob under `/mnt/c/Users/rahul/.ollama/models/blobs/` without duplicating the weights. The matching tokenizer is `Qwen/Qwen3-8B`.
- **Use a Hugging Face Safetensors checkpoint:** vLLM loads this format out of the box, with the model config and tokenizer supplied by the repo or local checkpoint directory. **Safetensors is the file format; AWQ and GPTQ are quantization methods.** The official [Qwen3-8B-AWQ](https://huggingface.co/Qwen/Qwen3-8B-AWQ) checkpoint is a separate ~6.1 GB download. The unquantized BF16 weights alone are about 16 GB, too large for the 4060's VRAM. For a later AWQ test, start at 4K and unload any Ollama model first; the 8K Ollama result does not establish that 8K fits with vLLM.

## 4. First Docker vLLM test: Qwen3 0.6B

For the first smoke test, we chose the smaller **`Qwen/Qwen3-0.6B`** model and Docker image **`vllm/vllm:v0.34.0`**. The commands use Bash syntax, so run them in a **WSL tab** in Windows Terminal. This public, ungated model doesn't require `HF_TOKEN`. For private or gated models, use a read-only token, enter it with a hidden Bash prompt, export it in the same shell, and pass it with `--env HF_TOKEN` rather than pasting it into the Docker command.

**Observed failure:** the image downloaded and container `5372cd4690d8` (`compassionate_nightingale`) exited with code 1. `docker logs --tail 125 5372cd4690d8` showed that CUDA worked, the model loaded, and CUDA graph capture completed. The engine then failed because a single request at the default **40,960-token** limit needed **4.38 GiB of KV cache**, but only **3.49 GiB** was available after warmup. vLLM estimated **32,704 tokens** could fit under those conditions; that estimate can change with free VRAM and runtime settings.

**Successful retry:** reran with an **8,192-token** limit, reused the Hugging Face cache from the same WSL distro, and bound the API to localhost.

```bash
docker run --gpus all \
  -v "$HOME/.cache/huggingface:/root/.cache/huggingface" \
  -p 127.0.0.1:8000:8000 \
  --ipc=host \
  vllm/vllm:v0.34.0 \
  --model Qwen/Qwen3-0.6B \
  --max-model-len 8192
```

Container `1bd33334f56f` (`zen_shirley`) served Swagger at `http://127.0.0.1:8000/docs`; the logs showed HTTP 200 responses from `/health` and `/v1/models`. The engine logged `device_config=cuda`, BF16 with no quantization, and `max_seq_len=8192`. Model loading took **1.12 GiB**, CUDA graph capture used **0.42 GiB**, and the finalized GPU KV cache was **3.55 GiB** (33,280 tokens across requests, still capped at 8,192 per request).

A local `/v1/completions` test produced **512 tokens**. Windows `nvidia-smi` reported these device-wide figures:

| Metric | Idle | During generation |
|---|---:|---:|
| RTX 4060 VRAM used | 5,623 / 8,188 MiB (~69%) | 5,625 / 8,188 MiB |
| GPU utilization | 0% | Up to 98% sampled |
| Memory activity | 0% | Up to 100% sampled |
| Board power | ~1.5 W | Up to 67.8 W sampled |

Idle temperature was about **46 °C**. Memory activity measures how busy GPU memory was, not how much VRAM was occupied. VRAM usage stayed nearly flat during the request because vLLM had already allocated its GPU cache at startup.

**Chat API smoke test:** used `curl.exe` from PowerShell to POST to `http://127.0.0.1:8000/v1/chat/completions` with model `Qwen/Qwen3-0.6B`, a user message asking for the capital of France, and `chat_template_kwargs.enable_thinking` set to `false`. The assistant returned `The capital of France is Paris.` with `finish_reason: stop` and 25 prompt + 8 completion tokens.

## 5. Concurrent chat load test

Added [benchmark_vllm.py](benchmark_vllm.py) and [benchmark_prompts.txt](benchmark_workloads/short_chats/benchmark_prompts.txt). From PowerShell, `python benchmark_vllm.py` sends all 100 unique prompts in a reproducibly shuffled order (seed 42), keeping up to **30 requests in flight**. It streams replies to measure time to first nonempty text (TTFT), uses server-reported token counts, and samples the GPU with `nvidia-smi`. Thinking is disabled and each reply is capped at 128 tokens. Set `--requests` for a subset or `--seed` to change the order.

**Cache control:** vLLM can reuse KV data for matching token prefix blocks, reducing prompt processing, even when the rest of a prompt differs. This does not cache the answer or skip generation. For the default benchmark, a unique `cache_salt` per request isolates prefixes without changing the prompt text or token count. `--reuse-prefixes` omits the salt to let vLLM reuse any matching prefixes; compare the hit counters rather than assuming an unsalted run is warm. Neither option resets CUDA or kernel caches.

**KV cache vs. prefix caching:** the KV cache stores attention keys and values for tokens already processed in a sequence, so each decode step can reuse them. Prefix caching lets a later request reuse that same KV data for matching blocks at the beginning of its prompt. It mainly saves prompt processing and can improve time to first token. A unique salt prevents cross-request reuse, not the normal use of the KV cache during generation.

**First measured run:** same Qwen3 0.6B Docker server, 8K context. All **100/100** completed in **4.02 s**, for **24.91 requests/s** and **2,988.6 aggregate output tokens/s**. The server reported **2,518 prompt tokens, 12,000 output tokens, and 0 prefix-cache hit tokens**. Median / p95 TTFT was **88 / 392 ms**; median / p95 end-to-end latency was **1.03 / 1.36 s**. The short, capped workload isn't representative of long chats: **79 responses hit the output cap**.

Across eight device-wide samples, GPU utilization averaged **85%** and peaked at **99%**. VRAM stayed at **5,645 / 8,188 MiB**, memory activity peaked at **100%**, and power peaked at **74.1 W**. These are sampled readings from one short run, not sustained-load figures.

### Second run: 100 concurrent clients, 1,000 requests

```powershell
python benchmark_vllm.py --concurrency 100 --requests 1000
```

The script shuffled the 100-prompt set ten times and continued to salt each request independently. It now compares before/after `/metrics` counters and histograms and samples running requests, waiting requests, and KV-cache occupancy during the run. Server means use the difference in histogram sums and counts. Bucket-based server percentiles are approximate; if the percentile falls in the first bucket, the script reports only its upper bound.

**Result:** 1,000/1,000 completed in **19.83 s** (**50.43 requests/s**, **6,056 aggregate output tokens/s**). Client median / p95 TTFT was **194 / 425 ms**, and median / p95 end-to-end latency was **2.00 / 2.30 s**. The server counters agreed with the client: **25,180 prompt tokens**, **120,084 output tokens**, and **0 prefix-cache hits**. **806** replies hit the output cap.

| Server-side metric | Run mean |
|---|---:|
| TTFT | 134.98 ms |
| End-to-end latency | 1,852.89 ms |
| Scheduler queue time | 0.03 ms |
| Prefill | 47.19 ms |
| Decode | 1,716.10 ms |
| Inter-token latency | 14.41 ms |

The **76 live scrapes** saw up to **100 running requests**, **no waiting requests**, and **52% peak KV-cache occupancy**. The sampled queue gauge can miss brief waits; the run's mean comes from the queue histogram, whose first bucket ends at 300 ms and is too broad for a precise p95. Across **36 GPU measurements**, utilization averaged **93.3%** and peaked at **99%**; VRAM peaked at **5,775 / 8,188 MiB**, power at **80.7 W**, and temperature at **65.2 °C**. Compared with the first run, aggregate throughput roughly doubled while client p95 end-to-end latency rose from **1.36 s to 2.30 s**.

## 6. Qwen3 8B AWQ startup in vLLM

Stopped the 0.6B container and started `vllm-qwen3-8b` with the same vLLM image, a 2,048-token context, one active sequence, 512 tokens per scheduling step, FP16 compute, and a 90% VRAM budget. The launch left `--enforce-eager` off so compilation and CUDA graphs could run. Logs selected the Marlin kernel for AWQ and FlashAttention 2, but the API was not ready in the initial checks.

During the startup snapshot, Windows reported **0.78 GiB free** and `vmmemWSL` had a **5.68 GiB working set**. Docker reported **4.02 GiB** for the container, while its Linux cgroup recorded **2.47 GiB anonymous** and **2.96 GiB file-backed** memory. These are overlapping views, not additive figures. WSL still reported **3.80 GiB available** with negligible swap use, and Docker had not marked the container OOM-killed. The RTX 4060 separately showed **6,011 MiB** of VRAM in use. This was a startup snapshot, not a successful inference or proof that RAM pressure caused the delay.

**Final result:** the container exited with code 1 (`OOMKilled=false`). The AWQ weights loaded on the GPU (5.71 GiB; about 218 seconds). Peak activations used 1.16 GiB, and CUDA graph capture used 0.02 GiB. After warmup vLLM reported that **zero KV-cache blocks fit inside the 7.2 GiB (90%) VRAM budget** and aborted. The checkpoint was 5.68 GiB on disk and vLLM reported that it skipped prefetch with only 4.03 GiB of host RAM available, but the fatal error was the GPU cache budget, not a host OOM kill. Proposed next test: use `--gpu-memory-utilization 1.0` with everything else unchanged; if that still falls short, lower `--max-num-batched-tokens` to 256 to target peak activation memory.

**Retry (`vllm-qwen3-8b-retry`):** set the GPU budget to **100%** and lowered the batch-token limit to **256** in the same run. Model loading dropped to about **9.2 seconds**, but the measured activation peak was still **1.16 GiB**, graph capture still used **0.02 GiB**, and vLLM reported **6.88 GiB free at startup**. The early cache estimate was **1.12 GiB**; the extensible KV-cache planner still found **zero blocks** after warmup. The container exited with code 1 (`OOMKilled=false`). A proposed next test is a manual **256 MiB KV cache** (`--kv-cache-memory-bytes 268435456`) at **1,024 tokens** to bypass automatic cache sizing while leaving CUDA graphs enabled. This is untested.

## 7. Qwen3 4B AWQ: successful startup

Switched to `Qwen/Qwen3-4B-AWQ` in `vllm-qwen3-4b` with the same retry settings: FP16, 2,048 context, one active sequence, 256 batched tokens, 100% GPU memory budget, and CUDA graphs enabled. `/v1/models` confirmed the model and context cap; a chat request asking `7 × 8` returned `56`.

The logs showed **2.50 GiB** for model loading, **0.72 GiB** peak activations, **0.02 GiB** for CUDA graph capture, and a final **2.53 GiB GPU KV cache (18,432 tokens)**. The early 4.69 GiB cache estimate was not the final allocation. At idle, Windows `nvidia-smi` reported **5,407 MiB used** and **2,550 MiB free**; `/metrics` showed no active or waiting requests and 0% KV-cache occupancy.

At that cache size, the token budget alone would support **9 × 2K, 4 × 4K, 2 × 8K, or 1 × 16K** full-length simultaneous sequences. The current scheduler cap is still one, and changing the scheduling limits can change activation and graph memory and therefore final cache capacity. Proposed tests: raise context to 8K alone; raise batch tokens to 512 and then 1,024 separately; test four active sequences at 4K after verifying that the new run still has at least 16,384 cache tokens.

### Precision comparison

| Model and runtime | Stored weight precision | Runtime precision |
|---|---|---|
| Qwen3 4B AWQ in vLLM | **4-bit AWQ**, stored in Safetensors (~2.67 GB on disk). Not every tensor is quantized. | The run used `--dtype float16` for activations and unquantized floating-point tensors; the AWQ weights remained quantized. |
| Qwen3 8B in Ollama | **Q4_K_M**, stored in a verified GGUF v3 file (5.23 GB on disk). Most weights are roughly 4-bit, with selected tensors stored at higher precision. | `Q4_K_M` describes the stored weights, not the precision of every operation. We did not verify Ollama's activation or KV-cache precision. |

**4B** and **8B** refer to parameter counts, not bit widths. Both checkpoints use roughly 4-bit weights, but AWQ and Q4_K_M are different quantization schemes.

### November 29: four-sequence decode benchmark

Started `vllm-qwen3-4b-batch4` with `--max-num-seqs 4`, keeping the 2,048-token context and 256-token scheduling budget. Startup still allocated **18,432 GPU KV-cache tokens (2.53 GiB)**. CUDA graph capture used **0.04 GiB**, up from 0.02 GiB with one active sequence.

```powershell
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 100
```

All **100/100** requests completed in **41.51 s** with no errors: **2.41 requests/s** and **301.5 aggregate output tokens/s**. Median / p95 client time to first text was **52 / 83 ms**, and median / p95 end-to-end latency was **1.64 / 1.69 s**. vLLM reported **zero prefix-cache hits**, **3.7 active requests on average** and a **peak of four**, with no waiting requests observed across 191 scrapes. Peak KV-cache occupancy was **4.2%** for these short prompts and capped replies; **93** replies hit the 128-token cap. The RTX 4060 averaged **97.3% utilization**, peaked at **100%**, and used up to **5,433 / 8,188 MiB** of VRAM across 75 samples.

### November 29: one-sequence comparison

Reran the exact same `uv run` command against `vllm-qwen3-4b-batch1`. Logs confirmed `--max-num-seqs 1`, with the same 2,048-token context, 256-token scheduling budget, and 18,432 KV-cache tokens. Client concurrency stayed at four. Both runs handled 100/100 requests, processed 2,518 prompt and 12,517 output tokens, and recorded zero prefix-cache hits.

| Metric | One active sequence | Four active sequences |
|---|---:|---:|
| Wall time | 152.93 s | 41.51 s |
| Aggregate output throughput | 81.8 tokens/s | 301.5 tokens/s |
| Client p95 time to first text | 4.74 s | 83 ms |
| Client p95 end-to-end latency | 6.27 s | 1.69 s |
| Mean server queue time | 4.46 s | 0.02 ms |
| Mean server inter-token latency | 12.06 ms | 12.53 ms |
| Peak waiting requests sampled | 3 | 0 |
| Average GPU utilization | 97.6% | 97.3% |
| Peak VRAM used | 5,413 MiB | 5,433 MiB |

Four active sequences produced **3.69×** the aggregate output throughput in this workload. The latency improvement came mainly from eliminating the queue, not from making any individual sequence decode faster. Similar GPU utilization in the two runs did not imply similar throughput.

### FlashAttention and PagedAttention

FlashAttention and PagedAttention are complementary: **FlashAttention reduces the memory traffic and temporary storage needed to compute attention; PagedAttention reduces waste in the KV cache that persists across inference steps.**

| | FlashAttention | PagedAttention |
|---|---|---|
| Primary goal | Speed up attention by reducing transfers between VRAM and fast on-chip memory. | Reduce KV-cache waste and fragmentation as requests grow and finish. |
| Where it applies | Training and inference. Avoiding the full score matrix is especially useful during prompt processing (*prefill*); compatible kernels also support decoding. | Autoregressive inference. The paged layout stores prompt KV data and the KV data added during generation. |
| How it works | Uses tiling and fused operations in fast on-chip memory (SRAM) without approximating attention. | Maps each sequence's logical blocks to GPU cache blocks, like virtual-memory paging. A sequence can grow without one contiguous allocation. |
| Memory bottleneck | The temporary `N × N` score matrix for self-attention over `N` tokens, which need not be written to VRAM. | Cached keys and values that persist across decoding steps and grow with the number and length of active sequences. The last block can still be partly empty. |

The features work together: paging tells the attention kernel where the KV data is, and FlashAttention computes attention efficiently from that data. Both the one- and four-sequence vLLM runs used **FlashAttention 2** with a paged KV cache: **288 blocks × 64 tokens = 18,432 tokens**. The batching comparison changed the active-sequence limit, not whether paging was enabled.

### Longer replies with one active sequence

Ran the same 100 prompts against `vllm-qwen3-4b-batch1` with a higher output cap: `uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 100 --max-tokens 512`.

**512-token result:** all **100/100** requests completed in **494.05 s (8 min 14 s)** with no errors and zero prefix-cache hits. The model generated **40,587 output tokens** at **82.2 tokens/s**; **58** replies hit the cap. Client median / p95 time to first text was **14.91 / 18.72 s**, and end-to-end latency was **20.37 / 24.92 s**. Server queue time averaged **14.49 s**, with up to three requests waiting and one running. GPU utilization averaged **98.8%** and peaked at **100%**; device-wide VRAM peaked at **6,061 / 8,188 MiB**, and KV-cache occupancy peaked at **2.5%**.

Compared with the one-sequence 128-token run, the 512-token run produced **3.24× as many output tokens** and took **3.23× as long**, with essentially unchanged output throughput (**82.2 vs. 81.8 tokens/s**). Longer replies held the single active slot longer, so the other clients waited longer. The VRAM readings were device-wide and taken across separate server launches; they do not isolate the effect of the output cap.

## 8. Conclusion: baseline for progressive optimization

Use the **one-sequence, 128-token run** from November 29 as the primary reference. It was much faster to repeat than the 512-token run (**2 min 33 s vs. 8 min 14 s**) while measuring essentially the same single-sequence output throughput. Keep the 512-token workload as a separate test for longer replies.

- **Server:** `Qwen/Qwen3-4B-AWQ` (4-bit weights, FP16 activations), Docker image `vllm/vllm:v0.34.0` under WSL2/Docker Desktop, NVIDIA RTX 4060 Laptop GPU (8,188 MiB reported). Flags: `--dtype float16 --max-model-len 2048 --max-num-seqs 1 --max-num-batched-tokens 256 --gpu-memory-utilization 1.0`. Compilation and CUDA graphs were enabled, and FlashAttention 2 used a paged KV cache with **18,432 tokens (2.53 GiB)**.
- **Workload:** 100 unique prompts from `benchmark_prompts.txt`, shuffled with seed `42`, up to **four client requests in flight**, streamed chat replies, thinking disabled, temperature `0`, and at most **128 output tokens** per request. Each request used a unique `cache_salt` to prevent prefix reuse. Four concurrent clients and one active server sequence deliberately create a queue.

```powershell
uv run benchmark_vllm.py --model Qwen/Qwen3-4B-AWQ --concurrency 4 --requests 100 --max-tokens 128 --seed 42
```

| Observed metric | Primary baseline |
|---|---:|
| Requests completed / failed | 100 / 0 |
| Wall time | 152.93 s |
| Request / aggregate output throughput | 0.65 requests/s / 81.8 tokens/s |
| Prompt / output tokens | 2,518 / 12,517 |
| Replies that hit the output cap | 93 / 100 |
| Client time to first text, median / p95 | 4.70 / 4.74 s |
| Client end-to-end latency, median / p95 | 6.23 / 6.27 s |
| Server mean queue / inter-token time | 4.46 s / 12.06 ms |
| Peak waiting requests / KV-cache occupancy | 3 / 1.0% |
| GPU utilization, average / peak | 97.6% / 100% |
| Peak VRAM used, device-wide | 5,413 / 8,188 MiB |
| Prefix-cache hits | 0 / 2,518 queried tokens |

This is a **one-sequence reference, not an unoptimized runtime**. Hold the workload fixed, change one server setting at a time, and repeat runs before comparing. For a compilation or CUDA-graph experiment, use the same workload with an eager-mode control. For prefill, prefix caching, or long replies, establish a separate baseline with a workload that exercises that feature.
