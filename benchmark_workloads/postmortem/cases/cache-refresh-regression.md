Write the postmortem for delayed refreshes of public availability cards. All times are UTC on the same day. Use only this incident record.

- Configuration history: at 12:00 the refresh job began applying a new jitter setting to stagger requests. The configured target freshness remained five minutes. The primary inventory database did not change configuration in the same window.
- Dashboard: at 12:17 p95 card age was 14 minutes for the storefront cache; it was normally under four minutes. A freshness alert fired at 12:19. Direct inventory reads still returned current values for the five items checked.
- Refresh logs: sampled cards whose refresh was overdue had tasks scheduled later than expected. The logs do not preserve the jitter value assigned to individual tasks. Queue worker utilization was below its usual alert threshold but was reported only as a fleet average.
- Operator notes: the team restored the previous stagger setting at 12:28 and triggered refresh for the overdue partition at 12:31. Card p95 age fell below five minutes at 12:39. The two actions were not tested separately.
- Impact: shoppers may have seen outdated availability; neither cart outcomes nor the total number of stale card views was measured. Severity was not recorded.
- Follow-up context: the deployment check verified job completion but did not measure each card's age. No capacity test compared the settings with the same task distribution.
