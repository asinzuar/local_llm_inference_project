Write the postmortem for outdated recommendation lists in a test storefront. All times are UTC on the same day. Use only this incident record.

- Job history: a scheduled ranking run completed at 05:10 using the new daily input snapshot. No scoring service deployment occurred that morning. The new rankings were stored as a distinct version and were not manually edited.
- Detection: at 05:26 a reviewer saw the previous version on three selected category pages. A metadata query at 05:31 showed that eight of 12 sampled category keys still pointed to the old version. The sample is not a traffic-weighted estimate.
- Publisher logs: a switch operation reported success at 05:12 for the start of a category list. Logs did not include a count of keys switched and do not establish whether later keys were skipped or later overwritten.
- Response: at 05:43 the operator reran just the version-pointer publication for the new rankings. All 12 sampled keys pointed to the intended version by 05:51. The ranking job itself was not rerun.
- Impact: stale test-storefront listings were observed. No conversion effect, user count, or ranking-quality change was measured. The review did not inspect every category. Severity was not recorded.
- Follow-up context: the release test verified that a version could be published, but checked the final pointer for only one category.
