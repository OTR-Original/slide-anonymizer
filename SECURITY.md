# Security Policy

## Reporting a Vulnerability

Slide Anonymizer is designed to remove protected health information (PHI) — label and
macro images plus embedded metadata — from whole-slide image files (SVS, NDPI, etc.).
Because a defect can result in PHI being retained in a file that appears anonymized,
security and correctness issues are taken seriously.

**Please do not open a public GitHub issue for security-sensitive reports.**

Instead, report privately using one of the following:

- **GitHub private advisory** (preferred): go to the repository's **Security** tab →
  **Report a vulnerability**. This creates a private draft advisory only you and the
  maintainers can see.
- **Email**: pincers_jugs.1u@icloud.com

Please include, where possible:

- The version or commit hash you are running
- Operating system and platform (Windows CLI/GUI, macOS app, etc.)
- The file format involved (SVS, NDPI, Leica SCN, etc.) and, if relevant, a
  **synthetic or already-de-identified** sample that reproduces the issue
  — **never send files containing real PHI**
- Steps to reproduce and what you observed vs. expected

## What to Expect

- Acknowledgement of your report within a reasonable time frame.
- An assessment of the issue and, if confirmed, a plan and timeline for a fix.
- Credit for the report if you would like it, once a fix is released.

## Supported Versions

Security fixes are applied to the latest released version. Older versions are not
maintained; please update to the current release before reporting.

| Version | Supported |
| ------- | --------- |
| Latest  | ✅        |
| Older   | ❌        |

## Scope and Important Limitations

Slide Anonymizer performs **best-effort** de-identification. It is **not** a certified
or validated compliance tool, and using it does not by itself satisfy HIPAA, GDPR, or
any other regulatory requirement.

- **Verify every output.** Users are responsible for confirming that anonymized files
  contain no residual PHI before sharing, publishing, or transferring them.
- PHI can live in places the tool may not cover for every scanner or file variant —
  vendor-specific metadata fields, non-standard tags, or pixel-burned annotations
  within the tissue image itself.
- The maintainers provide no warranty and assume no liability for PHI disclosure.
  Responsibility for compliant handling of patient data rests with the user and their
  institution.

Reports that a specific format or scanner leaves PHI behind are exactly the kind of
issue this policy exists for — please report them privately as described above.
