Write the postmortem for stale prices displayed on catalog listing pages. All times are UTC on the same day. Use only this incident record.

- Change log: at 10:12 the listing service started reading price fields from a new serialized cache entry. Product detail pages and the checkout pricing engine still queried their previous sources.
- Detection: at 10:26 an operator comparing six recently updated items found that four listing tiles still showed prior values. This was a convenience sample, not an estimate of the proportion of all items affected. No listing freshness alert existed.
- Read-path notes: listing traces for the four items pointed to entries written before the price update. The log did not retain whether the refresh job skipped those items or whether a subsequent read hit a different cache generation.
- Response: at 10:40 the team reverted the listing read path and invalidated cache entries for the affected catalog partition at 10:43. At 10:53 all six sampled tiles agreed with the current price source. The effect of each action was not measured independently.
- Scope: the review did not reconcile checkout amounts or count shoppers who saw incorrect listing prices. It did not establish a billing discrepancy. The team did not change the source price table, and severity was not recorded.
- Test context: the canary checked rendering of stable prices, not how recently updated prices propagate.
