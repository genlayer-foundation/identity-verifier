# Integrations

What this project talks to. Nothing here needs an API key.

| Connection | Direction | Endpoint | Auth | If it fails | Code |
|---|---|---|---|---|---|
| X embeds | validators → X | `https://publish.x.com/oembed` | none | `unreachable`: no new `x` links, existing ones last until they expire | `XCheck` in `contracts/identity_verifier.py` |
| Google Public DNS | validators → Google | `https://dns.google/resolve` | none | the same, for `dns` | `DnsCheck`, same file |
| The website being checked | validators → site | `https://<domain>/.well-known/genlayer-verify.txt` | none | the same, for `web` | `WebCheck`, same file |
| GenLayer RPC | client → network | the endpoint in the `genlayer-js` chain you pass | the caller's wallet signs | calls throw; public RPCs limit how often you can read | `src/index.ts` |

The scripts read one environment variable for signing, `PRIVATE_KEY`, and an optional `SCOPE`.
