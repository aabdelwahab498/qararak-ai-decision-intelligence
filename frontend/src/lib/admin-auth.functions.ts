import { createServerFn } from "@tanstack/react-start";
import { getRequestHeader } from "@tanstack/react-start/server";

type CurrentUser = {
  id: string;
  username: string;
  displayName: string;
  role: string;
  authenticated: boolean;
};

type AdminStatus = {
  authenticated: boolean;
  authorized: boolean;
  role: string | null;
};

export const getUnifiedAdminStatus = createServerFn({
  method: "GET",
}).handler(async (): Promise<AdminStatus> => {
  const cookie = getRequestHeader("cookie");

  if (!cookie) {
    return {
      authenticated: false,
      authorized: false,
      role: null,
    };
  }

  const response = await fetch(
    "http://backend:8000/api/v1/auth/me",
    {
      method: "GET",
      headers: {
        Cookie: cookie,
        Accept: "application/json",
      },
      cache: "no-store",
    }
  );

  if (response.status === 401) {
    return {
      authenticated: false,
      authorized: false,
      role: null,
    };
  }

  if (!response.ok) {
    throw new Error(
      `Authentication backend returned ${response.status}`
    );
  }

  const user = (await response.json()) as CurrentUser;

  return {
    authenticated: user.authenticated === true,
    authorized:
      user.authenticated === true &&
      user.role === "administrator",
    role: user.role,
  };
});
