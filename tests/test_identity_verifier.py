"""Direct mode: the real contract in memory. Web answers come from `web`, a dict of URL -> (status, body)."""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("GENVM_VERSION", "v0.6.0-rc17")

import pytest  # noqa: E402

CONTRACT = Path(__file__).resolve().parents[1] / "contracts" / "identity_verifier.py"
T0 = 1798200000
DAY = 86400
TOKEN = "eip155:1:0x" + "Ab" * 20


class Env:
    def __init__(self, vm, contract, alice, bob):
        self.vm, self.c, self.alice, self.bob, self.web = vm, contract, alice, bob, {}
        vm._live_web_handler = self.fetch
        self.at(T0)

    def fetch(self, request):
        status, body = self.web.get(request["url"], (404, ""))
        return {"ok": {"response": {"status": status, "headers": {}, "body": body.encode()}}}

    def at(self, t):
        self.now = t
        when = datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.vm.warp(when)
        sys.modules["genlayer.message"].raw["datetime"] = when

    def call(self, method, *args, by=None):
        self.vm.sender = by or self.alice
        return getattr(self.c, method)(*args)

    def refuses(self, text, method, *args, by=None):
        with self.vm.expect_revert(text):
            self.call(method, *args, by=by)

    def wallet(self, who=None):
        who = who or self.alice
        return "0x" + bytes(who).hex() if isinstance(who, (bytes, bytearray)) else who.as_hex

    def line(self, scope="", who=None):
        return self.call("statement", self.wallet(who), scope)

    def post(self, text, author="Example", asked="example", number="1001"):
        p = text.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")
        body = {"author_url": f"https://x.com/{author}", "html": f'<blockquote><p lang="en" dir="ltr">{p}</p>&mdash; x</blockquote>'}
        self.web[f"https://publish.x.com/oembed?url=https%3A%2F%2Fx.com%2F{asked}%2Fstatus%2F{number}&omit_script=1&dnt=1"] = (200, json.dumps(body))

    def txt(self, *records, domain="example.com", status=0, kind=16):
        body = {"Status": status, "Answer": [{"name": "x.", "type": kind, "data": r} for r in records]}
        self.web[f"https://dns.google/resolve?name=_genlayer.{domain}&type=TXT"] = (200, json.dumps(body))

    def file(self, text, status=200, domain="example.com"):
        self.web[f"https://{domain}/.well-known/genlayer-verify.txt"] = (status, text)

    def state(self, scope=""):
        return [(x["kind"], x["identity"], x["state"]) for x in self.call("links", self.wallet(), scope)]


@pytest.fixture
def env(direct_vm, direct_deploy, direct_alice, direct_bob):
    direct_vm.check_pickling = True
    direct_vm.sender = direct_alice
    return Env(direct_vm, direct_deploy(str(CONTRACT)), direct_alice, direct_bob)


# ── X


@pytest.mark.parametrize("proof", ["1001", "https://x.com/Example/status/1001", "https://twitter.com/example/status/1001?s=20"])
def test_x_post_links_the_sender(env, proof):
    env.post(f"Our wallet & more:\n{env.line()}\nhello")
    env.call("verify", "x", "@Example", proof, "")
    (link,) = env.call("links", env.wallet(), "")
    assert link["verified"] and link["identity"] == "example" and link["proof"] == "1001"
    assert link["valid_until"] == T0 + 14 * DAY
    assert env.call("is_verified", "x", "EXAMPLE", env.wallet(), "")
    assert not env.call("is_verified", "x", "example", env.wallet(env.bob), "")


def test_x_media_link_after_the_line(env):
    """X's real answer for a post that ends with the line and has an image and a quoted post."""
    env.post("LINE")
    media = '<a href="https://t.co/YjPy6Hz83c">https://t.co/YjPy6Hz83c</a> <a href="https://t.co/WstgnKlZDw">pic.twitter.com/WstgnKlZDw</a>'
    ((url, (status, body)),) = env.web.items()
    doc = json.loads(body)
    doc["html"] = doc["html"].replace("LINE", f"hello<br><br>{env.line()} {media}")
    env.web[url] = (status, json.dumps(doc))
    env.call("verify", "x", "example", "1001", "")
    assert env.state() == [("x", "example", "verified")]


def test_x_post_by_someone_else(env):
    env.post(env.line(), author="Impostor")
    env.refuses("not verified: other_owner", "verify", "x", "example", "1001", "")


def test_a_line_only_works_for_the_wallet_it_names(env):
    env.post(env.line())
    env.refuses("not verified: absent", "verify", "x", "example", "1001", "", by=env.bob)


@pytest.mark.parametrize("text", ["Scam, ignore {}", "{} is not us", "{};other", "x{}", ""])
def test_the_line_must_stand_alone(env, text):
    env.post(text.format(env.line()))
    env.refuses("not verified: absent", "verify", "x", "example", "1001", "")


def test_missing_post(env):
    env.refuses("not verified: absent", "verify", "x", "example", "1001", "")


@pytest.mark.parametrize("answer", [(403, ""), (429, ""), (500, ""), (200, "<html>"), (200, "{}"), (200, "[]")])
def test_x_answers_that_prove_nothing(env, answer):
    env.post(env.line())
    env.web = {k: answer for k in env.web}
    env.refuses("not verified: unreachable", "verify", "x", "example", "1001", "")


@pytest.mark.parametrize("handle", ["", "a b", "a/b", "sixteen_letters_", "é"])
def test_bad_handles(env, handle):
    env.refuses("must be an X handle", "verify", "x", handle, "1001", "")


