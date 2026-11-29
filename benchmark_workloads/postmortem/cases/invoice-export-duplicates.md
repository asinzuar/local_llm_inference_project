Write the postmortem for duplicate invoice rows in a nightly export. All times are UTC on the same day. Use only this incident record.

- Run history: the invoice export started at 01:00 with its ordinary schedule and unchanged configuration. At 01:14 the publisher logged a retry after losing a response from a storage write.
- Validation: an operator flagged duplicates at 01:38 after finding 37 repeated invoice identifiers in a 500-row sample from the output file. The sample was not taken at random. The source ledger dashboard did not show an increase in the number of recorded invoices.
- Logs: the publisher attempted the same output partition twice under different attempt identifiers. The logs do not show whether the retry appended rows directly or whether the final merge combined both attempts. The file remained internal and there is no evidence invoices were issued twice.
- Response: the team paused delivery of the file at 01:43 and rebuilt the export in staging at 02:06. A uniqueness check over the rebuilt file passed at 02:18, and that file was released at 02:22. No ledger rows were edited.
- Scope: the number of repeated rows in the first file and whether any internal consumer read it were not reconciled. Severity was not recorded.
- Test context: existing retry tests use a write that fails before persisting, not a write that succeeds but returns no response.
