import * as anchor from "@coral-xyz/anchor";
import {
  createMint,
  getAccount,
  getOrCreateAssociatedTokenAccount,
  mintTo,
  TOKEN_PROGRAM_ID,
} from "@solana/spl-token";
import {
  Keypair,
  LAMPORTS_PER_SOL,
  PublicKey,
  SystemProgram,
  SYSVAR_RENT_PUBKEY,
} from "@solana/web3.js";
import { expect } from "chai";
import {
  computeAuditCommitment,
  deriveMandatePda,
  deriveOrderReceiptPda,
  deriveVaultPda,
  sha256Bytes,
} from "../scripts/common";

describe("gaia_mandate", () => {
  const provider = anchor.AnchorProvider.env();
  anchor.setProvider(provider);

  const program = anchor.workspace.GaiaMandate as anchor.Program;
  const connection = provider.connection;

  const owner = Keypair.generate();
  const executor = Keypair.generate();
  const merchant = Keypair.generate();

  let mint: PublicKey;
  let ownerAta: PublicKey;
  let merchantAta: PublicKey;

  const mandateId = "mandate-test-001";
  let mandatePda: PublicKey;
  let vaultPda: PublicKey;

  before(async () => {
    for (const kp of [owner, executor]) {
      const sig = await connection.requestAirdrop(
        kp.publicKey,
        2 * LAMPORTS_PER_SOL
      );
      await connection.confirmTransaction(sig, "confirmed");
    }

    mint = await createMint(connection, owner, owner.publicKey, null, 2);
    ownerAta = (
      await getOrCreateAssociatedTokenAccount(
        connection,
        owner,
        mint,
        owner.publicKey
      )
    ).address;
    merchantAta = (
      await getOrCreateAssociatedTokenAccount(
        connection,
        owner,
        mint,
        merchant.publicKey
      )
    ).address;

    await mintTo(connection, owner, mint, ownerAta, owner, 100_000);

    [mandatePda] = deriveMandatePda(program.programId, owner.publicKey, mandateId);
    [vaultPda] = deriveVaultPda(program.programId, mandatePda);
  });

  it("creates and funds a mandate vault", async () => {
    const expiresAt = Math.floor(Date.now() / 1000) + 3600;
    await program.methods
      .createMandate(
        Array.from(sha256Bytes(mandateId)),
        executor.publicKey,
        merchant.publicKey,
        new anchor.BN(15_000),
        new anchor.BN(25_000),
        new anchor.BN(expiresAt)
      )
      .accounts({
        owner: owner.publicKey,
        mint,
        mandate: mandatePda,
        vault: vaultPda,
        systemProgram: SystemProgram.programId,
        tokenProgram: TOKEN_PROGRAM_ID,
        rent: SYSVAR_RENT_PUBKEY,
      })
      .signers([owner])
      .rpc();

    await program.methods
      .fundVault(new anchor.BN(50_000))
      .accounts({
        owner: owner.publicKey,
        mandate: mandatePda,
        mint,
        ownerTokenAccount: ownerAta,
        vault: vaultPda,
        tokenProgram: TOKEN_PROGRAM_ID,
      })
      .signers([owner])
      .rpc();

    const vaultAccount = await getAccount(connection, vaultPda);
    expect(Number(vaultAccount.amount)).to.equal(50_000);
  });

  it("executes a valid payment and blocks replay and over-limit orders", async () => {
    const orderId = "order-test-001";
    const [receiptPda] = deriveOrderReceiptPda(
      program.programId,
      mandatePda,
      orderId
    );
    const commitment = computeAuditCommitment(orderId, "quote-001", 1);

    await program.methods
      .executePayment(
        Array.from(sha256Bytes(orderId)),
        new anchor.BN(13_500),
        Array.from(commitment)
      )
      .accounts({
        executor: executor.publicKey,
        mandate: mandatePda,
        merchant: merchant.publicKey,
        mint,
        vault: vaultPda,
        merchantTokenAccount: merchantAta,
        orderReceipt: receiptPda,
        systemProgram: SystemProgram.programId,
        tokenProgram: TOKEN_PROGRAM_ID,
      })
      .signers([executor])
      .rpc();

    const merchantAfter = await getAccount(connection, merchantAta);
    expect(Number(merchantAfter.amount)).to.equal(13_500);

    // Replay same order_id must fail
    let replayFailed = false;
    try {
      await program.methods
        .executePayment(
          Array.from(sha256Bytes(orderId)),
          new anchor.BN(1_000),
          Array.from(commitment)
        )
        .accounts({
          executor: executor.publicKey,
          mandate: mandatePda,
          merchant: merchant.publicKey,
          mint,
          vault: vaultPda,
          merchantTokenAccount: merchantAta,
          orderReceipt: receiptPda,
          systemProgram: SystemProgram.programId,
          tokenProgram: TOKEN_PROGRAM_ID,
        })
        .signers([executor])
        .rpc();
    } catch {
      replayFailed = true;
    }
    expect(replayFailed).to.equal(true);

    // Over-limit order must fail
    const overOrderId = "order-test-over";
    const [overReceiptPda] = deriveOrderReceiptPda(
      program.programId,
      mandatePda,
      overOrderId
    );
    let overFailed = false;
    try {
      await program.methods
        .executePayment(
          Array.from(sha256Bytes(overOrderId)),
          new anchor.BN(16_000),
          Array.from(commitment)
        )
        .accounts({
          executor: executor.publicKey,
          mandate: mandatePda,
          merchant: merchant.publicKey,
          mint,
          vault: vaultPda,
          merchantTokenAccount: merchantAta,
          orderReceipt: overReceiptPda,
          systemProgram: SystemProgram.programId,
          tokenProgram: TOKEN_PROGRAM_ID,
        })
        .signers([executor])
        .rpc();
    } catch {
      overFailed = true;
    }
    expect(overFailed).to.equal(true);
    expect(Number((await getAccount(connection, merchantAta)).amount)).to.equal(
      13_500
    );
  });

  it("enforces daily limit and blocks orders after revocation", async () => {
    // 13_500 already spent today; daily_limit = 25_000 -> 12_000 exceeds daily limit
    const dailyOverId = "order-test-daily-over";
    const [dailyOverPda] = deriveOrderReceiptPda(
      program.programId,
      mandatePda,
      dailyOverId
    );
    let dailyOverFailed = false;
    try {
      await program.methods
        .executePayment(
          Array.from(sha256Bytes(dailyOverId)),
          new anchor.BN(12_000),
          Array.from(computeAuditCommitment(dailyOverId, "q-daily", 1))
        )
        .accounts({
          executor: executor.publicKey,
          mandate: mandatePda,
          merchant: merchant.publicKey,
          mint,
          vault: vaultPda,
          merchantTokenAccount: merchantAta,
          orderReceipt: dailyOverPda,
          systemProgram: SystemProgram.programId,
          tokenProgram: TOKEN_PROGRAM_ID,
        })
        .signers([executor])
        .rpc();
    } catch {
      dailyOverFailed = true;
    }
    expect(dailyOverFailed).to.equal(true);

    // Revoke mandate
    await program.methods
      .revokeMandate()
      .accounts({
        owner: owner.publicKey,
        mandate: mandatePda,
      })
      .signers([owner])
      .rpc();

    const postRevokeId = "order-test-revoked";
    const [postRevokePda] = deriveOrderReceiptPda(
      program.programId,
      mandatePda,
      postRevokeId
    );
    let postRevokeFailed = false;
    try {
      await program.methods
        .executePayment(
          Array.from(sha256Bytes(postRevokeId)),
          new anchor.BN(1_000),
          Array.from(computeAuditCommitment(postRevokeId, "q-revoked", 1))
        )
        .accounts({
          executor: executor.publicKey,
          mandate: mandatePda,
          merchant: merchant.publicKey,
          mint,
          vault: vaultPda,
          merchantTokenAccount: merchantAta,
          orderReceipt: postRevokePda,
          systemProgram: SystemProgram.programId,
          tokenProgram: TOKEN_PROGRAM_ID,
        })
        .signers([executor])
        .rpc();
    } catch {
      postRevokeFailed = true;
    }
    expect(postRevokeFailed).to.equal(true);
    expect(Number((await getAccount(connection, merchantAta)).amount)).to.equal(
      13_500
    );
  });
});
