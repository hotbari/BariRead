import { LoginForm } from "@/components/auth/login-form";
import { SourceLink } from "@/components/layout/source-link";
import { Mascot } from "@/components/mascot";

export default function LoginPage() {
  return (
    <main className="flex min-h-dvh items-center justify-center px-4 py-10">
      <div className="w-full max-w-sm">
        <Mascot variant="sparkle" className="mb-4" />
        <h1 className="text-2xl font-semibold">BariRead</h1>
        <p className="mt-2 mb-8 text-sm text-muted-foreground">
          이메일로 로그인하고 원서 읽기를 시작하세요.
        </p>
        <LoginForm />
        <SourceLink className="mt-8" />
      </div>
    </main>
  );
}
