Write the postmortem for delayed updates on a warehouse dispatch board. All times are UTC on the same day. Use only this incident record.

- Change log: at 06:18 the dispatch board was switched to a new event projection for one warehouse. The scanner service continued to accept dispatch scans and store them in its transaction log.
- Detection: at 06:36 a supervisor reported that two completed dispatches were still shown as pending. At 06:42 p95 board update delay was 12 minutes, compared with a usual value below three minutes. The other warehouse did not use the new projection.
- Guardrail review: dispatch scans for the two examples were present in the source log. The projection's event lag rose, but there was no trace separating events waiting for consumption from time spent rebuilding board rows.
- Response: at 06:49 the operator switched the board back to the old projection. The two reported rows showed the expected state by 06:57, and board p95 returned to its usual range at 07:08. No dispatch records were re-entered manually.
- Scope: the board was stale, not shown to have prevented physical dispatch. Neither the total number of stale rows nor an effect on shipment departure was measured. Severity was not recorded.
- Test context: the pre-release test checked simple state transitions but did not replay a peak arrival sequence.
