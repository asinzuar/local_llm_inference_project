Write the postmortem for timeouts on the customer-order lookup endpoint. All times are UTC on the same day. Use only this incident record.

- Configuration log: at 16:04 the gateway began reusing connections through a new upstream pool for lookup calls. Writes continued to use a separate pool. No application deployment was recorded in the incident window.
- Alert: at 16:10 the lookup timeout share crossed the alert threshold; it peaked at 6.1% of lookup requests in one five-minute bucket. The order-write error rate stayed in its normal range. Traffic was not tagged with upstream connection age.
- Gateway traces: several timed-out lookup calls waited before any upstream response byte arrived. The trace sample could not show whether the delay was in pool acquisition, upstream work, or a network path. The upstream service's aggregate CPU did not spike.
- Operator notes: the team returned lookup traffic to the old pool at 16:19. The timeout share fell by 16:24 and was back in its usual range at 16:32. No gateway process was restarted.
- Impact: the lookup endpoint was unreliable for some calls; downstream retries and unique affected users were not counted. The available write metric does not establish the health of unrelated endpoints. Severity was not recorded.
- Test context: the prior load test used fresh connections rather than a mixture of connection ages. No replay comparing both pools has been run.
