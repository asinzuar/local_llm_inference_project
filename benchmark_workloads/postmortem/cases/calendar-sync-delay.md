Write the postmortem for delayed calendar updates in the desktop client. All times are UTC on the same day. Use only this incident record.

- Rollout notes: at 08:32 a subset of desktop clients began batching calendar-change fetches. Web clients still used the old fetch path. The desktop population under the new path was not tagged in the user analytics export.
- Detection: at 08:49 the freshness alert fired. At 08:52, desktop p95 time from a server-side update to local visibility was 9.4 minutes, compared with a usual value below two minutes. Web freshness stayed in its monitored range.
- Client diagnostics: sampled slow sessions reported waiting for another fetch batch after waking the client. The debug log did not record the actual wait timer, whether a network request had already started, or whether all affected sessions had recently resumed.
- Response: at 09:03 the team disabled batching for the desktop cohort. The freshness metric fell by 09:11 and returned to its usual range at 09:19. No calendars were rebuilt.
- Impact assessment: updates showed up late. The review could not confirm how many events were missed by attendees or whether a local cache temporarily showed duplicate entries. Severity was not recorded.
- Test context: the rollout checklist tested normal editing but not sleep and resume. No matching A/B replay has been recorded.
