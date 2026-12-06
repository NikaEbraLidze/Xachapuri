import crypto from "crypto";
import fs from "fs";
import path from "path";
import * as anchor from "@coral-xyz/anchor";
import { Connection, Keypair, PublicKey } from "@solana/web3.js";

export const SOLANA_ROOT = path.resolve(__dirname, "..");
export const KEYS_DIR = path.join(SOLANA_ROOT, "keys");
export const EVIDENCE_DIR = path.join(SOLANA_ROOT, "evidence");

export function sha256Bytes(input: string): Buffer {
  return crypto.createHash("sha256").update(input, "utf8").digest();
}

export function computeAuditCommitment(
  orderId: string,
  quoteDigest: string,
  mandateVersion: number
): Buffer {
  const payload = `${orderId}|${quoteDigest}|${mandateVersion}`;
  return crypto.createHash("sha256").update(payload, "utf8").digest();
}

export function loadOrCreateKeypair(filePath: string): Keypair {
  const resolved = path.isAbsolute(filePath)
    ? filePath
    : path.resolve(SOLANA_ROOT, "..", filePath);
  if (fs.existsSync(resolved)) {
    const raw = JSON.parse(fs.readFileSync(resolved, "utf8")) as number[];
    return Keypair.fromSecretKey(Uint8Array.from(raw));
  }
  fs.mkdirSync(path.dirname(resolved), { recursive: true });
  const kp = Keypair.generate();
  fs.writeFileSync(resolved, JSON.stringify(Array.from(kp.secretKey)), {
    mode: 0o600,
  });
  return kp;
}

export function loadKeypairRequired(filePath: string): Keypair {
  const resolved = path.isAbsolute(filePath)
    ? filePath
    : path.resolve(SOLANA_ROOT, "..", filePath);
  if (!fs.existsSync(resolved)) {
    throw new Error(`Keypair file not found: ${resolved}`);
  }
  const raw = JSON.parse(fs.readFileSync(resolved, "utf8")) as number[];
  return Keypair.fromSecretKey(Uint8Array.from(raw));
}

export function deriveMandatePda(
  programId: PublicKey,
  owner: PublicKey,
  mandateId: string
): [PublicKey, number] {
  return PublicKey.findProgramAddressSync(
    [Buffer.from("mandate"), owner.toBuffer(), sha256Bytes(mandateId)],
    programId
  );
}

export function deriveVaultPda(
  programId: PublicKey,
  mandatePda: PublicKey
): [PublicKey, number] {
  return PublicKey.findProgramAddressSync(
    [Buffer.from("vault"), mandatePda.toBuffer()],
    programId
  );
}

export function deriveOrderReceiptPda(
  programId: PublicKey,
  mandatePda: PublicKey,
  orderId: string
): [PublicKey, number] {
  return PublicKey.findProgramAddressSync(
    [Buffer.from("order"), mandatePda.toBuffer(), sha256Bytes(orderId)],
    programId
  );
}

export function loadProgram(
  connection: Connection,
  payer: Keypair,
  programIdStr: string
): anchor.Program {
  const builtIdlPath = path.join(SOLANA_ROOT, "target", "idl", "gaia_mandate.json");
  const checkedInIdlPath = path.join(SOLANA_ROOT, "idl", "gaia_mandate.json");
  const idlPath = fs.existsSync(builtIdlPath) ? builtIdlPath : checkedInIdlPath;
  if (!fs.existsSync(idlPath)) {
    throw new Error(
      `Anchor IDL not found at ${builtIdlPath} or ${checkedInIdlPath}.`
    );
  }
  const idl = JSON.parse(fs.readFileSync(idlPath, "utf8"));
  idl.address = programIdStr;
  const wallet = new anchor.Wallet(payer);
  const provider = new anchor.AnchorProvider(connection, wallet, {
    commitment: "confirmed",
    preflightCommitment: "confirmed",
  });
  return new anchor.Program(idl as anchor.Idl, provider);
}

export function loadDotEnv(): void {
  const envPath = path.resolve(SOLANA_ROOT, "..", ".env");
  if (!fs.existsSync(envPath)) {
    return;
  }
  const lines = fs.readFileSync(envPath, "utf8").split(/\r?\n/);
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const idx = trimmed.indexOf("=");
    if (idx === -1) continue;
    const key = trimmed.slice(0, idx).trim();
    const val = trimmed.slice(idx + 1).trim();
    if (!(key in process.env) || process.env[key] === "") {
      process.env[key] = val;
    }
  }
}
