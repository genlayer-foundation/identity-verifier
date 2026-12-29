# { "Seq": [{ "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }] }

"""IdentityVerifier: does this wallet control this X account or website?

Both sides must say yes. The account publishes a short text that names the wallet, and the wallet sends verify(). Each
validator reads the published text itself, and all must reach the same result. No AI model is called.

The names and the wording are set once, when the contract is deployed. See "Make it yours" in the README.

To support another kind of account, write a Check and add it to CHECKS. See "Add a check" in the README.
"""

import base64
import datetime
import hashlib
import html
import json
import re
import unicodedata
from dataclasses import dataclass

import genlayer as gl
from genlayer.storage import DynArray, TreeMap
from genlayer.storage import allow as allow_storage
from genlayer.types import u64

DAY = 86400
MAX_BODY = 65536
MAX_IDENTITIES = 20  # per wallet and scope
X_EMBED = "https://publish.x.com/oembed?url=https%3A%2F%2Fx.com%2F{handle}%2Fstatus%2F{post}&omit_script=1&dnt=1"

FOUND = "found"  # the text is there
ABSENT = "absent"  # the source answered, and the text is not there
OTHER_OWNER = "other_owner"  # the proof belongs to a different account
UNREACHABLE = "unreachable"  # no usable answer: proves nothing either way


def fail(message: str) -> gl.vm.UserError:
    return gl.vm.UserError(f"[EXPECTED] {message}")


# ── Checks ──────────────────────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Settings:
    """What the deployer chose."""

    label: str
    x_text: str
    x_source: str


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

    def text(self, settings: Settings, wallet: str, scope: str) -> str:
        """What the account must publish."""
        return f"{settings.label}={wallet}" + (f";{scope}" if scope else "")

    def place(self, settings: Settings, identity: str) -> str:
        """Where to publish it, in words for the user."""
        raise NotImplementedError

    def url(self, settings: Settings, identity: str, proof: str) -> str:
        """The page every validator fetches."""
        raise NotImplementedError

    def read(self, identity: str, status: int, body: str) -> list[str] | str:
        """The lines the account published, or ABSENT, OTHER_OWNER or UNREACHABLE."""
        raise NotImplementedError


def domain_name(value: str) -> str:
    d = value.strip().lower().removesuffix(".")
    label = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
    if len(d) > 200 or not re.fullmatch(rf"({label}\.)+[a-z][a-z0-9-]*[a-z0-9]", d):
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

    def text(self, settings: Settings, wallet: str, scope: str) -> str:
        template = settings.x_text
        if not template:
            return super().text(settings, wallet, scope)
        if scope and "{scope}" not in template and "{code}" not in template:
            raise fail("this contract's X text has no place for a scope")
        parts = {"{wallet}": wallet, "{scope}": scope, "{code}": code_for(wallet, scope)}
        filled = re.sub(r"\{\w+\}", lambda m: parts[m[0]], template)
        return "\n".join(tidy(line) for line in filled.split("\n"))

    def place(self, settings: Settings, identity: str) -> str:
        return f"a public post by @{identity}"

    def url(self, settings: Settings, identity: str, proof: str) -> str:
        return settings.x_source.replace("{handle}", identity).replace("{post}", proof)

    def read(self, identity: str, status: int, body: str) -> list[str] | str:
        if status == 404:
            return ABSENT
        if status != 200:
            return UNREACHABLE
        post = json.loads(body)
        # Take the author from the answer: X finds a post by its number, whatever handle the request named.
        if "html" in post:  # X's public embed
            url = re.fullmatch(r"https://(?:x|twitter)\.com/(\w{1,15})", post["author_url"])
            p = re.search(r"<p\b[^>]*>(.*?)</p>", post["html"], re.S)
            if not url or not p:
                return UNREACHABLE
            author, text = url[1], re.sub(r"<[^>]*>", "", re.sub(r"<br\s*/?>", "\n", p[1]))
        elif "data" in post:  # the X API's own format, for a proxy
            data = post["data"]
            author = next(u["username"] for u in post["includes"]["users"] if u["id"] == data["author_id"])
            text = data.get("note_tweet", data)["text"]
        else:
            gone = any(str(e.get("type", "")).endswith("/resource-not-found") for e in post["errors"])
            return ABSENT if gone else UNREACHABLE
        if author.lower() != identity:
            return OTHER_OWNER
        # X adds a link to the last line of a post with an image or a quoted post. It isn't the author's text.
        return re.sub(r"https://t\.co/\w+|pic\.(?:twitter|x)\.com/\w+", "", html.unescape(text)).split("\n")


class DnsCheck(Check):
    """A TXT record at _<label>.<domain>."""

    def identity(self, value: str) -> str:
        return domain_name(value)

    def place(self, settings: Settings, identity: str) -> str:
        return f"a TXT record at _{settings.label}.{identity}"

    def url(self, settings: Settings, identity: str, proof: str) -> str:
        return f"https://dns.google/resolve?name=_{settings.label}.{identity}&type=TXT"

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
    """A text file at https://<domain>/.well-known/<label>.txt."""

    def identity(self, value: str) -> str:
        return domain_name(value)

    def place(self, settings: Settings, identity: str) -> str:
        return f"a text file at {self.url(settings, identity, '')}"

    def url(self, settings: Settings, identity: str, proof: str) -> str:
        return f"https://{identity}/.well-known/{settings.label}.txt"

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


