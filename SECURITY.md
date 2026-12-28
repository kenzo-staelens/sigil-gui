# Security Policy

## Supported Versions

This project is not actively maintained, so no security updates are guaranteed. Reports are welcome but may go unanswered.

## Reporting a Vulnerability

Please do not report security vulnerabilities in public issues or discussions.

Report them privately through GitHub's private vulnerability reporting: open the repository's **Security** tab and
choose **Report a vulnerability**.

Include the affected version or commit, the steps to reproduce, and the impact. If you have a patch, feel free to
include it, but keep the initial report brief.

## Known Security Considerations

- **Web script source runs remote code by design.** A sigil exported with *For web* runs its scripts unsandboxed, as
  downloaded from the server. Only run sigils from servers you trust. This is documented behaviour, not a vulnerability.
- **Change the placeholder admin password.** `sigil-ui.toml` ships with an `auth` value for the first admin account.
  Change it before the server is reachable from anywhere other than your own machine, and remove the line once the
  admin exists. Change the `host` setting from `127.0.0.1` only together with `accounts = true`.

Thank you for helping keep this project safe.
