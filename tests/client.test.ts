import assert from "node:assert/strict";
import { test } from "node:test";
import { IdentityVerifier, instructions, statement, tokenScope } from "../src/index.ts";

const WALLET = "0x" + "Ab".repeat(20);

test("the line matches the contract's format", () => {
  assert.equal(statement(WALLET), `genlayer-verify=${WALLET.toLowerCase()}`);
  assert.equal(statement(WALLET, tokenScope(1, WALLET)), `genlayer-verify=${WALLET.toLowerCase()};eip155:1:${WALLET.toLowerCase()}`);
});

test("instructions name the place and the line", () => {
  assert.match(instructions("dns", "example.com", "L"), /_genlayer\.example\.com.*\nL$/);
  assert.match(instructions("web", "example.com", "L"), /https:\/\/example\.com\/\.well-known\/genlayer-verify\.txt/);
});

test("wait tells a passed check from a refused one", async () => {
  const run = (statusName: string, txExecutionResultName: string) =>
    new IdentityVerifier({ getTransaction: async () => ({ statusName, txExecutionResultName }) } as any, "0x1").wait("0x2");
  assert.equal((await run("ACCEPTED", "FINISHED_WITH_RETURN")).ok, true);
  assert.equal((await run("ACCEPTED", "FINISHED_WITH_ERROR")).ok, false);
  assert.equal((await run("UNDETERMINED", "")).ok, false);
});
