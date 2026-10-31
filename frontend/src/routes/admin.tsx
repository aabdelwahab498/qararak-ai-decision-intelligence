import {
  createFileRoute,
  Outlet,
  redirect,
} from "@tanstack/react-router";

import { getUnifiedAdminStatus } from "@/lib/admin-auth.functions";

export const Route = createFileRoute("/admin")({
  beforeLoad: async () => {
    const status = await getUnifiedAdminStatus();

    if (!status.authenticated) {
      throw redirect({ to: "/login" });
    }

    if (!status.authorized) {
      throw new Error(
        "403 Forbidden: Administrator access required."
      );
    }
  },

  component: AdminLayout,
});

function AdminLayout() {
  return <Outlet />;
}
