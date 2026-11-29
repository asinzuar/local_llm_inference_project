Write the postmortem for late delivery of outbound shipment-status webhooks. All times are UTC on the same day. Use only this incident record.

- Change log: at 16:05 webhook workers began using a revised retry schedule for one partner group. Shipment records continued updating in the source service. Other partner groups retained their existing schedule.
- Alert: at 16:23 the oldest pending delivery for the changed group exceeded the alert threshold; it reached 24 minutes at 16:29. The metric is an age for the oldest job, not a measure of delay for all deliveries.
- Worker observations: logs showed retries scheduled farther apart for some jobs after a failed attempt, but no partner-side timing breakdown was available. The observable successful response rate combines both first attempts and retries.
- Response: at 16:39 the operator restored the previous schedule for new decisions. The pending-delivery age began declining by 16:47 and returned to its usual range by 17:09. No shipment records were edited and no jobs were manually replayed.
- Scope: partner event delivery was delayed. The review had no complete receipt reconciliation and could not establish whether every delayed event arrived or how many shipments were affected. Severity was not recorded.
- Test context: the rollout verified that one retry was scheduled, not how repeated failures behave under a representative partner load.
