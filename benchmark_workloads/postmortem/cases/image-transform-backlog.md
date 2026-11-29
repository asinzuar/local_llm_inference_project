Write the postmortem for a backlog in the listing image transformation queue. All times are UTC on the same day. Use only this incident record.

- Rollout notes: at 18:02 an additional output variant was enabled for newly uploaded listing images. The service still served older variants of existing images. No worker-count change was recorded before the alert.
- Queue dashboard: an alert fired at 18:16. At 18:21 the oldest queued upload was 13 minutes old, and pending transformations had grown from 800 shortly before rollout to 4,600. Those counters do not count distinct listings or failed uploads.
- Workers: sampled jobs produced the existing variants before beginning the additional variant. Worker processing time increased, but only total job duration was retained. The storage service showed no increase in aggregate errors, not a latency breakdown for the extra writes.
- Recovery log: the team disabled the extra variant at 18:28; the queue stopped growing by 18:32. The oldest job age returned to its usual range at 18:57. No uploads were discarded and no retries were manually replayed.
- Scope: image derivatives were delayed. The review did not determine how often a buyer saw a missing image or whether every requested extra variant had already been generated. Incident severity was not recorded.
- Test context: the pre-release check validated correctness of one transformed image, not sustained queue drain under concurrent uploads.
