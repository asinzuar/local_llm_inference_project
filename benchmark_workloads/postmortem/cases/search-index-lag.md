Write the postmortem for missing new listings in search results. All times are UTC on the same day. Use only this incident record.

- Workload log: at 08:00 an ordinary partner import began. By 08:18 the search indexing queue had received 41,000 change records, versus about 12,000 by the same point in a recent ordinary import. The source catalog remained writable.
- Detection: at 08:24 a freshness alert fired. At 08:29 the oldest unindexed change was 19 minutes old. Existing searchable listings were still returned in the spot checks; there was no comprehensive search correctness audit.
- Diagnostic sample: indexing workers were spending more elapsed time waiting for a flush to finish for several batches. The logs did not separate index writes from processing of the incoming records, and there was no comparable replay of the same input.
- Response: at 08:36 the team paused admission of the remaining partner changes and let ordinary changes continue. The oldest unindexed age dropped by 08:44 and returned to its usual range by 09:02. The paused import was not resumed during the reviewed interval.
- Scope: newly added or updated listings could appear late in search. The review did not count affected queries or assert that the full partner import was complete. No severity was recorded.
- Test context: the freshness alert was useful, but did not report the change source or the age by queue partition.
