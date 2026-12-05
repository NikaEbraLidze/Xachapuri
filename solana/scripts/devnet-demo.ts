import fs from "fs";
import path from "path";
import * as anchor from "@coral-xyz/anchor";
import {
  getAccount,
  getAssociatedTokenAddressSync,
  TOKEN_PROGRAM_ID,
} from "@solana/spl-token";
import { Connection, PublicKey, SystemProgram } from "@solana/web3.js";
import {
  computeAuditCommitment,
  deriveMandatePda,
  deriveOrderReceiptPda,
  deriveVaultPda,
  EVIDENCE_DIR,
  loadDotEnv,
  loadKeypairRequired,
  loadProgram,
  sha256Bytes,
} from "./common";

async function main(): Promise<void> {
  loadDotEnv();
  const rpcUrl = process.env.SOLANA_RPC_URL || "https://api.devnet.solana.com";
  const programIdStr = process.env.SOLANA_PROGRAM_ID;
  const mintStr = process.env.SOLANA_TEST_MINT;
  const merchantStr = process.env.SOLANA_MERCHANT_PUBKEY;
  const mandateId = process.env.SOLANA_MANDATE_ID;

  if (!programIdStr || !mintStr || !merchantStr || !mandateId) {
    throw new Error(
      "Missing SOLANA_PROGRAM_ID, SOLANA_TEST_MINT, SOLANA_MERCHANT_PUBKEY, or SOLANA_MANDATE_ID in .env"
    );
  }

  const connection = new Connection(rpcUrl, "finalized");
  const programId = new PublicKey(programIdStr);
  const mint = new PublicKey(mintStr);
  const merchant = new PublicKey(merchantStr);

  const owner = loadKeypairRequired(
    process.env.SOLANA_OWNER_KEYPAIR_PATH || "solana/keys/owner-keypair.json"
  );
  const executor = loadKeypairRequired(
    process.env.SOLANA_EXECUTOR_KEYPAIR_PATH || "solana/keys/executor-keypair.json"
  );

  const [mandatePda] = deriveMandatePda(programId, owner.publicKey, mandateId);
  const [vaultPda] = deriveVaultPda(programId, mandatePda);
  const merchantAta = getAssociatedTokenAddressSync(mint, merchant);

  const executorProgram = loadProgram(connection, executor, programIdStr);
  const ownerProgram = loadProgram(connection, owner, programIdStr);

  const getMerchantBalance = async (): Promise<number> => {
    const acc = await getAccount(connection, merchantAta, "finalized");
    return Number(acc.amount);
  };

  const initialBalance = await getMerchantBalance();
  console.log(`Initial merchant balance: ${initialBalance} minor units`);

  // 1. Valid purchase: 13,500 minor units (135.00 test tokens)
  const validOrderId = `order-ssd-valid-${Date.now()}`;
  const [validReceiptPda] = deriveOrderReceiptPda(
    programId,
    mandatePda,
    validOrderId
  );
  const validCommitment = computeAuditCommitment(
    validOrderId,
    "quote-demo-001",
    1
  );

  const validSig = await executorProgram.methods
    .executePayment(
      Array.from(sha256Bytes(validOrderId)),
      new anchor.BN(13_500),
      Array.from(validCommitment)
    )
    .accounts({
      executor: executor.publicKey,
      mandate: mandatePda,
      merchant,
      mint,
      vault: vaultPda,
      merchantTokenAccount: merchantAta,
      orderReceipt: validReceiptPda,
      systemProgram: SystemProgram.programId,
      tokenProgram: TOKEN_PROGRAM_ID,
    })
    .signers([executor])
    .rpc({ commitment: "finalized" });

  await connection.confirmTransaction(validSig, "finalized");
  const afterValidBalance = await getMerchantBalance();
  console.log(
    `[PASS] Valid purchase finalized: sig=${validSig}, merchant balance=${afterValidBalance} (+${afterValidBalance - initialBalance})`
  );

  // 2. Over-limit purchase: 16,000 > 15,000 max_order_minor
  const overLimitOrderId = `order-ssd-over-${Date.now()}`;
  const [overReceiptPda] = deriveOrderReceiptPda(
    programId,
    mandatePda,
    overLimitOrderId
  );
  let overLimitRejected = false;
  try {
    await executorProgram.methods
      .executePayment(
        Array.from(sha256Bytes(overLimitOrderId)),
        new anchor.BN(16_000),
        Array.from(computeAuditCommitment(overLimitOrderId, "quote-over", 1))
      )
      .accounts({
        executor: executor.publicKey,
        mandate: mandatePda,
        merchant,
        mint,
        vault: vaultPda,
        merchantTokenAccount: merchantAta,
        orderReceipt: overReceiptPda,
        systemProgram: SystemProgram.programId,
        tokenProgram: TOKEN_PROGRAM_ID,
      })
      .signers([executor])
      .rpc();
  } catch (err) {
    overLimitRejected = true;
    console.log(`[PASS] Over-limit purchase rejected: ${String(err).slice(0, 140)}`);
  }
  if (!overLimitRejected) {
    throw new Error("Over-limit purchase unexpectedly succeeded");
  }
  const afterOverLimitBalance = await getMerchantBalance();

  // 3. Revoke mandate and verify next valid-sized order is rejected
  const revokeSig = await ownerProgram.methods
    .revokeMandate()
    .accounts({
      owner: owner.publicKey,
      mandate: mandatePda,
    })
    .signers([owner])
    .rpc({ commitment: "finalized" });
  await connection.confirmTransaction(revokeSig, "finalized");
  console.log(`[PASS] Mandate revoked: sig=${revokeSig}`);

  const postRevokeOrderId = `order-ssd-revoked-${Date.now()}`;
  const [postRevokeReceiptPda] = deriveOrderReceiptPda(
    programId,
    mandatePda,
    postRevokeOrderId
  );
  let postRevokeRejected = false;
  try {
    await executorProgram.methods
      .executePayment(
        Array.from(sha256Bytes(postRevokeOrderId)),
        new anchor.BN(5_000),
        Array.from(computeAuditCommitment(postRevokeOrderId, "quote-post", 1))
      )
      .accounts({
        executor: executor.publicKey,
        mandate: mandatePda,
        merchant,
        mint,
        vault: vaultPda,
        merchantTokenAccount: merchantAta,
        orderReceipt: postRevokeReceiptPda,
        systemProgram: SystemProgram.programId,
        tokenProgram: TOKEN_PROGRAM_ID,
      })
      .signers([executor])
      .rpc();
  } catch (err) {
    postRevokeRejected = true;
    console.log(
      `[PASS] Post-revocation purchase rejected: ${String(err).slice(0, 140)}`
    );
  }
  if (!postRevokeRejected) {
    throw new Error("Post-revocation purchase unexpectedly succeeded");
  }
  const finalBalance = await getMerchantBalance();

  fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
  const trace = {
    network: "devnet",
    program_id: programIdStr,
    mint: mintStr,
    mandate_id: mandateId,
    mandate_pda: mandatePda.toBase58(),
    merchant: merchantStr,
    initial_merchant_balance_minor: initialBalance,
    valid_purchase: {
      order_id: validOrderId,
      amount_minor: 13_500,
      signature: validSig,
      order_receipt_pda: validReceiptPda.toBase58(),
      merchant_balance_after_minor: afterValidBalance,
    },
    over_limit_attempt: {
      order_id: overLimitOrderId,
      amount_minor: 16_000,
      rejected: overLimitRejected,
      merchant_balance_after_minor: afterOverLimitBalance,
    },
    revocation: {
      signature: revokeSig,
    },
    post_revocation_attempt: {
      order_id: postRevokeOrderId,
      amount_minor: 5_000,
      rejected: postRevokeRejected,
      merchant_balance_after_minor: finalBalance,
    },
  };
  const outPath = path.join(EVIDENCE_DIR, "devnet-trace.json");
  fs.writeFileSync(outPath, JSON.stringify(trace, null, 2));
  console.log(`Saved Devnet trace to ${outPath}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
