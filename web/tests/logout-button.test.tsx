import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

const signOut = vi.fn();
vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { signOut } }),
}));

const replace = vi.fn();
const refresh = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace, refresh }),
}));

import { LogoutButton } from "@/components/auth/logout-button";

describe("LogoutButton", () => {
  it("누르면 Supabase에서 로그아웃하고 /login으로 이동한다", async () => {
    signOut.mockResolvedValue({ error: null });
    render(<LogoutButton />);

    await userEvent.setup().click(screen.getByRole("button", { name: "로그아웃" }));

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login"));
    expect(signOut).toHaveBeenCalledTimes(1);
  });
});
