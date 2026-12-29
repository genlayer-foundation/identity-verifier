// PRIVATE_KEY=0x... npm run deploy -- clarke --label acme-verify --x-text "I'm launching on @Acme: {code}"
// --x-source is optional too. See "Make it yours" in the README.
import { readFileSync } from "node:fs";
import { parseArgs } from "node:util";
import { IdentityVerifier } from "../src/index.ts";
import { connect } from "./network.ts";

const text = (fallback: string) => ({ type: "string", default: fallback }) as const;
const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: { label: text("genlayer-verify"), "x-text": text(""), "x-source": text("") },
});
const args = [values.label, values["x-text"], values["x-source"]];
const { client } = connect(positionals[0]);
const code = readFileSync(new URL("../contracts/identity_verifier.py", import.meta.url), "utf8");
const { distribution, feeValue } = await client.estimateTransactionFees();
const hash = await client.deployContract({ code, args, leaderOnly: false, fees: { distribution, feeValue } });
console.log("transaction", hash);
const done = await new IdentityVerifier(client, "0x").wait(hash);
if (!done.ok) throw new Error(`deploy failed: ${done.status}`);
const tx: any = await client.getTransaction({ hash: hash as any });
console.log("contract", tx.data?.contract_address ?? tx.txDataDecoded?.contractAddress ?? tx.recipient);
