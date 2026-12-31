# Reporting a security issue

Keep suspected vulnerabilities and sensitive data out of public issues, discussions and pull requests.

Use **Security → Report a vulnerability** on this repository when private reporting is available. If the option is unavailable, ask a maintainer to enable private reporting in a public issue containing only the request for a private channel. Wait for a private channel before sending technical details.

Include affected versions, the smallest safe reproduction, expected and observed behavior, impact and any mitigation you have tested. Remove credentials, cookies, account identifiers, private assets, game files, local paths and unrelated logs. Use a disposable project.

## Trust boundaries

The extension listens on the local loopback interface. Use it on a trusted machine, keep the endpoint local and disconnect when finished. Other processes on the computer may access the listener. Import only projects and geometry you trust.

Sound previews use local files by default. With **Blender audio** on, the open Studio cutscene polls the local bridge for playback timing and missing cue metadata. Studio only plays matching sounds already loaded from the cutscene's selected Sound objects. This preview path does not transfer audio files or credentials. Turn it off in the Studio panel or close the panel to stop polling.

The optional [Open Cloud import](TIMELINE.md#hear-an-id-marker-in-blender) sends the key only to `apis.roblox.com` for the requested ID and reads the effect from Roblox's CDN without forwarding the key. Keep the key private. Use a trusted folder outside shared projects for downloaded effects. The extension clears the input when you submit or cancel. It does not revoke the key.

Playback recipients control presentation. Data placed in ReplicatedStorage is visible to game clients. Keep authorization, placement decisions and gameplay changes on the server. The default trigger rejects client requests. Validate server-owned state before enabling them.
