"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Auth, type User } from "@/lib/api";

export default function AccountPage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [name, setName] = useState("");

  useEffect(() => {
    Auth.me().then((me) => {
      setUser(me);
      setName(me.name);
    });
  }, []);

  if (!user) return <p className="text-muted-foreground">Loading account…</p>;

  return (
    <div className="max-w-lg space-y-6">
      <div>
        <h1 className="font-heading text-3xl tracking-tight">Account</h1>
        <p className="text-sm text-muted-foreground">
          Profile, Free plan, and deletion. Buy Starter, Plus, or Studio credits from Billing. Files leave with the
          account.
        </p>
      </div>
      <form
        className="grid gap-3 rounded-3xl bg-card p-5 ring-1 ring-foreground/10"
        onSubmit={async (event) => {
          event.preventDefault();
          setUser(await Auth.updateName(name));
        }}
      >
        <label className="grid gap-1.5">
          <Label htmlFor="name">Name</Label>
          <Input id="name" className="h-11" value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <div className="flex flex-wrap gap-2">
          <Badge variant="secondary">{user.email}</Badge>
          <Badge variant="outline">{user.plan_slug}</Badge>
          <Badge variant={user.email_verified ? "secondary" : "outline"}>
            {user.email_verified ? "verified" : "verification pending"}
          </Badge>
        </div>
        <Button type="submit">Save profile</Button>
      </form>
      <Button
        variant="destructive"
        onClick={async () => {
          if (confirm("Delete this account and stored files?")) {
            await Auth.deleteAccount();
            router.push("/");
          }
        }}
      >
        Delete account
      </Button>
    </div>
  );
}
