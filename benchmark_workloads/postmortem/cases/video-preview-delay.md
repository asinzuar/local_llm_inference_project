Write the postmortem for delayed preview clips in a video catalog. All times are UTC on the same day. Use only this incident record.

- Change notes: at 13:02 preview generation began fetching a new metadata field before selecting a clip. Full video playback did not call this preview job. No queue worker deployment was recorded at the same time.
- Detection: at 13:19 the preview freshness alert fired. At 13:22 p95 time from video publication to preview availability was 17 minutes versus a usual six minutes. Publication time itself remained in its monitored range.
- Job log sample: several late jobs retried a metadata read before beginning preview generation. The logs did not record whether the metadata writer was slow, whether readers held a stale revision, or how long clip generation took after metadata was ready.
- Response: at 13:34 the operator restored the original field selection policy. Job age began declining at 13:41 and p95 returned to its usual range at 13:58. No source videos were republished.
- Scope: some previews were late; no full playback outages or losses of original videos were established. There was no complete reconciliation of preview availability for all videos. Severity was not recorded.
- Test context: the prior checks used videos whose metadata was already available and did not compare the policy during fresh publication.