def clean_label(value: str) -> str:
    if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?", value):
        raise fail("label may only use a-z, 0-9 and '-', up to 40 characters")
    return value


def clean_x_text(value: str) -> str:
    text = unicodedata.normalize("NFC", value.strip())
    if not text:
        return ""
    if len(text) > 180:
        raise fail("x_text may have up to 180 characters")
    if "{wallet}" not in text and "{code}" not in text:
        raise fail("x_text must contain {wallet} or {code}, or anyone could claim the post")
    if re.search(r"[{}<>]", re.sub(r"\{(wallet|scope|code)\}", "", text)):
        raise fail("x_text may only use {wallet}, {scope} and {code}")
    if re.search(r"\w\.\w|://", text):
        raise fail("x_text can't contain links: X rewrites them")
    return text


def clean_x_source(value: str) -> str:
    source = value.strip() or X_EMBED
    if not re.fullmatch(r"https://[^\s{}/]+/[^\s{}]*(\{(handle|post)\}[^\s{}]*)+", source) or "{post}" not in source:
        raise fail("x_source must be an https URL with {post} in it")
    return source


def code_for(wallet: str, scope: str) -> str:
    """A short stand-in for a wallet and its scope: 100 bits, so nobody can find a second wallet with the same code."""
    return base64.b32encode(hashlib.sha256(f"{wallet}|{scope}".encode()).digest())[:20].decode().lower()


def tidy(line: str) -> str:
    return " ".join(line.split())


def look(kind: str, identity: str, url: str, text: str) -> str:
    """Fetch the proof and reduce it to one word. Every validator runs this; page content never leaves it."""
    try:
        r = gl.nondet.web.get(url, headers={"accept": "application/json, text/plain"})
        got = CHECKS[kind].read(identity, r.status, (r.body or b"")[:MAX_BODY].decode("utf-8", "replace"))
    except Exception:  # no answer, or not the format the source documents
        return UNREACHABLE
    if isinstance(got, str):
        return got
    # The text must fill whole lines, so quoting it inside a sentence ("don't trust ...") proves nothing.
    published = "\n".join(tidy(line) for line in got)
    return FOUND if f"\n{text}\n" in f"\n{published}\n" else ABSENT


def observe(kind: str, identity: str, url: str, text: str) -> str:
    def leader() -> str:
        return look(kind, identity, url, text)

    def validator(result) -> bool:
        return isinstance(result, gl.vm.Return) and result.calldata == look(kind, identity, url, text)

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
    label: str
    x_text: str
    x_source: str

    def __init__(self, label: str, x_text: str, x_source: str):
        """Fixed for good. label names the DNS record, the file and the line. x_text is the wording for X, and x_source
        is where validators read posts; leave either empty for the default."""
        self.label = clean_label(label)
        self.x_text = clean_x_text(x_text)
        self.x_source = clean_x_source(x_source)

    @gl.public.write
    def verify(self, kind: str, identity: str, proof: str, scope: str) -> None:
        """Link the sender to an account that has published the text from instructions()."""
        check = check_for(kind)
        identity, proof, scope = check.identity(identity), check.proof(proof), clean_scope(scope)
        wallet = gl.message.sender_address.as_hex.lower()
        key, group = self._keys(kind, identity, wallet, scope)
        known = key in self.all_links
        if not known and group in self.by_wallet and len(self.by_wallet[group]) >= MAX_IDENTITIES:
            raise fail(f"at most {MAX_IDENTITIES} identities per wallet and scope")
        result = self._observe(check, kind, identity, proof, wallet, scope)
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
        result = self._observe(check_for(kind), link.kind, link.identity, link.proof, link.wallet, link.scope)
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
    def instructions(self, kind: str, identity: str, wallet: str, scope: str) -> dict:
        """The text the account must publish, and where."""
        check = check_for(kind)
        text = check.text(self._settings(), clean_wallet(wallet), clean_scope(scope))
        return {"text": text, "place": check.place(self._settings(), check.identity(identity))}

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
    def config(self) -> dict:
        """The deployer's settings, and the supported checks with how long each stays valid, in seconds."""
        kinds = {k: c.max_age for k, c in CHECKS.items()}
        return {"label": self.label, "x_text": self.x_text, "x_source": self.x_source, "kinds": kinds}

    def _settings(self) -> Settings:
        return Settings(self.label, self.x_text, self.x_source)

    def _observe(self, check: Check, kind: str, identity: str, proof: str, wallet: str, scope: str) -> str:
        settings = self._settings()
        return observe(kind, identity, check.url(settings, identity, proof), check.text(settings, wallet, scope))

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
