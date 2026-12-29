# Identity Verifier

Link a wallet to the X account or website it controls. GenLayer validators check the proof, and anyone can read the
result. It is white-label: you choose the names and the wording your users see.

Use it to show who is behind a token, a project, a profile or an agent. For example, a launchpad can show "Launched by
example.com" next to a token, instead of a link that anyone could have typed.

**Status: testnet, not audited.** See [what has been tested](#what-has-been-tested).

## How it works

1. **The account publishes a short text** that names the wallet. You choose the words, for example:
   ```
   I'm launching on @Acme 🚀 Proof: 5u2zlyskuggfxqsg23v4
   ```
2. **The wallet sends `verify()`** to the contract, with one transaction on GenLayer.
3. **Each validator reads the text itself.** If they agree that it is there, the contract saves the link.

One contract serves any number of wallets. Each wallet links its own accounts.

Both sides have to agree: the account names the wallet, and the wallet signs. So nobody can claim an account they don't
control, and no account can claim someone else's wallet. The check is an exact text match. No AI model is involved.

## Ways to prove an account

| Kind | What the user does | Good for |
|---|---|---|
| `x` | Posts the text on X | Projects and people known by their X account |
| `dns` | Adds a TXT record at `_acme-verify.example.com` | Any domain. The strongest proof for a website |
| `web` | Adds the file `https://example.com/.well-known/acme-verify.txt` | Sites where adding a file is easier than changing DNS |

**For a website, offer `dns` first and `web` as the alternative.** DNS shows control of the domain itself; a file only shows control
of what that site serves. On a free subdomain such as `name.vercel.app`, where users can't edit DNS, `web` is the only choice.

Why not something else?

- **X bio:** validators can't read X profile pages. They can read a public post.
- **Sign in with X:** the result would depend on whoever runs the login server.
- **CNAME record:** it would have to point to a host that someone keeps running. A TXT record needs nothing else.

Links don't expire. A link ends when its wallet removes it, or when someone calls the optional `recheck()` and the proof is gone.

## Make it yours

Three settings, chosen when you deploy your own contract. They can't be changed afterwards.

```bash
PRIVATE_KEY=0x... npm run deploy -- clarke \
  --label acme-verify \
  --x-text "I'm launching on @Acme 🚀 Proof: {code}"
```

| Setting | What it changes | If you leave it out |
|---|---|---|
| `--label` | The name in DNS records and website files: `_acme-verify.example.com`, `/.well-known/acme-verify.txt` and `acme-verify=0x…` | `genlayer-verify` |
| `--x-text` | The words people post on X | `<label>=<wallet>` |
| `--x-source` | Where validators read posts. See [How posts are read](#how-posts-are-read) | X's public embed |

The X text can say anything in any language, up to 180 characters, with mentions, hashtags, emoji and several lines. It must contain
one of these:

- `{code}`: 20 letters and digits that stand for the wallet and the scope. Best for a clean post.
- `{wallet}`: the full wallet address. Add `{scope}` too if you use scopes.

Without one of them, anyone could claim someone else's post, so the contract refuses to deploy. Links aren't allowed, because X rewrites
them.

## Use it

### 1. Install

```bash
npm install github:genlayer-foundation/identity-verifier genlayer-js
```

### 2. Connect

```ts
import { createClient } from "genlayer-js";
import { testnetClarke } from "genlayer-js/chains";
import { IdentityVerifier, postLink, tokenScope } from "@genlayer-foundation/identity-verifier";

const client = createClient({ chain: testnetClarke, account: walletAddress, provider: window.ethereum });
const verifier = new IdentityVerifier(client, "0x7947b8bF09e7dc52329982D0164b3ee7ee6C7a51");
```

To try it before you deploy your own, use one of these. They have the default settings.

| Network | Contract |
|---|---|
| Testnet Clarke | `0x7947b8bF09e7dc52329982D0164b3ee7ee6C7a51` |
| Studio development preview | `0x2f39F2815F7C99ab79E7E741077E8DAab4e90cA2` (may be wiped at any time) |

### 3. Show the user what to publish

```ts
const scope = tokenScope(chainId, tokenAddress);      // or "" to link the wallet in general
const { text, place } = await verifier.instructions("x", "example", walletAddress, scope);
const button = postLink(text);                        // opens X with the text already written
```

`place` says where the text goes, for example "a TXT record at _acme-verify.example.com".

People can add their own words above or below, but the text must keep its own lines. Put it near the top, because X cuts long posts.

### 4. Verify

```ts
const hash = await verifier.verify("x", "example", "https://x.com/example/status/123", scope);
const { ok } = await verifier.wait(hash);             // false: the text was not found
```

The user's own wallet sends this, so it needs to be on the GenLayer network and hold some GEN for the fee.

### 5. Show the result

```ts
const links = (await verifier.links(walletAddress, scope)).filter((l) => l.verified);
// [{ kind: "x", identity: "example", verified: true, checked_at: 1798554885, ... }]
```

Reading is free. Do it from your backend and save the answer for a few minutes: public RPCs limit how often you can ask.

### 6. Check again, if you want to

A link doesn't expire. It records what validators saw on the day in `checked_at`. If you want to know whether the proof is still there, call
`verifier.recheck(link)` whenever you like. Any wallet can send it. If the proof is gone, the link is revoked.

## Verify the team behind a token

A scope ties the published text to one thing, so the account confirms *this* token and not only the wallet:

```
acme-verify=0x5aae…eaed;eip155:1:0x6b17…1d0f
```

In an X text, `{code}` already covers the scope.

**The contract doesn't know who launched a token. Your app must check that.** Get the creator's wallet from your own launch data,
then read `links(creatorWallet, tokenScope(chainId, token))`. Never take the wallet from the user, because anyone can link their own
wallet and use any token as the scope.

Say what was checked: "Launched by example.com" or "Team link checked: @example". Don't write "safe", "audited" or "approved".
Always show the full handle or domain, since a lookalike such as `examp1e.com` can also be verified.

## Add a check

Each kind is a small class in [`contracts/identity_verifier.py`](contracts/identity_verifier.py). This one adds GitHub: the user puts
the line in a file called `<label>.txt`, in the repository named after their account.

```python
class GitHubCheck(Check):
    def identity(self, value: str) -> str:
        name = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9](-?[a-z0-9]){0,38}", name):
            raise fail("identity must be a GitHub account")
        return name

    def place(self, settings: Settings, identity: str) -> str:
        return f"a file named {settings.label}.txt in the GitHub repository {identity}/{identity}"

    def url(self, settings: Settings, identity: str, proof: str) -> str:
        return f"https://raw.githubusercontent.com/{identity}/{identity}/HEAD/{settings.label}.txt"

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
| `verify(kind, identity, proof, scope)` | the wallet | Checks the text and saves the link. Fails if it isn't found |
| `recheck(kind, identity, wallet, scope)` | anyone | Optional. Reads the proof again, and revokes the link if it is gone |
| `unlink(kind, identity, scope)` | the wallet | Removes its own link |
| `links(wallet, scope)` | read | Every link for that wallet and scope, with its `state` |
| `is_verified(kind, identity, wallet, scope)` | read | `true` or `false`. Other GenLayer contracts can call it too |
| `instructions(kind, identity, wallet, scope)` | read | The text to publish, and where |
| `config()` | read | The label, X text and X source, and the supported checks |

The contract has no owner and no fees, and its settings are fixed. Nobody can grant, change or remove someone else's result by hand.

## How posts are read

By default, validators read posts through X's public embed (`publish.x.com/oembed`). It is free, needs no key and comes straight from X, so
nobody in the middle can change a post. It has two limits: X cuts long posts, and X could restrict it one day.

If you need more, run a small proxy that holds your X API key, and set `--x-source "https://your-proxy.example/tweets/{post}"`. It may
also contain `{handle}`. It should return a post in the X API v2 format (with `expansions=author_id` and
`tweet.fields=note_tweet`) or in the embed's format, and 404 for a post that doesn't exist. Never put a key in the URL: contract settings
are public.

**Whoever runs the proxy can fake a result**, because every validator reads the same proxy. With the public embed, that trust is only in X.

X profile pages and X's old syndication endpoint (`cdn.syndication.twimg.com`) don't work for validators.

## Limits

- **It proves control at the time of the check.** It says nothing about the people, the code or the price of a token.
- **A renamed or sold account:** only a recheck finds a rename. A sale without a rename can't be seen.
- **Outside services:** `x` depends on X's public embed service (or your proxy), and `dns` on Google's DNS service. If one is down, no new
  links can be made that way, and existing ones stay as they are.
- **Redirects:** for `web`, validators follow redirects. Don't redirect that path to a site you don't control.
- **International domains** must be written in their `xn--` form.
- **Results are on GenLayer.** Using them in a contract on another chain needs a bridge, which is not included.

## Develop

```bash
npm install && npm test          # the client
uv run pytest                    # the contract
uvx --from genvm-linter genvm-lint lint contracts/identity_verifier.py

PRIVATE_KEY=0x... npm run deploy -- clarke
PRIVATE_KEY=0x... node scripts/verify.ts clarke <contract> x example      # prints what to publish
```

## What has been tested

- **Offline:** 98 contract tests and 3 client tests. The contract tests use stand-ins for the web pages.
- **On both networks, 2026-12-29:** validators read real X posts, DNS and websites, and correctly refused a post without the text, a
  post by another account, a missing DNS record and a missing file.
- **A successful link, on both networks:** with a white-label contract that reads a [demo post](tests/fixtures/post-1.json) through
  `--x-source`.
- **Real accounts, on both networks, with version 0.2:** a wallet was linked from a real X post (with a white-label contract), a DNS TXT record and a
  website file. After each proof was deleted, a recheck revoked the link.
- **Not yet:** the browser wallet flow in step 2.

## License

[MIT](LICENSE)
