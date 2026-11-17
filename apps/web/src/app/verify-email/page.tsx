"use client";

import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { AuthShell } from "@/components/auth-shell";
import { buttonVariants } from "@/components/ui/button";
import { Auth } from "@/lib/api";

function Verify() {
  const params = useSearchParams();
  const token = params.get("token") || "";
  const [message, setMessage] = useState(token ? "Confirming…" : "Missing verification token.");
  const [ok, setOk] = useState(false);

  useEffect(() => {
    if (!token) {
      return;
    }
    Auth.verify(token)
      .then(() => {
        setOk(true);
        setMessage("Email verified. You can return to the dashboard.");
      })
      .catch((error) => setMessage(error instanceof Error ? error.message : "Verification failed"));
  }, [token]);

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">{message}</p>
      {ok && (
        <Link className={buttonVariants({ size: "lg", className: "w-full" })} href="/app">
          Open dashboard
        </Link>
      )}
    </div>
  );
}

export default function VerifyEmailPage() {
  return (
    <AuthShell title="Email verification">
      <Suspense>
        <Verify />
      </Suspense>
    </AuthShell>
  );
}
