"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";
import { AuthShell } from "@/components/auth-shell";
import { TURNSTILE_SITE_KEY, TurnstileWidget, type TurnstileHandle } from "@/components/turnstile-widget";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Auth } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const widgetRef = useRef<TurnstileHandle>(null);
  const [name, setName] = useState("");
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
      await Auth.register({
        name,
        email,
        password,
        ...(token ? { "cf-turnstile-response": token } : {}),
      });
      if (captchaRequired) {
        router.push("/login?registered=1");
        return;
      }
      await Auth.login({ email, password });
      router.push("/app");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to register");
    } finally {
      widgetRef.current?.reset();
      setBusy(false);
    }
  }

  return (
    <AuthShell
      title="Create your workspace"
      subtitle="Free includes 50 credits each month. Buy Starter, Plus, or Studio packs from Billing when you need more."
    >
      <form className="grid gap-4" onSubmit={onSubmit}>
        <label className="grid gap-1.5">
          <Label htmlFor="name">Name</Label>
          <Input id="name" className="h-11" value={name} onChange={(event) => setName(event.target.value)} required minLength={2} />
        </label>
        <label className="grid gap-1.5">
          <Label htmlFor="email">Email</Label>
          <Input id="email" type="email" className="h-11" value={email} onChange={(event) => setEmail(event.target.value)} required />
        </label>
        <label className="grid gap-1.5">
          <Label htmlFor="password">Password</Label>
          <Input
            id="password"
            type="password"
            className="h-11"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
            minLength={10}
          />
          <span className="text-xs text-muted-foreground">At least 10 characters.</span>
        </label>
        <TurnstileWidget ref={widgetRef} action="register" onToken={setToken} />
        {error && <p className="text-sm text-destructive">{error}</p>}
        <Button type="submit" size="lg" className="w-full" disabled={busy || (captchaRequired && !token)}>
          {busy ? "Creating account…" : "Start free"}
        </Button>
      </form>
      <p className="mt-5 text-center text-sm text-muted-foreground">
        Already registered?{" "}
        <Link className="font-medium text-primary hover:underline" href="/login">
          Sign in
        </Link>
      </p>
    </AuthShell>
  );
}
