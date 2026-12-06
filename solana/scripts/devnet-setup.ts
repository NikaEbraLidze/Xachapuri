import * as anchor from "@coral-xyz/anchor";
import {
  createMint,
  getOrCreateAssociatedTokenAccount,
  mintTo,
  TOKEN_PROGRAM_ID,
} from "@solana/spl-token";
import {
  Connection,
  LAMPORTS_PER_SOL,
  PublicKey,
  SystemProgram,
  SYSVAR_RENT_PUBKEY,
} from "@solana/web3.js";
import {
  deriveMandatePda,
  deriveVaultPda,
  loadDotEnv,
  loadOrCreateKeypair,
  loadProgram,
  sha256Bytes,
} from "./common";

async function ensureSol(
  connection: Connection,
  pubkey: PublicKey,
  label: string,
  minSol = 0.03
): Promise<void> {
  const balance = await connection.getBalance(pubkey);
  const sol = balance / LAMPORTS_PER_SOL;
  console.log(`${label} (${pubkey.toBase58()}): ${sol.toFixed(4)} SOL`);
  if (sol < minSol) {
    console.log(`Requesting Devnet airdrop for ${label}...`);
    try {
      const sig = await connection.requestAirdrop(pubkey, LAMPORTS_PER_SOL);
      await connection.confirmTransaction(sig, "confirmed");
    } catch (err) {
      throw new Error(
        `Airdrop failed for ${label} (${pubkey.toBase58()}). Fund it via https://faucet.solana.com/ and re-run. Details: ${String(err)}`
      );
    }
  }
}

async function main(): Promise<void> {
  loadDotEnv();
  const rpcUrl = process.env.SOLANA_RPC_URL || "https://api.devnet.solana.com";
  const programIdStr = process.env.SOLANA_PROGRAM_ID;
  if (!programIdStr) {
    throw new Error(
      "Set SOLANA_PROGRAM_ID in .env (after `anchor deploy --provider.cluster devnet`)."
    );
  }

  const connection = new Connection(rpcUrl, "confirmed");
  const programId = new PublicKey(programIdStr);

  const owner = loadOrCreateKeypair(
    process.env.SOLANA_OWNER_KEYPAIR_PATH || "solana/keys/owner-keypair.json"
  );
  const executor = loadOrCreateKeypair(
    process.env.SOLANA_EXECUTOR_KEYPAIR_PATH || "solana/keys/executor-keypair.json"
  );
  const merchant = loadOrCreateKeypair("solana/keys/merchant-keypair.json");

  if (await connection.getGenesisHash() !== "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG") {
    throw new Error("Only Solana Devnet is supported");
  }
  await ensureSol(connection, owner.publicKey, "Owner", 0.03);
  await ensureSol(connection, executor.publicKey, "Executor", 0.01);

  console.log("Creating test SPL mint (decimals = 2, matching integer tetri)...");
  const mint = await createMint(connection, owner, owner.publicKey, null, 2);

  const ownerAta = await getOrCreateAssociatedTokenAccount(
    connection,
    owner,
    mint,
    owner.publicKey
  );
  const merchantAta = await getOrCreateAssociatedTokenAccount(
    connection,
    owner,
    mint,
    merchant.publicKey
  );

  // Mint 1000.00 test tokens (100_000 minor units) to owner.
  await mintTo(connection, owner, mint, ownerAta.address, owner, 100_000);

  const mandateId = `mandate-demo-${Date.now()}`;
  const [mandatePda] = deriveMandatePda(programId, owner.publicKey, mandateId);
  const [vaultPda] = deriveVaultPda(programId, mandatePda);
  const program = loadProgram(connection, owner, programIdStr);

  const expiresAt = Math.floor(Date.now() / 1000) + 86_400 * 7; // +7 days
  const maxOrderMinor = 15_000; // 150.00
  const dailyLimitMinor = 45_000; // 450.00 (3 orders/day)
  const fundAmountMinor = 50_000; // 500.00

  await program.methods
    .createMandate(
      Array.from(sha256Bytes(mandateId)),
      executor.publicKey,
      merchant.publicKey,
      new anchor.BN(maxOrderMinor),
      new anchor.BN(dailyLimitMinor),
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
    .rpc({ commitment: "finalized" });

  await program.methods
    .fundVault(new anchor.BN(fundAmountMinor))
    .accounts({
      owner: owner.publicKey,
      mandate: mandatePda,
      mint,
      ownerTokenAccount: ownerAta.address,
      vault: vaultPda,
      tokenProgram: TOKEN_PROGRAM_ID,
    })
    .signers([owner])
    .rpc({ commitment: "finalized" });

  console.log("\n=== Devnet Setup Complete ===");
  console.log("Copy these values into .env:");
  console.log(`SOLANA_PROGRAM_ID=${programId.toBase58()}`);
  console.log(`SOLANA_TEST_MINT=${mint.toBase58()}`);
  console.log(`SOLANA_MERCHANT_PUBKEY=${merchant.publicKey.toBase58()}`);
  console.log(`SOLANA_MANDATE_ID=${mandateId}`);
  console.log(`SOLANA_MANDATE_PDA=${mandatePda.toBase58()}`);
  console.log(`SOLANA_VAULT_PDA=${vaultPda.toBase58()}`);
  console.log(`SOLANA_MERCHANT_ATA=${merchantAta.address.toBase58()}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
