# { "Seq": [{ "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }] }

"""IdentityVerifier: does this wallet control this X account or website?

Both sides must say yes. The account publishes one line that names the wallet, and the wallet sends verify(). Each
validator reads the published line itself, and all must reach the same result. No AI model is called.

To support another kind of account, write a Check and add it to CHECKS. See "Add a check" in the README.
"""

import datetime
import html
import json
import re
from dataclasses import dataclass

import genlayer as gl
from genlayer.storage import DynArray, TreeMap
from genlayer.storage import allow as allow_storage
from genlayer.types import u64

DAY = 86400
MAX_BODY = 65536
MAX_IDENTITIES = 20  # per wallet and scope

FOUND = "found"  # the line is there
ABSENT = "absent"  # the source answered, and the line is not there
OTHER_OWNER = "other_owner"  # the proof belongs to a different account
UNREACHABLE = "unreachable"  # no usable answer: proves nothing either way


def fail(message: str) -> gl.vm.UserError:
    return gl.vm.UserError(f"[EXPECTED] {message}")


# ── Checks ──────────────────────────────────────────────────────────────────────────────────────────────────────


class Check:
    """One way to prove control of one kind of account."""

    max_age = 30 * DAY  # a link expires this long after its last passing check

    def identity(self, value: str) -> str:
        """The one spelling of this identity, or fail()."""
        raise NotImplementedError

    def proof(self, value: str) -> str:
        """The one spelling of the caller's pointer to the proof. Most checks have a fixed place and need none."""
        if value:
            raise fail("this check takes no proof")
        return ""

    def url(self, identity: str, proof: str) -> str:
        """The page every validator fetches."""
        raise NotImplementedError

    def read(self, identity: str, status: int, body: str) -> list[str] | str:
        """The lines the account published, or ABSENT, OTHER_OWNER or UNREACHABLE."""
        raise NotImplementedError


def domain_name(value: str) -> str:
    d = value.strip().lower().removesuffix(".")
    label = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
    if len(d) > 240 or not re.fullmatch(rf"({label}\.)+[a-z][a-z0-9-]*[a-z0-9]", d):
        raise fail("identity must be a domain such as example.com")
    return d


class XCheck(Check):
    """A public post by the account. The proof is the post's link or its number."""

    max_age = 14 * DAY  # handles can be renamed and taken by someone else, so look often

    def identity(self, value: str) -> str:
        handle = value.strip().removeprefix("@").lower()
        if not re.fullmatch(r"[a-z0-9_]{1,15}", handle):
            raise fail("identity must be an X handle")
        return handle

    def proof(self, value: str) -> str:
        m = re.fullmatch(r"(?:https://(?:www\.)?(?:x|twitter)\.com/\w{1,15}/status/)?([0-9]{1,20})(?:\?.*)?", value.strip())
        if not m:
            raise fail("proof must be the link to a post on X")
        return m[1]

    def url(self, identity: str, proof: str) -> str:
        return f"https://publish.x.com/oembed?url=https%3A%2F%2Fx.com%2F{identity}%2Fstatus%2F{proof}&omit_script=1&dnt=1"

    def read(self, identity: str, status: int, body: str) -> list[str] | str:
        if status == 404:
            return ABSENT
        if status != 200:
            return UNREACHABLE
        post = json.loads(body)
        # X answers with the real author, whatever handle the request named.
        author = re.fullmatch(r"https://(?:x|twitter)\.com/(\w{1,15})", post["author_url"])
        text = re.search(r"<p\b[^>]*>(.*?)</p>", post["html"], re.S)
        if not author or not text:
            return UNREACHABLE
        if author[1].lower() != identity:
            return OTHER_OWNER
        # X adds a link to the last line of a post with an image or a quoted post. It isn't the author's text.
        words = re.sub(r"<a\b[^>]*>(https://t\.co/\w+|pic\.(twitter|x)\.com/\w+)</a>", "", text[1])
        return html.unescape(re.sub(r"<[^>]*>", "", re.sub(r"<br\s*/?>", "\n", words))).split("\n")


class DnsCheck(Check):
    """A TXT record at _genlayer.<domain>."""

    def identity(self, value: str) -> str:
        return domain_name(value)

    def url(self, identity: str, proof: str) -> str:
        return f"https://dns.google/resolve?name=_genlayer.{identity}&type=TXT"

    def read(self, identity: str, status: int, body: str) -> list[str] | str:
        if status != 200:
            return UNREACHABLE
        answer = json.loads(body)
        if answer["Status"] == 3:  # the name does not exist
            return ABSENT
        if answer["Status"] != 0:
            return UNREACHABLE
        return [str(r["data"]).strip('"') for r in answer.get("Answer", []) if r["type"] == 16]


class WebCheck(Check):
    """A text file at https://<domain>/.well-known/genlayer-verify.txt."""

    def identity(self, value: str) -> str:
        return domain_name(value)

    def url(self, identity: str, proof: str) -> str:
        return f"https://{identity}/.well-known/genlayer-verify.txt"

    def read(self, identity: str, status: int, body: str) -> list[str] | str:
        if status in (404, 410):
            return ABSENT
        return body.splitlines() if status == 200 else UNREACHABLE


CHECKS: dict[str, Check] = {"x": XCheck(), "dns": DnsCheck(), "web": WebCheck()}


# ── The contract ────────────────────────────────────────────────────────────────────────────────────────────────


def check_for(kind: str) -> Check:
    if kind not in CHECKS:
        raise fail(f"kind must be one of: {', '.join(CHECKS)}")
    return CHECKS[kind]


def clean_wallet(value: str) -> str:
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
        raise fail("wallet must be a 0x address")
    return value.lower()


