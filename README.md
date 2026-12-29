# Identity Verifier

Link a wallet to the X account or website it controls. GenLayer validators check the proof, and anyone can read the
result.

Use it to show who is behind a token, a project, a profile or an agent. For example, a launchpad can show "Launched by
example.com" next to a token, instead of a link that anyone could have typed.

**Status: testnet, not audited.** See [what has been tested](#what-has-been-tested).

## How it works

1. **The account publishes one line** that names the wallet:
   ```
   genlayer-verify=0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed
   ```
2. **The wallet sends `verify()`** to the contract, with one transaction on GenLayer.
3. **Each validator reads the line itself.** If they agree that it is there, the contract saves the link.

Both sides have to agree: the account names the wallet, and the wallet signs. So nobody can claim an account they don't
control, and no account can claim someone else's wallet. The check is an exact text match. No AI model is involved.

## Ways to prove an account

| Kind | What the user does | Good for | A link lasts |
|---|---|---|---|
| `x` | Posts the line on X | Projects and people known by their X account | 14 days |
| `dns` | Adds a TXT record at `_genlayer.example.com` | Any domain. The strongest proof for a website | 30 days |
| `web` | Puts the line in `https://example.com/.well-known/genlayer-verify.txt` | Sites where adding a file is easier than changing DNS | 30 days |

**For a website, offer `dns` first and `web` as the alternative.** DNS shows control of the domain itself; a file only shows control
of what that site serves. On a free subdomain such as `name.vercel.app`, where users can't edit DNS, `web` is the only choice.

Why not something else?

- **X bio:** validators can't read X profile pages. They can read a public post.
- **Sign in with X:** the result would depend on whoever runs the login server.
- **CNAME record:** it would have to point to a host that someone keeps running. A TXT record needs nothing else.

A link ends when it expires, unless someone calls `recheck()`. A recheck that finds the proof missing revokes the link.

## Use it

### 1. Install

```bash
npm install github:genlayer-foundation/identity-verifier genlayer-js
```

### 2. Connect

```ts
import { createClient } from "genlayer-js";
import { testnetClarke } from "genlayer-js/chains";
import { IdentityVerifier, instructions, statement, tokenScope } from "@genlayer-foundation/identity-verifier";

const client = createClient({ chain: testnetClarke, account: walletAddress, provider: window.ethereum });
const verifier = new IdentityVerifier(client, "0xD542E8De0D271eC7B5f0e7a51107b8649b6EA807");
```

| Network | Contract |
|---|---|
| Testnet Clarke | `0xD542E8De0D271eC7B5f0e7a51107b8649b6EA807` |
| Studio development preview | `0x0436Ae7513f49Ab216DD42C582c4B633236122b8` (may be wiped at any time) |

### 3. Show the user what to publish

```ts
const scope = tokenScope(chainId, tokenAddress);      // or "" to link the wallet in general
const line = statement(walletAddress, scope);
showToUser(instructions("x", "example", line));
```

On X, the line must be alone on its own line. Put it near the top, because X cuts long posts.

### 4. Verify

```ts
const hash = await verifier.verify("x", "example", "https://x.com/example/status/123", scope);
const { ok } = await verifier.wait(hash);             // false: the line was not found
```

The user's own wallet sends this, so it needs to be on the GenLayer network and hold some GEN for the fee.

### 5. Show the result

```ts
const links = (await verifier.links(walletAddress, scope)).filter((l) => l.verified);
// [{ kind: "x", identity: "example", verified: true, valid_until: 1799409600, ... }]
```

Reading is free. Do it from your backend and save the answer for a few minutes: public RPCs limit how often you can ask.

### 6. Keep links fresh

Run a daily job that calls `verifier.recheck(link)` for links close to `valid_until`. Any wallet can send it.

## Verify the team behind a token

A scope ties the published line to one thing, so the account confirms *this* token and not only the wallet:

```
genlayer-verify=0x5aae…eaed;eip155:1:0x6b17…1d0f
```

**The contract doesn't know who launched a token. Your app must check that.** Get the creator's wallet from your own launch data,
then read `links(creatorWallet, tokenScope(chainId, token))`. Never take the wallet from the user, because anyone can link their own
wallet and use any token as the scope.

Say what was checked: "Launched by example.com" or "Team link checked: @example". Don't write "safe", "audited" or "approved".
Always show the full handle or domain, since a lookalike such as `examp1e.com` can also be verified.

## Add a check

Each kind is a small class in [`contracts/identity_verifier.py`](contracts/identity_verifier.py). This one adds GitHub: the user puts
the line in a file called `genlayer-verify.txt`, in the repository named after their account.

```python
class GitHubCheck(Check):
    def identity(self, value: str) -> str:
        name = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9](-?[a-z0-9]){0,38}", name):
            raise fail("identity must be a GitHub account")
        return name

    def url(self, identity: str, proof: str) -> str:
        return f"https://raw.githubusercontent.com/{identity}/{identity}/HEAD/genlayer-verify.txt"

    def read(self, identity: str, status: int, body: str) -> list[str] | str:
        if status == 404:
            return ABSENT
        return body.splitlines() if status == 200 else UNREACHABLE


CHECKS = {"x": XCheck(), "dns": DnsCheck(), "web": WebCheck(), "github": GitHubCheck()}
```

Then add tests and deploy your own contract. A deployed contract can't gain new checks. Pull requests are welcome. A good check:

- reads a place that **only the account's owner can write to**. A page where others can comment is not enough;
- accepts one spelling per identity, and builds the URL only from values it has checked;
- returns `UNREACHABLE` when the source gives no clear answer, so an outage never revokes a link;
- works without a login or an API key, because every validator fetches the page.

## Contract

| Method | Who | What |
|---|---|---|
| `verify(kind, identity, proof, scope)` | the wallet | Checks the line and saves the link. Fails if the line isn't found |
| `recheck(kind, identity, wallet, scope)` | anyone | Renews the link, or revokes it if the proof is gone |
| `unlink(kind, identity, scope)` | the wallet | Removes its own link |
| `links(wallet, scope)` | read | Every link for that wallet and scope, with its `state` |
| `is_verified(kind, identity, wallet, scope)` | read | `true` or `false`. Other GenLayer contracts can call it too |
| `statement(wallet, scope)` | read | The line to publish |
| `kinds()` | read | The supported checks, and how long each lasts |

The contract has no owner, no fees and no settings. Nobody can grant, change or remove someone else's result by hand.

## Limits

- **It proves control at the time of the check.** It says nothing about the people, the code or the price of a token.
- **A renamed or sold account:** a rename is found at the next recheck. A sale without a rename can't be seen.
- **Outside services:** `x` depends on X's public embed service, and `dns` on Google's DNS service. If one is down, no new
  links can be made that way, and existing ones last until they expire.
- **Redirects:** for `web`, validators follow redirects. Don't redirect that path to a site you don't control.
- **International domains** must be written in their `xn--` form.
- **Results are on GenLayer.** Using them in a contract on another chain needs a bridge, which is not included.

## Develop

```bash
npm install && npm test          # the client
uv run pytest                    # the contract
uvx --from genvm-linter genvm-lint lint contracts/identity_verifier.py

PRIVATE_KEY=0x... npm run deploy -- clarke
PRIVATE_KEY=0x... node scripts/verify.ts clarke <contract> x example      # prints the line to publish
```

## What has been tested

- **Offline:** 76 contract tests and 3 client tests. The contract tests use stand-ins for the web pages.
- **On both networks, 2026-12-29:** validators read real X posts, DNS and websites, and correctly refused a post without the line, a
  post by another account, a missing DNS record and a missing file.
- **Not yet:** a successful link from a real account on a live network, and the browser wallet flow in step 2.

## License

[MIT](LICENSE)
