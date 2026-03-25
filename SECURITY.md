# Security Policy

## Scope

FixFlow handles local repository execution, patch generation, review surfaces, and publication seams. Treat vulnerabilities that affect repository access, credential handling, command execution, or audit integrity as security issues.

## Reporting

Do not report unpatched vulnerabilities in public issues.

Preferred path:

1. Use GitHub private vulnerability reporting for this repository if it is enabled.
2. If it is not enabled yet, contact the maintainers through GitHub first and request a private reporting channel before sharing details.

Include:

- affected version or commit
- impact summary
- reproduction steps
- proof-of-concept details if available

## Response Expectations

This repository is still an MVP. Response times are best-effort, but reports that affect credential boundaries, repository publication, or arbitrary command execution should be treated as high priority.

## Supported Versions

Only the current `main` branch is supported.