def clean_scope(value: str) -> str:
    # No dots: X would turn "a.b" into a link and change the text.
    if not re.fullmatch(r"[A-Za-z0-9:_-]{0,128}", value):
        raise fail("scope may only use letters, digits, ':', '_' and '-', up to 128 characters")
    return re.sub(r"0x[0-9a-fA-F]{40}(?![0-9a-zA-Z])", lambda m: m[0].lower(), value)


def line_for(wallet: str, scope: str) -> str:
    return f"genlayer-verify={wallet}" + (f";{scope}" if scope else "")


def look(kind: str, identity: str, proof: str, line: str) -> str:
    """Fetch the proof and reduce it to one word. Every validator runs this; page content never leaves it."""
    check = CHECKS[kind]
    try:
        r = gl.nondet.web.get(check.url(identity, proof), headers={"accept": "application/json, text/plain"})
        got = check.read(identity, r.status, (r.body or b"")[:MAX_BODY].decode("utf-8", "replace"))
    except Exception:  # no answer, or not the format the source documents
        return UNREACHABLE
    if isinstance(got, str):
        return got
    # The line must stand alone, so quoting it inside a sentence ("don't trust ...") proves nothing.
    return FOUND if line in (x.strip() for x in got) else ABSENT


def observe(kind: str, identity: str, proof: str, line: str) -> str:
    def leader() -> str:
        return look(kind, identity, proof, line)

    def validator(result) -> bool:
        return isinstance(result, gl.vm.Return) and result.calldata == look(kind, identity, proof, line)

    return gl.vm.run_nondet(leader, validator)


def now() -> int:
    return int(datetime.datetime.fromisoformat(str(gl.message.raw["datetime"]).replace("Z", "+00:00")).timestamp())


@allow_storage
@dataclass
class Link:
    kind: str
    identity: str
    wallet: str
    scope: str
    proof: str
    verified_at: u64  # when this link was made
    checked_at: u64  # the last passing check
    revoked: bool


class IdentityVerifier(gl.contract.Contract):
    all_links: TreeMap[str, Link]
    by_wallet: TreeMap[str, DynArray[str]]

    def __init__(self):
        pass

    @gl.public.write
    def verify(self, kind: str, identity: str, proof: str, scope: str) -> None:
        """Link the sender to an account that has published statement(sender, scope)."""
        check = check_for(kind)
        identity, proof, scope = check.identity(identity), check.proof(proof), clean_scope(scope)
        wallet = gl.message.sender_address.as_hex.lower()
        key, group = self._keys(kind, identity, wallet, scope)
        known = key in self.all_links
        if not known and group in self.by_wallet and len(self.by_wallet[group]) >= MAX_IDENTITIES:
            raise fail(f"at most {MAX_IDENTITIES} identities per wallet and scope")
        result = observe(kind, identity, proof, line_for(wallet, scope))
        if result != FOUND:
            raise fail(f"not verified: {result}")
        t = u64(now())
        self.all_links[key] = Link(kind, identity, wallet, scope, proof, t, t, False)
        if not known:
            self.by_wallet.get_or_insert_default(group).append(key)

    @gl.public.write
    def recheck(self, kind: str, identity: str, wallet: str, scope: str) -> None:
        """Read the proof again. Anyone may call this. A pass renews the link, a missing proof revokes it, and an
        unreachable source changes nothing."""
        link = self._find(kind, identity, wallet, scope)
        if link is None or link.revoked:
            raise fail("no such link")
        result = observe(link.kind, link.identity, link.proof, line_for(link.wallet, link.scope))
        if result == FOUND:
            link.checked_at = u64(now())
        elif result != UNREACHABLE:
            link.revoked = True

    @gl.public.write
    def unlink(self, kind: str, identity: str, scope: str) -> None:
        """Remove one of the sender's own links."""
        link = self._find(kind, identity, gl.message.sender_address.as_hex, scope)
        if link is None or link.revoked:
            raise fail("no such link")
        link.revoked = True

    @gl.public.view
    def statement(self, wallet: str, scope: str) -> str:
        """The line the account must publish."""
        return line_for(clean_wallet(wallet), clean_scope(scope))

    @gl.public.view
    def is_verified(self, kind: str, identity: str, wallet: str, scope: str) -> bool:
        link = self._find(kind, identity, wallet, scope)
        return link is not None and self._describe(link)["verified"]

    @gl.public.view
    def links(self, wallet: str, scope: str) -> list:
        """Every account linked to this wallet for this scope, whatever its state."""
        group = f"{clean_wallet(wallet)}|{clean_scope(scope)}"
        if group not in self.by_wallet:
            return []
        return [self._describe(self.all_links[k]) for k in self.by_wallet[group]]

    @gl.public.view
    def kinds(self) -> dict:
        """The checks this contract supports, with how long each stays valid, in seconds."""
        return {k: c.max_age for k, c in CHECKS.items()}

    def _keys(self, kind: str, identity: str, wallet: str, scope: str) -> tuple[str, str]:
        group = f"{wallet}|{scope}"
        return f"{kind}|{identity}|{group}", group

    def _find(self, kind: str, identity: str, wallet: str, scope: str) -> Link | None:
        key, _ = self._keys(kind, check_for(kind).identity(identity), clean_wallet(wallet), clean_scope(scope))
        return self.all_links.get(key)

    def _describe(self, link: Link) -> dict:
        valid_until = int(link.checked_at) + CHECKS[link.kind].max_age
        state = "revoked" if link.revoked else "verified" if now() < valid_until else "expired"
        return {
            "kind": link.kind,
            "identity": link.identity,
            "wallet": link.wallet,
            "scope": link.scope,
            "proof": link.proof,
            "state": state,
            "verified": state == "verified",
            "verified_at": int(link.verified_at),
            "checked_at": int(link.checked_at),
            "valid_until": valid_until,
        }
