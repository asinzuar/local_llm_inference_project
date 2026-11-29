Write the postmortem for stale feature configuration in a preview environment. All times are UTC on the same day. Use only this incident record.

- Change log: at 06:45 the preview environment moved to a new flag fetch schedule. The production configuration fetcher was not included. No feature flag values were deliberately edited until a preview-only test at 07:00.
- Detection: at 07:11 a reviewer found that the test change had not appeared on three preview instances. At 07:18 the oldest applied configuration timestamp was 22 minutes behind the flag service. The instances were sampled, not an inventory of all preview instances.
- Fetch logs: the sampled instances reported successful fetch responses with an older revision identifier. The logs do not distinguish a stale intermediary response from a requested older revision. The flag service's write log shows the intended revision existed by 07:00.
- Operator notes: the team restored the prior fetch schedule at 07:25 and restarted the preview fetch workers at 07:30. The three observed instances showed the intended revision at 07:39. The two mitigations were not isolated.
- Scope: preview rollout checks were delayed; production was not part of the rollout. The review did not verify all preview instances or measure a downstream release delay. No severity was recorded.
- Test context: the health check checked fetch success but not monotonic revision age.
