Write the postmortem for delayed cleanup jobs after a worker rollout. All times are UTC on the same day. Use only this incident record.

- Deployment log: at 22:04 the cleanup worker rolled out a new shutdown drain policy. The queue processes short-lived preview files. Account deletion and other user records were not processed by this queue.
- Detection: by 22:17 the oldest queued task was 26 minutes old, and a queue-age alert fired at 22:20. Completed jobs per minute fell in the same interval. The dashboard did not measure preview-file availability from the user side.
- Worker logs: several workers reported waiting for active tasks before accepting new work. Logs do not distinguish normal drain behavior from workers entering drain repeatedly. The deployment log identifies one rollout but does not list per-worker state changes.
- Mitigation: the on-call engineer restored the previous drain policy at 22:29. Completed jobs per minute recovered by 22:37, and oldest task age returned to normal at 22:55. No job records were removed by hand.
- Scope: cleanup was delayed. Extra storage consumed and any user-visible effect were not measured. Nothing in the record establishes deletion of user data. Severity was not recorded.
- Test context: the prior shutdown test covered a single in-flight task, not a rollout with a continuously replenished queue.
