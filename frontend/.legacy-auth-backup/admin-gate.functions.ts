import { createServerFn } from "@tanstack/react-start";
import { useSession } from "@tanstack/react-start/server";
import { createHash, timingSafeEqual } from "node:crypto";
import { adminCredentialsConfigured, identifierMatches } from "./admin-identifier";

type GateSession = { admin?: boolean };

function sessionConfig() {
  return {
    password: process.env["SESSION_SECRET"]!,
    name: "admin-gate",
    maxAge: 60 * 60 * 24 * 180,
    cookie: { httpOnly: true, secure: true, sameSite: "lax" as const, path: "/" },
  };
}

function matches(input: string, expected: string) {
  const a = createHash("sha256").update(input, "utf8").digest();
  const b = createHash("sha256").update(expected, "utf8").digest();
  return timingSafeEqual(a, b);
}

export const getAdminStatus = createServerFn({ method: "GET" }).handler(async () => {
  const session = await useSession<GateSession>(sessionConfig());
  return { unlocked: session.data.admin === true };
});

export const unlockAdmin = createServerFn({ method: "POST" })
  .inputValidator((d: { identifier: string; password: string }) => ({
    identifier: String(d?.identifier ?? "").slice(0, 256),
    password: String(d?.password ?? "").slice(0, 256),
  }))
  .handler(async ({ data }) => {
    const expected = process.env["ADMIN_PASSWORD"] ?? "";
    const expectedUser = process.env["ADMIN_USERNAME"] ?? "";
    const expectedEmail = process.env["ADMIN_EMAIL"] ?? "";
    if (!adminCredentialsConfigured(expectedUser, expectedEmail, expected)) {
      return { ok: false as const, reason: "notSet" as const };
    }
    const idOk = identifierMatches(data.identifier, expectedUser, expectedEmail);
    const passOk = matches(data.password, expected);
    if (!idOk || !passOk) return { ok: false as const, reason: "wrong" as const };
    const session = await useSession<GateSession>(sessionConfig());
    await session.update({ admin: true });
    return { ok: true as const };
  });

export const lockAdmin = createServerFn({ method: "POST" }).handler(async () => {
  const session = await useSession<GateSession>(sessionConfig());
  await session.clear();
  return { ok: true as const };
});
