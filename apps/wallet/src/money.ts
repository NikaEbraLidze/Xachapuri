import type { Currency } from "./types";

// GEL is tracked as integer tetri. 13,500 tetri = 135.00 GEL.
export function formatMinor(minor: number, currency: Currency = "GEL"): string {
  const major = minor / 100;
  const formatted = major.toLocaleString("en-GE", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${formatted} ${currency}`;
}

export function diffMinor(
  before: number,
  after: number
): { delta: number; percent: number } {
  const delta = after - before;
  const percent = before === 0 ? 0 : (delta / before) * 100;
  return { delta, percent };
}

export function parseGel(value: string): number | undefined {
  const match = /^(\d+)(?:[.,](\d{1,2}))?$/.exec(value.trim());
  if (!match) return;
  const minor = Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
  if (Number.isSafeInteger(minor) && minor > 0) return minor;
}
