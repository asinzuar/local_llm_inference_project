Write the postmortem for slow PDF exports of billing reports. All times are UTC on the same day. Use only this incident record.

- Release history: at 20:07 the service enabled a new template that adds footer images to billing PDFs. JSON downloads did not use the template renderer. There was no renderer worker-count change during the incident window.
- Detection: at 20:28 median PDF job time was 46 seconds versus a usual 18 seconds, and an operator received complaints at 20:33. The metric starts when a job is accepted and does not attribute delay to a stage. JSON download time did not noticeably change.
- Traces: several sampled PDF jobs made repeated requests for the same footer image. The asset service recorded a rise in requests but did not retain a per-job lookup hit rate. The trace sample did not measure time spent in font layout independently.
- Operator log: the team selected the old template at 20:41. Accepted-to-completed median time returned to its previous range by 20:56. Jobs already queued were not canceled or restarted.
- Scope: billing PDFs were slower. The review did not count how many users abandoned downloads or determine whether any existing jobs remained slow after mitigation. Severity was not recorded.
- Test context: pre-release checks verified the look of a PDF generated once and did not exercise a concurrent export workload.
