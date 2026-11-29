Write the postmortem for delayed propagation of recipient preference changes. All times are UTC on the same day. Use only this incident record.

- Change log: at 15:03 the preferences service introduced a larger event batch for its downstream readers. The account page still wrote edits to the same source database. Deployment completion time was not retained separately from the logged start.
- Detection: at 15:24 a support worker observed that a test account displayed the new preference on its profile but the downstream reader still showed its prior revision. At 15:32 p95 propagation time for monitored events was 16 minutes, versus a usual three minutes.
- Data review: the observed events were present in the source log. The reader recorded older batch watermarks but did not log why the watermark stalled. The team did not check whether affected events were all on the same partition.
- Response: at 15:41 the team restored the smaller batch setting. The reader moved past the old watermark at 15:47, and the monitored p95 returned to its usual range by 16:02. The team did not edit saved preferences.
- Scope: some downstream preference revisions were delayed. There was no reconciliation of recipient outcomes and no count of users affected. The incident severity was not recorded.
- Test context: the canary checked whether events arrived, but not the elapsed time from source write to downstream visibility.
