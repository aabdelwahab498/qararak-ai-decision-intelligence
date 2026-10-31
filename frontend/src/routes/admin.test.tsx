import { describe, expect, it, vi, beforeEach } from "vitest";

const mocks = vi.hoisted(() => ({
  getUnifiedAdminStatus: vi.fn(),
}));

vi.mock("@/lib/admin-auth.functions", () => ({
  getUnifiedAdminStatus: mocks.getUnifiedAdminStatus,
}));

vi.mock("@tanstack/react-router", () => ({
  createFileRoute: () => (options: unknown) => ({
    options,
  }),
  Outlet: () => null,
  redirect: (options: unknown) => ({
    type: "redirect",
    ...options as object,
  }),
}));

import { Route } from "./admin";

const beforeLoad = (
  Route as unknown as {
    options: {
      beforeLoad: () => Promise<void>;
    };
  }
).options.beforeLoad;

describe("Unified Admin RBAC", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("allows administrator", async () => {
    mocks.getUnifiedAdminStatus.mockResolvedValue({
      authenticated: true,
      authorized: true,
      role: "administrator",
    });

    await expect(beforeLoad()).resolves.toBeUndefined();
  });

  it("rejects analyst", async () => {
    mocks.getUnifiedAdminStatus.mockResolvedValue({
      authenticated: true,
      authorized: false,
      role: "analyst",
    });

    await expect(beforeLoad()).rejects.toThrow(
      "403 Forbidden"
    );
  });

  it("rejects reviewer", async () => {
    mocks.getUnifiedAdminStatus.mockResolvedValue({
      authenticated: true,
      authorized: false,
      role: "reviewer",
    });

    await expect(beforeLoad()).rejects.toThrow(
      "403 Forbidden"
    );
  });

  it("redirects unauthenticated users to login", async () => {
    mocks.getUnifiedAdminStatus.mockResolvedValue({
      authenticated: false,
      authorized: false,
      role: null,
    });

    await expect(beforeLoad()).rejects.toMatchObject({
      type: "redirect",
      to: "/login",
    });
  });
});
