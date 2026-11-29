Write the postmortem for higher read latency in one service region. All times are UTC on the same day. Use only this incident record.

- Configuration notes: at 19:02 the router started considering a neighboring region for read-only requests in one test cohort. The write path remained pinned to its original region. The change log does not show individual routing decisions.
- Detection: at 19:15 a latency alert fired for the affected read cohort. Its p95 reached 840 ms at 19:19 compared with a usual 220 ms. The other monitored read cohort did not exceed its own threshold.
- Traces: several slow samples crossed to the neighboring region. The retained spans include upstream duration but not a breakdown of inter-region transit, time waiting for a worker, or query execution. The neighbor's aggregate error rate stayed in range.
- Response: the team restored the previous routing policy at 19:28. Cross-region samples stopped appearing in the trace view by 19:33, and the read p95 returned to its usual range at 19:41. No region was taken offline.
- Impact: some affected reads took longer. The review did not quantify unique users, write latency, or a business impact. Incident severity was not recorded.
- Test context: the prior test used nearby regions at low traffic and did not compare the same request mix under both policies.
