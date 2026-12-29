// Link the wallet in PRIVATE_KEY to an account:
//   node scripts/verify.ts clarke <contract> x example                              prints the line to publish
//   node scripts/verify.ts clarke <contract> x example https://x.com/.../status/1   checks it
//   node scripts/verify.ts clarke <contract> web example.com --check                checks it (dns and web need no link)
// Set SCOPE to bind the line to one thing, such as a token.
import { IdentityVerifier, instructions, statement } from "../src/index.ts";
import { connect } from "./network.ts";

const [network, contract, kind, identity, proof] = process.argv.slice(2);
if (!contract || !kind || !identity) throw new Error("usage: verify.ts <network> <contract> <kind> <identity> [post link | --check]");
const scope = process.env.SCOPE ?? "";
const { account, client } = connect(network);
const verifier = new IdentityVerifier(client, contract);
if (!proof) {
  console.log(instructions(kind, identity, statement(account.address, scope)));
} else {
  const hash = await verifier.verify(kind, identity, proof === "--check" ? "" : proof, scope);
  console.log("transaction", hash);
  console.log(await verifier.wait(hash));
  console.log(await verifier.links(account.address, scope));
}
