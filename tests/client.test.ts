import assert from "node:assert/strict";
import { test } from "node:test";
import { IdentityVerifier, postLink, tokenScope } from "../src/index.ts";

const WALLET = "0x" + "Ab".repeat(20);

test("a token scope is one spelling per token", () => {
  assert.equal(tokenScope(1, WALLET), `eip155:1:${WALLET.toLowerCase()}`);
});

test("the post link carries the text unchanged", () => {
  const text = "Launching on @Acme 🚀\n#1 & more: abc=1;x";
  assert.equal(new URL(postLink(text)).searchParams.get("text"), text);
});

test("wait tells a passed check from a refused one", async () => {
  const run = (statusName: string, txExecutionResultName: string) =>
    new IdentityVerifier({ getTransaction: async () => ({ statusName, txExecutionResultName }) } as any, "0x1").wait("0x2");
  assert.equal((await run("ACCEPTED", "FINISHED_WITH_RETURN")).ok, true);
  assert.equal((await run("ACCEPTED", "FINISHED_WITH_ERROR")).ok, false);
  assert.equal((await run("UNDETERMINED", "")).ok, false);
});
