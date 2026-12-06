import * as anchor from "@coral-xyz/anchor";
import {
  getAssociatedTokenAddressSync,
  TOKEN_PROGRAM_ID,
} from "@solana/spl-token";
import { Connection, Keypair, PublicKey, SystemProgram } from "@solana/web3.js";
import {
  computeAuditCommitment,
  deriveMandatePda,
  deriveOrderReceiptPda,
  deriveVaultPda,
  loadDotEnv,
  loadKeypairRequired,
  loadProgram,
  sha256Bytes,
} from "./common";

interface CliArgs {
  [key: string]: string;
}

function parseFlags(argv: string[]): CliArgs {
  const out: CliArgs = {};
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg.startsWith("--")) {
      const key = arg.slice(2);
      const val = argv[i + 1] && !argv[i + 1].startsWith("--") ? argv[++i] : "true";
      out[key] = val;
    }
  }
  return out;
}

async function main(): Promise<void> {
  loadDotEnv();
  const [command, ...rest] = process.argv.slice(2);
  const flags = parseFlags(rest);

  const rpcUrl = process.env.SOLANA_RPC_URL || "https://api.devnet.solana.com";
  const programIdStr = flags["program-id"] || process.env.SOLANA_PROGRAM_ID;
  if (!programIdStr) {
    throw new Error("SOLANA_PROGRAM_ID is required");
  }

  const connection = new Connection(rpcUrl, "finalized");
  if (await connection.getGenesisHash() !== "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG") {
    throw new Error("Only Solana Devnet is supported");
  }
  const programId = new PublicKey(programIdStr);

  if (command === "execute-payment" || command === "read-payment") {
    const mandateId = flags["mandate-id"] || "mandate-demo-001";
    const orderId = flags["order-id"];
    const amountMinor = Number(flags["amount-minor"]);
    const quoteDigest = flags["quote-digest"] || orderId;
    const mandateVersion = Number(flags["mandate-version"] || "1");
    const ownerPath =
      flags["owner-keypair"] ||
      process.env.SOLANA_OWNER_KEYPAIR_PATH ||
      "solana/keys/owner-keypair.json";
    const executorPath =
      flags["executor-keypair"] ||
      process.env.SOLANA_EXECUTOR_KEYPAIR_PATH ||
      "solana/keys/executor-keypair.json";
    const merchantStr = flags["merchant"] || process.env.SOLANA_MERCHANT_PUBKEY;
    const mintStr = flags["mint"] || process.env.SOLANA_TEST_MINT;

    if (!orderId || !Number.isInteger(amountMinor) || amountMinor <= 0) {
      throw new Error("--order-id and positive integer --amount-minor are required");
    }
    if (!merchantStr || !mintStr) {
      throw new Error("SOLANA_MERCHANT_PUBKEY and SOLANA_TEST_MINT are required");
    }

    const owner = command === "read-payment" && flags["owner"]
      ? {publicKey: new PublicKey(flags["owner"])} : loadKeypairRequired(ownerPath);
    const executor = command === "read-payment" ? Keypair.generate() : loadKeypairRequired(executorPath);
    const merchant = new PublicKey(merchantStr);
    const mint = new PublicKey(mintStr);
    const program = loadProgram(connection, executor, programIdStr);

    const [mandatePda] = deriveMandatePda(programId, owner.publicKey, mandateId);
    const [vaultPda] = deriveVaultPda(programId, mandatePda);
    const [orderReceiptPda] = deriveOrderReceiptPda(programId, mandatePda, orderId);
    const merchantAta = getAssociatedTokenAddressSync(mint, merchant);

    const orderIdHash = sha256Bytes(orderId);
    const auditCommitment = computeAuditCommitment(
      orderId,
      quoteDigest,
      mandateVersion
    );

    const mandate: any = await (program.account as any).mandate.fetch(mandatePda);
    if (Number(mandate.version) !== mandateVersion) throw new Error("Mandate version mismatch");
    if (command === "read-payment") {
      const receipt: any = await (program.account as any).orderReceipt.fetchNullable(orderReceiptPda);
      if (!receipt) { process.stdout.write(JSON.stringify({found:false})+"\n"); return; }
      if (!receipt.merchant.equals(merchant) || !receipt.mint.equals(mint)
          || receipt.amountMinor.toString() !== String(amountMinor)
          || !Buffer.from(receipt.auditCommitment).equals(auditCommitment)) {
        throw new Error("On-chain receipt does not match this order");
      }
      const signatures = await connection.getSignaturesForAddress(orderReceiptPda, {limit:10}, "finalized");
      const transaction = signatures.find(s => !s.err);
      if (!transaction) throw new Error("No finalized receipt signature found");
      process.stdout.write(JSON.stringify({found:true, signature:transaction.signature,
        mandate_pda:mandatePda.toBase58(), order_receipt_pda:orderReceiptPda.toBase58(),
        merchant:merchant.toBase58(), mint:mint.toBase58(), amount_minor:amountMinor,
        audit_commitment:auditCommitment.toString("hex")})+"\n"); return;
    }

    const signature = await program.methods
      .executePayment(
        Array.from(orderIdHash),
        new anchor.BN(amountMinor),
        Array.from(auditCommitment)
      )
      .accounts({
        executor: executor.publicKey,
        mandate: mandatePda,
        merchant,
        mint,
        vault: vaultPda,
        merchantTokenAccount: merchantAta,
        orderReceipt: orderReceiptPda,
        systemProgram: SystemProgram.programId,
        tokenProgram: TOKEN_PROGRAM_ID,
      })
      .signers([executor])
      .rpc({ commitment: "finalized" });

    await connection.confirmTransaction(signature, "finalized");

    process.stdout.write(
      JSON.stringify({
        ok: true,
        order_id: orderId,
        mandate_pda: mandatePda.toBase58(),
        order_receipt_pda: orderReceiptPda.toBase58(),
        signature,
        merchant: merchant.toBase58(),
        mint: mint.toBase58(),
        amount_minor: amountMinor,
        audit_commitment: auditCommitment.toString("hex"),
      }) + "\n"
    );
    return;
  }

  if (command === "revoke-mandate") {
    const mandateId = flags["mandate-id"] || "mandate-demo-001";
    const ownerPath =
      flags["owner-keypair"] ||
      process.env.SOLANA_OWNER_KEYPAIR_PATH ||
      "solana/keys/owner-keypair.json";
    const owner = loadKeypairRequired(ownerPath);
    const program = loadProgram(connection, owner, programIdStr);
    const [mandatePda] = deriveMandatePda(programId, owner.publicKey, mandateId);

    const signature = await program.methods
      .revokeMandate()
      .accounts({
        owner: owner.publicKey,
        mandate: mandatePda,
      })
      .signers([owner])
      .rpc({ commitment: "finalized" });

    await connection.confirmTransaction(signature, "finalized");

    process.stdout.write(
      JSON.stringify({
        ok: true,
        mandate_id: mandateId,
        mandate_pda: mandatePda.toBase58(),
        signature,
        revoked: true,
      }) + "\n"
    );
    return;
  }

  throw new Error(`Unknown command: ${command}`);
}

main().catch((err) => {
  process.stderr.write(
    JSON.stringify({
      ok: false,
      error: err instanceof Error ? err.message : String(err),
    }) + "\n"
  );
  process.exit(1);
});
