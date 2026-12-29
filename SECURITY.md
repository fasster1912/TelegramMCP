# Security and privacy

The server uses your own Telegram authorization and runs locally over stdio. A local bridge does not guarantee that the MCP client or model provider processes data locally. Use only a trusted client and content you are authorized to share, subject to the [Telegram API terms](https://core.telegram.org/api/terms) and [content licensing terms](https://telegram.org/tos/content-licensing).

- Treat `.session`, API hashes, QR login codes, verification codes and 2FA passwords as sensitive. Never attach them to a GitHub issue, message, or AI conversation.
- Access-changing tools are opt-in. Read tools can still expose private information; authorization and consent are required for the intended content and use.
- To revoke a session, terminate the corresponding authorization from Telegram Settings → Devices. Disconnecting or uninstalling this MCP tool does not itself revoke account authorization.

## Reporting a vulnerability

Do not submit secrets or real private messages publicly. If private vulnerability reporting is enabled on the repository, use the GitHub Security tab. Otherwise, open a sanitized issue with a high-level description and request a safe private reporting channel. Include the affected version and a synthetic reproduction. Do not test against accounts you do not own or have explicit permission to use.

No third-party source code, unofficial client or AI integration changes Telegram's terms or guarantees account safety.
