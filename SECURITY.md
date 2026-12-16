# Reporting a security issue

Keep suspected vulnerabilities and sensitive data out of public issues, discussions and pull requests.

Use **Security → Report a vulnerability** on this repository when private reporting is available. If the option is unavailable, ask a maintainer to enable private reporting in a public issue containing only the request for a private channel. Wait for a private channel before sending technical details.

Include affected versions, the smallest safe reproduction, expected and observed behavior, impact and any mitigation you have tested. Remove credentials, cookies, account identifiers, private assets, game files, local paths and unrelated logs. Use a disposable project.

## Trust boundaries

The extension listens on the local loopback interface. Use it on a trusted machine, keep the endpoint local and disconnect when finished. Other processes on the computer may access the listener. Import only projects and geometry you trust.

Playback recipients control presentation. Data placed in ReplicatedStorage is visible to game clients. Keep authorization, placement decisions and gameplay changes on the server. The default trigger rejects client requests. Validate server-owned state before enabling them.
