// PRIVATE_KEY=0x... npm run deploy -- clarke
import { readFileSync } from "node:fs";
import { IdentityVerifier } from "../src/index.ts";
import { connect } from "./network.ts";

const { client } = connect(process.argv[2]);
const code = readFileSync(new URL("../contracts/identity_verifier.py", import.meta.url), "utf8");
const { distribution, feeValue } = await client.estimateTransactionFees();
const hash = await client.deployContract({ code, args: [], leaderOnly: false, fees: { distribution, feeValue } });
console.log("transaction", hash);
const done = await new IdentityVerifier(client, "0x").wait(hash);
if (!done.ok) throw new Error(`deploy failed: ${done.status}`);
const tx: any = await client.getTransaction({ hash: hash as any });
console.log("contract", tx.data?.contract_address ?? tx.txDataDecoded?.contractAddress ?? tx.recipient);
