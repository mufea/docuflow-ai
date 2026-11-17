"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { AuthShell } from "@/components/auth-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Auth } from "@/lib/api";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [done, setDone] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    await Auth.forgot(email);
    setDone(true);
  }

  return (
    <AuthShell title="Reset password" subtitle="We'll send a reset link if that inbox has an account.">
      {done ? (
        <p className="rounded-2xl bg-muted p-4 text-sm">
          If an account exists, a reset link was sent. In development it prints to the API console.
        </p>
      ) : (
        <form className="grid gap-4" onSubmit={onSubmit}>
          <label className="grid gap-1.5">
            <Label htmlFor="email">Email</Label>
            <Input id="email" type="email" className="h-11" value={email} onChange={(event) => setEmail(event.target.value)} required />
          </label>
          <Button type="submit" size="lg" className="w-full">
            Send reset link
          </Button>
        </form>
      )}
      <p className="mt-5 text-center text-sm">
        <Link className="text-primary hover:underline" href="/login">
          Back to sign in
        </Link>
      </p>
    </AuthShell>
  );
}
