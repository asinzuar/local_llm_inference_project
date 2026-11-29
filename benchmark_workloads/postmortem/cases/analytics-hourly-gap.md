Write the postmortem for a missing hour in the analytics dashboard. All times are UTC on the same day. Use only this incident record.

- Dashboard schedule: the 07:00 aggregation should be visible by 07:15. The aggregate for 06:00 was available. Raw event ingestion and the aggregate export use separate jobs.
- Status history: at 07:15 the dashboard showed an empty 07:00 cell. An analyst filed a report at 07:23. The event-ingestion dashboard showed its usual incoming volume, but nobody reconciled raw events against exported rows during the incident.
- Scheduler log: the 07:00 aggregation ran and produced an output file. A publisher log at 07:12 recorded that the output key did not match the dashboard's expected partition. The log did not show whether the mismatch came from key construction or job input.
- Operator log: at 07:34 the team published the existing file under the expected key. The dashboard displayed a number at 07:38, and a spot check of seven sampled accounts matched the raw query at 07:44. No aggregation rerun was recorded.
- Scope: the gap is known for the hourly dashboard only. It is unknown whether downstream snapshots copied the empty cell before the correction. The incident severity was not recorded.
- Follow-up context: the publisher health check measured successful writes, not whether the dashboard could read the resulting key. No test compared scheduled and manual publication for the same hour.
