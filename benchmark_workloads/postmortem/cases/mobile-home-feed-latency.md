Write the postmortem for slow loading of the mobile home feed. All times are UTC on the same day. Use only this incident record.

- Rollout note: at 17:08 the mobile feed added a second metadata request to one card type. The web feed did not change. The rollout log does not identify exactly which individual mobile requests carried that card type.
- Performance alert: at 17:21 p95 time to display the first feed screen exceeded the alert threshold. It peaked at 3.7 seconds compared with a usual 1.1 seconds. The mobile app's overall error rate stayed in its normal range.
- Trace sample: slow sessions often had a metadata request on the render path, but the trace did not show whether the extra request or waiting for a worker was the largest contributor. There was no breakdown by network class.
- Response: at 17:35 the team disabled the metadata addition. p95 moved toward normal by 17:43 and was back in range at 17:54. The team did not release a new mobile binary.
- Impact: some users waited longer for the first screen. Abandonment, subsequent scroll latency, and the number of unique affected users were not measured. Severity was not assigned in the record.
- Test context: the rollout check used warmed metadata in a single-session test; no same-population replay was run with the feature off.
