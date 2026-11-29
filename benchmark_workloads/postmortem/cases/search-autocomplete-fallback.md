Write the postmortem for slow autocomplete suggestions after a fallback change. All times are UTC on the same day. Use only this incident record.

- Release notes: at 11:02 the search team rolled out an extra fallback lookup for low-confidence autocomplete suggestions. Search results after submission continued to use their existing pipeline.
- Detection: at 11:18 autocomplete p95 time increased to 780 ms from its usual 160 ms, and a latency alert fired. Search-result timing remained in its usual range for the monitored interval. The alert does not identify the first slow keystroke.
- Trace sample: several slower suggestions used both suggestion sources in sequence. The traces do not record why the primary confidence was low or whether the second source was unusually slow at that moment. Overall dependency availability stayed in range.
- Operator log: the team disabled the additional fallback at 11:27. Autocomplete p95 fell by 11:33 and was back in range at 11:40. The team did not clear suggestion history or modify the search index.
- Scope: suggestions could take longer to display. The review did not count abandoned searches or test the relevance of suggestions after the rollback. No severity was recorded.
- Follow-up context: the release test checked whether the fallback returned a value, not latency for sequences of several keystrokes under load.
