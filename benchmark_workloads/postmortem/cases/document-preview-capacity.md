Write the postmortem for a slowdown in the document preview service. All times are UTC on the same day. Use only this incident record.

- Change log: at 13:10 the preview service enabled a higher-resolution renderer for large slide decks. Ordinary text documents continued on the previous renderer. The request analytics did not record how many jobs switched renderer immediately.
- Alert: at 13:24 p95 time to a first preview for slide decks reached 38 seconds, compared with a usual 11 seconds. A recording at 13:26 showed the render queue growing. Text-document preview timing stayed in range during the monitored interval.
- Worker observations: sampled large-deck jobs reported more rendering time after file fetch. Workers occasionally hit their memory warning level, but no per-job memory breakdown was retained. The data does not distinguish resolution cost from differences in deck complexity.
- Operator notes: the team routed slide decks back to the prior renderer at 13:34. The queue began shrinking at 13:39, and preview p95 returned to its usual range by 13:52. No original documents were edited.
- Impact: users could still request previews, but some took longer. The record does not include abandonment rates or a full count of affected jobs. No severity was recorded.
- Follow-up context: the canary used a few small template decks and had no concurrent large-deck replay.
