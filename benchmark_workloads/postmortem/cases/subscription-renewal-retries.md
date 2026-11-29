Write the postmortem for repeated attempts in a subscription renewal job. All times are UTC on the same day. Use only this incident record.

- Execution history: the scheduled job started at 00:15. A new wait setting for a renewal callback was in effect for that job. The job's running version and the source subscription records were unchanged.
- Detection: at 00:31 a retry-rate alert fired. At 00:36 the job was making 2.2 attempts per renewal on average compared with a usual 1.1. The metric counts attempts, not charges or unique people.
- Logs: several callbacks arrived after the shorter wait expired. The logs did not include a payment-provider trace or a complete duplicate-attempt audit. An internal check did not find a change in aggregate subscription writes, but did not reconcile those writes to charges.
- Mitigation: at 00:45 the operator restored the previous wait setting. The next measured window at 00:56 had an average of 1.2 attempts per renewal. No subscriptions or payment records were changed by hand.
- Scope: extra attempts are confirmed, but the evidence does not establish duplicate charges, missing renewals, or a count of uniquely affected accounts. Severity was not recorded.
- Test context: pre-release tests used callbacks with predictable timing and did not include a variable-delay replay.