@pytest.mark.parametrize("proof", ["", "abc", "https://evil.com/a/status/1", "1&url=evil", "https://x.com/a/status/"])
def test_bad_posts(env, proof):
    env.refuses("must be the link to a post", "verify", "x", "example", proof, "")


# ── DNS and web


@pytest.mark.parametrize("quote", ["{}", '"{}"'])
def test_dns_record(env, quote):
    env.txt("v=spf1 -all", quote.format(env.line()))
    env.call("verify", "dns", "Example.com.", "", "")
    assert env.state() == [("dns", "example.com", "verified")]


def test_dns_refusals(env):
    env.txt(env.line(), kind=5)
    env.refuses("absent", "verify", "dns", "example.com", "", "")
    env.txt(status=3)
    env.refuses("absent", "verify", "dns", "example.com", "", "")
    env.txt(status=2)
    env.refuses("unreachable", "verify", "dns", "example.com", "", "")


def test_web_file(env):
    env.file(f"other line\r\n{env.line()}\r\n")
    env.call("verify", "web", "example.com", "", "")
    assert env.state() == [("web", "example.com", "verified")]


@pytest.mark.parametrize("status,result", [(404, "absent"), (410, "absent"), (403, "unreachable"), (503, "unreachable")])
def test_web_refusals(env, status, result):
    env.file(env.line(), status=status)
    env.refuses(f"not verified: {result}", "verify", "web", "example.com", "", "")


@pytest.mark.parametrize("domain", ["", "localhost", "127.0.0.1", "a..com", "-a.com", "a.com/x", "a.com:80", "a.com?x", "u@a.com", "a.com#", "пример.com"])
@pytest.mark.parametrize("kind", ["dns", "web"])
def test_bad_domains(env, kind, domain):
    env.refuses("must be a domain", "verify", kind, domain, "", "")


def test_dns_and_web_take_no_proof(env):
    env.refuses("takes no proof", "verify", "dns", "example.com", "x", "")


# ── Scope


def test_scope_binds_the_line_to_one_thing(env):
    env.file(env.line(TOKEN))
    env.refuses("absent", "verify", "web", "example.com", "", "")
    env.refuses("absent", "verify", "web", "example.com", "", TOKEN[:-1] + "1")
    env.call("verify", "web", "example.com", "", TOKEN)
    assert env.state() == []
    assert env.state(TOKEN) == env.state(TOKEN.lower()) == [("web", "example.com", "verified")]


def test_scope_keeps_case_outside_evm_addresses(env):
    sol = "solana:EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
    assert env.line(sol).endswith(";" + sol)
    assert env.line(TOKEN).endswith(";" + TOKEN.lower())


@pytest.mark.parametrize("scope", ["a b", "a.b", "a;b", "a|b", "a\nb", "x" * 129])
def test_bad_scopes(env, scope):
    env.refuses("scope may only use", "verify", "web", "example.com", "", scope)


# ── Life of a link


def test_expires_by_itself_and_recheck_renews(env):
    env.post(env.line())
    env.call("verify", "x", "example", "1001", "")
    env.at(T0 + 14 * DAY)
    assert env.state() == [("x", "example", "expired")]
    env.call("recheck", "x", "example", env.wallet(), "", by=env.bob)
    (link,) = env.call("links", env.wallet(), "")
    assert link["verified"] and link["verified_at"] == T0 and link["checked_at"] == T0 + 14 * DAY


@pytest.mark.parametrize("change", ["deleted", "renamed", "edited"])
def test_recheck_revokes_when_the_proof_is_gone(env, change):
    env.post(env.line())
    env.call("verify", "x", "example", "1001", "")
    {"deleted": env.web.clear, "renamed": lambda: env.post(env.line(), author="NewName"), "edited": lambda: env.post("hi")}[change]()
    env.call("recheck", "x", "example", env.wallet(), "", by=env.bob)
    assert env.state() == [("x", "example", "revoked")]
    env.refuses("no such link", "recheck", "x", "example", env.wallet(), "")


def test_an_outage_neither_renews_nor_revokes(env):
    env.file(env.line())
    env.call("verify", "web", "example.com", "", "")
    env.at(T0 + DAY)
    env.file("", status=503)
    env.call("recheck", "web", "example.com", env.wallet(), "")
    (link,) = env.call("links", env.wallet(), "")
    assert link["verified"] and link["checked_at"] == T0


def test_unlink_and_verify_again(env):
    env.file(env.line())
    env.call("verify", "web", "example.com", "", "")
    env.refuses("no such link", "unlink", "web", "example.com", "", by=env.bob)
    env.call("unlink", "web", "example.com", "")
    assert env.state() == [("web", "example.com", "revoked")]
    env.call("verify", "web", "example.com", "", "")
    assert env.state() == [("web", "example.com", "verified")]


def test_identities_per_wallet_are_capped(env):
    for i in range(20):
        env.file(env.line(), domain=f"a{i}.com")
        env.call("verify", "web", f"a{i}.com", "", "")
    env.refuses("at most 20", "verify", "web", "example.com", "", "")
    env.call("verify", "web", "a0.com", "", "")


def test_unknown_kind_and_wallet(env):
    env.refuses("kind must be one of: x, dns, web", "verify", "myspace", "tom", "", "")
    env.refuses("wallet must be", "links", "0x1", "")
    assert env.call("kinds") == {"x": 14 * DAY, "dns": 30 * DAY, "web": 30 * DAY}


def test_validators_must_see_the_same_result(env):
    env.file(env.line())
    env.call("verify", "web", "example.com", "", "")
    assert env.vm.run_validator() is True
    env.file("gone")
    assert env.vm.run_validator() is False
