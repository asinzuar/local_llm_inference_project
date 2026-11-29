Write the postmortem for delayed transcripts in an internal accessibility review queue. All times are UTC on the same day. Use only this incident record.

- Workload log: at 09:30 the team imported 260 archived clips for review in addition to the ordinary daily queue. New clip uploads and playback were still available. There was no deployment to the transcript workers that morning.
- Detection: a reviewer reported missing transcripts at 10:08. At 10:17 the oldest waiting clip was 34 minutes old, up from about eight minutes before the import. The metric includes both archived and newly uploaded clips and does not give per-user delay.
- Worker notes: archived clips were longer on average in a small sample. The worker dashboard shows total processing minutes but does not separate audio decoding from transcription time. Incoming clip duration was not tracked by the alert.
- Response: at 10:26 the operator paused admission of the remaining archived clips while allowing active work to finish. At 10:43 the oldest newly uploaded clip was nine minutes old. The archived queue still contained work at the 10:55 review.
- Scope: transcript availability was delayed, not shown to be lost. No transcript accuracy review or full count of delayed viewers was performed. Severity was not recorded.
- Follow-up context: the import plan limited clip count, but did not use total audio duration or reserve capacity for regular traffic.
