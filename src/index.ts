import type { createClient } from "genlayer-js";

export type Client = ReturnType<typeof createClient>;
type Hex = `0x${string}`;
type Hash = Parameters<Client["getTransaction"]>[0]["hash"];

/** The checks this version ships with. A contract with more checks accepts more: see config() on the contract. */
export type Kind = "x" | "dns" | "web" | (string & {});

export interface Link {
  kind: Kind;
  identity: string;
  wallet: string;
  scope: string;
  proof: string;
  state: "verified" | "expired" | "revoked";
  verified: boolean;
  /** Unix seconds. */
  verified_at: number;
  checked_at: number;
  valid_until: number;
}

/** The scope for one token: the published line then names the token too. */
export const tokenScope = (chainId: number, token: string) => `eip155:${chainId}:${token.toLowerCase()}`;

/** Opens X with the text already written, for the user to post. */
export const postLink = (text: string) => `https://x.com/intent/post?text=${encodeURIComponent(text)}`;

const DONE = ["ACCEPTED", "FINALIZED"];
const DEAD = ["UNDETERMINED", "CANCELED", "LEADER_TIMEOUT", "VALIDATORS_TIMEOUT"];

export class IdentityVerifier {
  readonly client: Client;
  readonly address: Hex;

  constructor(client: Client, address: string) {
    this.client = client;
    this.address = address as Hex;
  }

  /** Every account linked to a wallet, for one scope. Show only the ones with `verified: true`. */
  async links(wallet: string, scope = ""): Promise<Link[]> {
    return (await this.read("links", [wallet, scope])) as Link[];
  }

  /** What the account must publish, and where, in words you can show the user. */
  async instructions(kind: Kind, identity: string, wallet: string, scope = ""): Promise<{ text: string; place: string }> {
    return (await this.read("instructions", [kind, identity, wallet, scope])) as { text: string; place: string };
  }

  async isVerified(kind: Kind, identity: string, wallet: string, scope = ""): Promise<boolean> {
    return (await this.read("is_verified", [kind, identity, wallet, scope])) as boolean;
  }

  /** Sent by the wallet being linked, after the text is published. `proof` is the post's link for "x", else empty. */
  verify(kind: Kind, identity: string, proof = "", scope = ""): Promise<string> {
    return this.write("verify", [kind, identity, proof, scope]);
  }

  /** Read the proof again to renew the link, or revoke it if the proof is gone. Any wallet may send this. */
  recheck(link: Pick<Link, "kind" | "identity" | "wallet" | "scope">): Promise<string> {
    return this.write("recheck", [link.kind, link.identity, link.wallet, link.scope]);
  }

  /** Remove one of the sender's own links. */
  unlink(kind: Kind, identity: string, scope = ""): Promise<string> {
    return this.write("unlink", [kind, identity, scope]);
  }

  /**
   * Wait until validators have decided. `ok: false` means the transaction ran and changed nothing: for verify(), the
   * text was not found.
   */
  async wait(hash: string, { timeoutMs = 300_000, everyMs = 5_000 } = {}): Promise<{ ok: boolean; status: string }> {
    const end = Date.now() + timeoutMs;
    for (;;) {
      const tx = await this.client.getTransaction({ hash: hash as Hash }).catch(() => undefined);
      const status = String(tx?.statusName ?? "");
      if (DONE.includes(status)) return { ok: tx?.txExecutionResultName === "FINISHED_WITH_RETURN", status };
      if (DEAD.includes(status)) return { ok: false, status };
      if (Date.now() > end) throw new Error(`no decision on ${hash} yet (${status || "not found"})`);
      await new Promise((r) => setTimeout(r, everyMs));
    }
  }

  private async read(functionName: string, args: string[]): Promise<unknown> {
    return this.client.readContract({ address: this.address, functionName, args, jsonSafeReturn: true });
  }

  private async write(functionName: string, args: string[]): Promise<string> {
    const { distribution, feeValue } = await this.client.estimateTransactionFees();
    return this.client.writeContract({ address: this.address, functionName, args, value: 0n, fees: { distribution, feeValue } });
  }
}
