"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { AuthShell } from "@/components/auth-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Auth } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await Auth.register({ name, email, password });
      await Auth.login({ email, password });
      router.push("/app");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to register");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell
      title="Create your workspace"
      subtitle="Free plan includes 50 credits each month. A verification email is sent through the configured adapter (console in development)."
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
        {error && <p className="text-sm text-destructive">{error}</p>}
        <Button type="submit" size="lg" className="w-full" disabled={busy}>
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
