Write the postmortem for a throttling regression on report downloads. All times are UTC on the same day. Use only this incident record.

- Change log: at 12:06 the download service began applying a single limit to a collection of related report endpoints. Report creation used a separate path. No change to report file contents was recorded that day.
- Detection: at 12:19 a download error alert fired, and at 12:23 rate-limited responses reached 8.0% of download requests in a five-minute window. Creation jobs still completed at their usual measured rate. The dashboard did not break down traffic by report size.
- Logs: sampled rate-limited requests included several consecutive downloads from the same interactive session. The log did not preserve whether background callers contributed tokens to the same limit or how many user sessions were affected.
- Recovery: at 12:32 the team restored the previous endpoint limits. The rate-limited share declined by 12:38 and returned to normal by 12:46. No report files were regenerated.
- Scope: downloads sometimes had to be retried. The number of unique failures, completed retry attempts, and impact on automated consumers were not measured. No severity was assigned.
- Test context: the rollout checklist included an isolated download but no test of repeated downloads alongside a background workload.
