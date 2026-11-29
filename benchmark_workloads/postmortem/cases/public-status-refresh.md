Write the postmortem for a stale banner on the public status page. All times are UTC on the same day. Use only this incident record.

- Configuration log: at 14:11 the edge configuration began caching banner fragments separately from the rest of the status page. The underlying status API retained its direct-read behavior.
- Detection notes: at 14:29 an operator posted a new banner in the status editor. At 14:38 an operator in a second region still saw the old banner. Three of five manually checked regions showed the old text; the sample was not intended as a fleet-wide estimate.
- Diagnostics: direct API reads showed the new banner. Response headers from the three regions showed cache hits on the banner fragment, but the logs did not retain whether those edges received the invalidation message.
- Recovery: the team restored the previous edge policy at 14:48 and issued a targeted purge at 14:51. By 14:58 all five sampled regions displayed the new text. The individual effects of rollback and purge were not measured separately.
- Scope: the banner was stale in the observed regions. The review did not count viewers of the original banner or determine whether it delayed another team's response. It did not identify a fault in the status editor itself. Severity was not recorded.
- Test coverage: the canary checked successful page loads, not freshness of content independently cached at the edge.
