Write the postmortem for a scheduled snapshot backup that exceeded its window. All times are UTC on the same day. Use only this incident record.

- Schedule: the job started at 02:00 and normally finishes by 02:50. The data snapshot was present at the start. No changes to the backup worker image were recorded in the preceding day.
- Detection: at 02:50 the backup still showed as in progress. A duty engineer noticed the missing completion marker at 03:02. The peak pending archive count reached 140; it usually stays below 40. Customer-facing service timing was not part of the job dashboard.
- Logs: at 02:31 the archive destination began returning retry responses for some writes. Logs preserve retry counts but no per-attempt latency or destination quota reading. More input files than usual were discovered, but the snapshot's total data size was not recorded.
- Recovery: at 03:14 the operator lowered the number of parallel writes. Retries slowed by 03:20, and the backup completed at 03:54. A sample restore of two archives passed at 04:08; a full restore was not attempted.
- Scope: the backup finished late. The record does not establish data loss, a complete restoration guarantee, or a customer impact. Severity was not recorded.
- Test context: monitoring reports start and completion times but has no alert for a job still running after the window.
