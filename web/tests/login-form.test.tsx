import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const signInWithPassword = vi.fn();
const signUp = vi.fn();
vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { signInWithPassword, signUp } }),
}));

const replace = vi.fn();
const refresh = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace, refresh }),
}));

import { LoginForm } from "@/components/auth/login-form";

async function fillAndSubmit(button: string) {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("이메일"), "reader@example.com");
  await user.type(screen.getByLabelText("비밀번호"), "secret-pass-1");
  await user.click(screen.getByRole("button", { name: button }));
}

describe("LoginForm", () => {
  beforeEach(() => {
    signInWithPassword.mockReset();
    signUp.mockReset();
    replace.mockReset();
    refresh.mockReset();
  });

  it("로그인하면 입력한 이메일·비밀번호로 Supabase에 로그인하고 홈으로 이동한다", async () => {
    signInWithPassword.mockResolvedValue({ data: { session: {} }, error: null });
    render(<LoginForm />);

    await fillAndSubmit("로그인");

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
    expect(signInWithPassword).toHaveBeenCalledWith({
      email: "reader@example.com",
      password: "secret-pass-1",
    });
  });

  it("로그인에 실패하면 오류 문구를 보여 주고 이동하지 않는다", async () => {
    signInWithPassword.mockResolvedValue({
      data: { session: null },
      error: { code: "invalid_credentials", message: "Invalid login credentials" },
    });
    render(<LoginForm />);

    await fillAndSubmit("로그인");

    expect((await screen.findByRole("alert")).textContent).toContain(
      "이메일 또는 비밀번호가 올바르지 않습니다",
    );
    expect(replace).not.toHaveBeenCalled();
  });

  it("가입 모드로 전환하면 Supabase에 가입을 요청하고 세션이 있으면 홈으로 이동한다", async () => {
    signUp.mockResolvedValue({ data: { session: {} }, error: null });
    render(<LoginForm />);

    await userEvent.setup().click(screen.getByRole("button", { name: "회원가입으로 전환" }));
    await fillAndSubmit("가입하기");

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
    expect(signUp).toHaveBeenCalledWith({
      email: "reader@example.com",
      password: "secret-pass-1",
    });
    expect(signInWithPassword).not.toHaveBeenCalled();
  });

  it("가입 후 세션이 없으면(이메일 확인 필요) 안내 문구를 보여 주고 이동하지 않는다", async () => {
    signUp.mockResolvedValue({ data: { session: null }, error: null });
    render(<LoginForm />);

    await userEvent.setup().click(screen.getByRole("button", { name: "회원가입으로 전환" }));
    await fillAndSubmit("가입하기");

    expect((await screen.findByRole("status")).textContent).toContain("확인 메일");
    expect(replace).not.toHaveBeenCalled();
  });
});
