import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export const usd = (v: number | null | undefined) =>
  v == null ? "—" : "$" + (v < 0.01 && v > 0 ? v.toFixed(4) : v.toFixed(2))

export const num = (v: number | null | undefined) => (v == null ? "—" : v.toLocaleString())

export const pct = (done: number, total: number) => (total ? Math.round((100 * done) / total) : 0)
