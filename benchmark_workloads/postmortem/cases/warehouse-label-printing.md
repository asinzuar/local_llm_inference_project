Write the postmortem for delayed packing label prints. All times are UTC on the same day. Use only this incident record.

- Rollout notes: at 17:20 a label template with an additional barcode field was enabled on the packing floor. The template did not apply to the returns desk. The worker and printer counts at the start of the shift were unchanged.
- Detection: at 17:36 a floor lead saw packing jobs waiting for labels. At 17:42 p95 time from label request to print acknowledgment reached 26 seconds versus a usual seven seconds. Returns desk acknowledgment time stayed in its monitored range.
- Job sample: several delayed packing jobs generated the barcode field more than once. The logs do not separate rendering, device waiting time, and acknowledgment delay. No printer hardware error-reporting spike was observed.
- Response: the operator restored the prior template at 17:49. Acknowledgments improved by 17:54 and returned to the usual range at 18:03. No printers were restarted and no queued jobs were deleted.
- Scope: label printing was slower for some packing jobs. A count of affected shipments, missed pickups, and duplicate printouts was not established. No severity was recorded.
- Test context: the test rendered a sample label but did not time a sustained queue under normal floor activity.
