import { Pool } from "pg";

let pool;

export function getPool() {
  if (!pool) {
    if (!process.env.DATABASE_URL) {
      throw new Error("DATABASE_URL is not configured");
    }
    pool = new Pool({
      connectionString: process.env.DATABASE_URL,
      ssl: { rejectUnauthorized: false },
    });
  }
  return pool;
}

export function checkPin(req) {
  const requiredPin = process.env.ADMIN_PIN;
  if (!requiredPin) return true;
  const provided = req.headers.get("x-admin-pin") || "";
  return provided === requiredPin;
}
