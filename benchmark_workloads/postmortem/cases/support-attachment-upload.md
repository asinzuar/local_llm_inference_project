Write the postmortem for intermittent support attachment upload failures. All times are UTC on the same day. Use only this incident record.

- Release log: at 07:12 a new upload assembly path was enabled for large attachments submitted through the support portal. Adding text to a support ticket still went through a separate endpoint.
- Detection: at 07:28 the large-attachment failure share passed the alert threshold. At 07:33 it was 7.6% of large uploads in one monitoring window. The record contains no matching count of unique tickets or people.
- Traces: several failed uploads reached the assembly step with an expected piece unavailable. It is not known whether the piece was never recorded, arrived late, or was read from an older listing. Ticket text submissions showed no monitored error spike.
- Operator notes: at 07:45 the team routed large files to the previous path. The failure share began falling by 07:51 and returned to its previous range at 08:03. No stored attachments were deleted.
- Scope: some large upload attempts failed. The review did not determine whether users retried, whether partial files consumed more storage, or whether an affected attachment was eventually submitted. Severity was not recorded.
- Test context: the release test covered uninterrupted uploads; it did not replay variable arrival order for the upload pieces.
