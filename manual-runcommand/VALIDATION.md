# Validation record — 3 November 2026

Scope: generic Azure public cloud collector v3.0.0.

Passed locally:

- Python compilation and CLI version/help path.
- Bash launcher and Linux guest payload shell syntax checks.
- 31 Python unittest cases with mocked Azure responses, including a pilot-to-parallel-resume integration scenario and stopped-VM retry guards.
- Named-command recovery after an accepted-but-timed-out submission, no PUT on 404 or ambiguous missing local state, terminal-failure retry guard, saved-result revalidation and missing completion marker reconstruction.
- Scope/payload mismatch rejection, output-directory lock and archive contents.

Not performed: live Azure submission, actual VM-agent execution, real throttling/agent failures, native Windows PowerShell launcher execution or Windows file-lock behaviour. Initial customer pilot remains required. No assertion of drop-in compatibility with the earlier CARR converter; v3 raw output requires explicit mapping.

Inline Managed Run Command output remains bounded; individual oversized sections are rejected as incomplete. Recovery requires retained accessible Azure commands, the original v3 package/payloads, run ID and scope. Deleted Azure output cannot be recreated from nothing.
