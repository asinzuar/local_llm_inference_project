# AGENTS.md — HPC Capstone: High-Performance LLM Inference and Serving

## Project and source documents

This capstone studies how batching, quantization, and memory management affect the latency, throughput, and concurrent-user performance of an open-weight LLM. Start with the Windows laptop and its NVIDIA RTX 4060 Laptop GPU (8 GB VRAM). Treat cloud hardware as an option to justify, not a default.

- [README.md](README.md) defines the project scope and planned investigation.
- [local_llm_journal.md](local_llm_journal.md) records the initial exploration, including failed attempts, measured results, and untested ideas. Preserve it as a separate source and cite relevant entries in the work report.
- [HPC Capstone Project – Submission & Evaluation Guidelines.md](<HPC Capstone Project – Submission & Evaluation Guidelines.md>) defines the deliverables and recommended report structure. The live presentation and viva are 60% of the grade; the report and code are 40%. Prioritize defensible analysis over headline numbers.

## Follow the README plan, one step at a time

- The next milestone is to carry out the [README plan](README.md#plan) step by step and document the work as it happens in a chronological `work_report.md`.
- Use one section per README plan item, in the same order, starting with hardware selection. Within each section, add dated entries in chronological order. Record decisions and why they were made, experiments and results, interpretations, and open questions. When earlier exploration informs a step, cite the journal and keep its original dates clear.
- Maintain the final report in [project_report.tex](project_report.tex) and build it using the [README instructions](README.md#build-the-project-report). Use the work report, journal, and benchmark evidence to tell a coherent story in the course's recommended structure: **Project Objective**, **Starting Point / Baseline**, **Hardware Specifications**, **Approaches Attempted**, **Performance Analysis**, **Results and Observations**, and **Conclusion**. Put ongoing experiment notes in the work report.
- Do only the agreed step. Explain what question it answers and why it comes next. Summarize what was learned, what is uncertain, and the next suggested step; stop for review rather than starting the next phase.
- Assume Rahul is here to learn. Define unfamiliar terms on first use, explain tradeoffs in plain language, and connect metrics and calculations to what the GPU and serving engine are doing. Capture the reasoning behind choices so Rahul can explain it in the viva.

## Starting point and comparison rules

- Use the November 29, 2026 one-active-sequence, 128-output-token run as the **observed reference**. See [journal §8](local_llm_journal.md#8-conclusion-baseline-for-progressive-optimization) for the exact server flags, client command, and results. It used `Qwen/Qwen3-4B-AWQ` on vLLM under WSL2/Docker Desktop, with 100 shuffled prompts (seed 42), up to four client requests in flight, and no prefix-cache hits.
- Keep client concurrency distinct from the server scheduler's active-sequence limit: four clients and one active sequence deliberately create a queue. This is not an unoptimized runtime: compilation, CUDA graphs, FlashAttention 2, and a paged KV cache were already in use. The prior four-sequence run changed the active-sequence limit; it did not test paging on versus off.
- Before a formal comparison, state the hypothesis, control, single change, and metrics. Keep the model, workload, generation settings, and environment fixed where possible; record any differences. Document warmup and cache policy, repeat comparable runs, and report variability. Mark one-off observations as such. Verify that compared runs processed comparable token counts; report output-cap hits and failures.
- Record what each metric actually measures. Separate client time to first nonempty streamed text and end-to-end latency from server queue, prefill, and decode timing. Report latency percentiles, requests/s, aggregate output tokens/s, and per-sequence timing as appropriate. Label approximate histogram percentiles and device-wide GPU samples; high GPU utilization alone does not explain throughput.
- Use a workload that exercises the feature being studied. The short, capped reference is not a stand-in for long-prompt prefill, prefix reuse, long replies, or structured extraction. Establish a separate control when the workload changes. When comparing chatbot and batch extraction, evaluate latency for chat and include output validity or extraction correctness alongside throughput for extraction.
- For memory budgeting, distinguish checkpoint size from runtime weights, KV cache, activations, and runtime overhead; show units and assumptions and compare estimates with observed allocations. For roofline analysis, compare prefill (prompt processing) and decode (token generation) across batch sizes; state the compute and bandwidth assumptions and distinguish theoretical ceilings from measurements.

## Evidence and project code

- Keep measured observations, derived estimates, interpretations, and proposed tests distinct. Document failed or inconclusive runs and confounding factors. Cite the journal, logs, benchmark outputs, model specifications, or engine docs behind claims.
- For new runs, keep the exact commands, dated results, model/checkpoint and software versions, server flags, and workload settings needed to reproduce them. Preserve raw outputs where available. Label PowerShell and WSL/Bash commands explicitly; never include credentials.
- Keep Python code in this repository. Reuse [benchmark_vllm.py](benchmark_vllm.py) and [benchmark_prompts.txt](benchmark_workloads/short_chats/benchmark_prompts.txt) when they fit the question. Follow the existing `uv` and Python 3.14 setup; prefer small changes and explain any new dependencies. Smoke-test benchmark changes before committing to full measured runs.
- Do not launch long benchmarks, download large checkpoints, switch serving configurations, or provision cloud resources unless that is part of the agreed step.
