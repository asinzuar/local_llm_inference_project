Write the postmortem for delayed event processing in the activity timeline. All times are UTC on the same day. Use only this incident record.

- Deployment record: at 04:08 one consumer group began using a new commit interval. Other consumers of the same event stream were not changed. No partition count change was recorded that morning.
- Metrics: at 04:22 a lag alert fired; the largest partition was 17,500 messages behind at 04:27 versus fewer than 2,000 in the interval before deployment. The lag metric measures offset distance, not how many unique timeline users saw delays.
- Logs: sampled partitions showed longer pauses between increases in the committed offset, but the logs do not distinguish time spent handling messages from time spent committing offsets. Incoming stream volume remained in its previous range on the aggregate dashboard.
- Response: the team restored the old interval at 04:34. Reported lag began falling by 04:40 and returned below 2,000 on the largest partition at 04:52. The team did not reset offsets or purge messages.
- Impact: some activity entries appeared late. No per-user delay measurement or full reconciliation of timeline entries was done. Other stream consumers were monitored only for lag, and severity was not recorded.
- Follow-up context: previous tests checked ordering and commits at low traffic but not a long replay with skewed partitions.
