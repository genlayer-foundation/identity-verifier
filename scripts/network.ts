// The networks the scripts know, and a client signing with the key in PRIVATE_KEY.
import { createAccount, createClient } from "genlayer-js";
import { studioDevnet, testnetClarke } from "genlayer-js/chains";

const NETWORKS = { "studio-dev": studioDevnet, clarke: testnetClarke };

export function connect(name = "") {
  const chain = NETWORKS[name as keyof typeof NETWORKS];
  if (!chain) throw new Error(`network must be one of: ${Object.keys(NETWORKS).join(", ")}`);
  const key = process.env.PRIVATE_KEY?.trim();
  if (!key) throw new Error("set PRIVATE_KEY");
  const account = createAccount((key.startsWith("0x") ? key : `0x${key}`) as `0x${string}`);
  return { account, client: createClient({ chain, account }) };
}
