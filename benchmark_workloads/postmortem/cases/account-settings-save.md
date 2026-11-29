Write the postmortem for failed saves on the account settings page. All times are UTC on the same day. Use only this incident record.

- Release log: at 11:05 the browser settings page began using a new profile serializer. The mobile app continued using the existing serializer. The rollout dashboard shows the change was enabled for browser traffic, not that every browser received it immediately.
- Alerts: at 11:11 the browser save success rate fell from its usual 99.8% to 91.4% in one five-minute window. Mobile saves stayed in their usual range. Settings reads were not covered by the alert.
- Request samples: rejected browser saves contained an empty locale field where the API expected the field to be absent. The sample covers rejected requests only; it does not establish what proportion of profiles include an empty locale or whether all rejects had the same cause.
- Operator log: at 11:21 the team switched the browser back to the previous serializer. Save success returned to its usual range by 11:27. The team did not edit stored profile records.
- Support review: users reported seeing a save error; there is no verified count of lost edits or users who retried. The review did not inspect whether any failed request partially updated a record. Severity was not recorded.
- Test coverage: pre-release checks saved profiles with filled locale values. The team has not replayed the same request population through both serializers.
