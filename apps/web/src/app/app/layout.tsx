"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import {
  BarChart3,
  CreditCard,
  FolderOpen,
  LayoutDashboard,
  ListTodo,
  LogOut,
  PenLine,
  Shield,
  Sparkles,
  UserRound,
} from "lucide-react";
import { SiteHeader } from "@/components/site-header";
import { SiteFooter } from "@/components/site-footer";
import { Auth, type User } from "@/lib/api";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "cn";

const nav = [
  { href: "/app", label: "Overview", icon: LayoutDashboard },
  { href: "/app/editor", label: "Editor", icon: PenLine },
  { href: "/app/workspace", label: "Workspace", icon: FolderOpen },
  { href: "/app/jobs", label: "Jobs", icon: ListTodo },
  { href: "/app/assistant", label: "AI assistant", icon: Sparkles },
  { href: "/app/usage", label: "Usage", icon: BarChart3 },
  { href: "/app/billing", label: "Billing", icon: CreditCard },
  { href: "/app/account", label: "Account", icon: UserRound },
];

export default function AppLayout({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    function refresh() {
      Auth.me()
        .then(setUser)
        .catch(() => router.push("/login"));
    }
    refresh();
    window.addEventListener("docuflow:credits", refresh);
    return () => window.removeEventListener("docuflow:credits", refresh);
  }, [router, pathname]);

  const editor = pathname.startsWith("/app/editor");

  if (!user) {
    return (
      <>
        <SiteHeader />
        <main className="mx-auto w-full max-w-6xl px-4 py-16">
          <div className="grid gap-6 md:grid-cols-[14rem_1fr]">
            <Skeleton className="h-72 rounded-3xl" />
            <Skeleton className="h-72 rounded-3xl" />
          </div>
        </main>
      </>
    );
  }

  if (editor) {
    return (
      <>
        <SiteHeader />
        <div className="flex min-h-0 flex-1 flex-col">{children}</div>
      </>
    );
  }

  return (
    <>
      <SiteHeader />
      <div className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-6 px-4 py-8 md:flex-row">
        <aside className="md:w-56 md:shrink-0">
          <div className="rounded-3xl bg-card p-4 ring-1 ring-foreground/10 md:sticky md:top-24">
            <p className="text-sm font-medium">{user.name}</p>
            <p className="truncate text-xs text-muted-foreground">{user.email}</p>
            <Link href="/app/billing" className="mt-4 block rounded-2xl bg-primary/10 p-3 transition hover:bg-primary/15">
              <p className="text-xs text-primary">Free plan credits</p>
              <p className="font-heading text-3xl tracking-tight">{user.credits_available}</p>
              <p className="mt-1 text-xs text-primary/80">Top up with PayPal or bank transfer</p>
            </Link>
            <nav className="-mx-1 mt-4 flex gap-1 overflow-x-auto pb-1 md:grid md:gap-1 md:overflow-visible md:pb-0">
              {nav.map((item) => {
                const active = pathname === item.href || (item.href !== "/app" && pathname.startsWith(item.href));
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={cn(
                      "flex shrink-0 items-center gap-2 rounded-xl px-3 py-2 text-sm transition",
                      active ? "bg-primary text-primary-foreground" : "hover:bg-muted",
                    )}
                  >
                    <Icon className="size-4" />
                    {item.label}
                  </Link>
                );
              })}
              {user.role === "admin" && (
                <Link href="/admin" className="flex shrink-0 items-center gap-2 rounded-xl px-3 py-2 text-sm hover:bg-muted">
                  <Shield className="size-4" />
                  Admin
                </Link>
              )}
            </nav>
            <button
              className="mt-3 flex w-full items-center gap-2 rounded-xl px-3 py-2 text-sm text-muted-foreground hover:bg-muted hover:text-foreground"
              onClick={async () => {
                await Auth.logout();
                router.push("/");
              }}
            >
              <LogOut className="size-4" />
              Sign out
            </button>
          </div>
        </aside>
        <div className="min-w-0 flex-1">{children}</div>
      </div>
      <SiteFooter />
    </>
  );
}
