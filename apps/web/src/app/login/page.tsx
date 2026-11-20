"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useRef, useState, type FormEvent } from "react";
import { AuthShell } from "@/components/auth-shell";
import { TURNSTILE_SITE_KEY, TurnstileWidget, type TurnstileHandle } from "@/components/turnstile-widget";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Auth } from "@/lib/api";

function RegisteredNotice() {
  const params = useSearchParams();
  if (params.get("registered") !== "1") return null;
  return <p className="text-sm text-muted-foreground">Account created. Sign in to continue.</p>;
}

export default function LoginPage() {
  const router = useRouter();
  const widgetRef = useRef<TurnstileHandle>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const captchaRequired = Boolean(TURNSTILE_SITE_KEY);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (captchaRequired && !token) {
      setError("Complete the verification challenge.");
      return;
    }
    setBusy(true);
    try {
      await Auth.login({
        email,
        password,
        ...(token ? { "cf-turnstile-response": token } : {}),
      });
      router.push("/app");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to sign in");
    } finally {
      widgetRef.current?.reset();
      setBusy(false);
    }
  }

  return (
    <AuthShell
      title="Welcome back"
      subtitle="Sign in to pick up jobs, credit packs, and files in your workspace."
    >
      <form className="grid gap-4" onSubmit={onSubmit}>
        <Suspense>
          <RegisteredNotice />
        </Suspense>
        <label className="grid gap-1.5">
          <Label htmlFor="email">Email</Label>
          <Input
            id="email"
            type="email"
            autoComplete="email"
            className="h-11"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </label>
        <label className="grid gap-1.5">
          <div className="flex items-center justify-between gap-3">
            <Label htmlFor="password">Password</Label>
            <Link className="text-xs text-primary hover:underline" href="/forgot-password">
              Forgot password
            </Link>
          </div>
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            className="h-11"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </label>
        <TurnstileWidget ref={widgetRef} action="login" onToken={setToken} />
        {error && <p className="text-sm text-destructive">{error}</p>}
        <Button type="submit" size="lg" className="w-full" disabled={busy || (captchaRequired && !token)}>
          {busy ? "Signing in…" : "Sign in"}
        </Button>
      </form>
      <p className="mt-5 text-center text-sm text-muted-foreground">
        New here?{" "}
        <Link className="font-medium text-primary hover:underline" href="/register">
          Create a free account
        </Link>
      </p>
    </AuthShell>
  );
}
