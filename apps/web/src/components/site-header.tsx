"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Menu } from "lucide-react";
import { BrandMark } from "@/components/brand-mark";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button, buttonVariants } from "@/components/ui/button";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Auth, type User } from "@/lib/api";
import { headerNavLinks } from "@/lib/header-nav";
import { cn } from "cn";

export function SiteHeader() {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [sessionReady, setSessionReady] = useState(false);
  const [open, setOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Auth.me()
      .then((me) => {
        if (!cancelled) setUser(me);
      })
      .catch(() => {
        if (!cancelled) setUser(null);
      })
      .finally(() => {
        if (!cancelled) setSessionReady(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const links = sessionReady ? headerNavLinks(Boolean(user)) : [];

  async function signOut() {
    setSigningOut(true);
    try {
      await Auth.logout();
      setUser(null);
      setOpen(false);
      router.push("/");
      router.refresh();
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <header className="sticky top-0 z-40 border-b border-foreground/8 bg-background/75 backdrop-blur-xl">
      <div className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between gap-3 px-4">
        <BrandMark />
        {links.length > 0 && (
          <nav className="hidden items-center gap-1 text-sm md:flex">
            {links.map((link) => {
              const active = pathname === link.href || pathname.startsWith(`${link.href}/`);
              return (
                <Link
                  key={link.href}
                  href={link.href}
                  className={cn(
                    "rounded-full px-3 py-1.5 transition",
                    active ? "bg-primary/10 text-primary" : "text-muted-foreground hover:bg-muted hover:text-foreground",
                  )}
                >
                  {link.label}
                </Link>
              );
            })}
          </nav>
        )}
        <div className="hidden items-center gap-1 md:flex">
          <ThemeToggle />
          {user ? (
            <>
              <span className="rounded-full bg-primary/10 px-3 py-1 text-sm font-medium text-primary">
                {user.credits_available} credits
              </span>
              <Link className={buttonVariants()} href="/app">
                Dashboard
              </Link>
              <Button type="button" variant="ghost" disabled={signingOut} onClick={signOut}>
                {signingOut ? "Signing out…" : "Sign out"}
              </Button>
            </>
          ) : (
            <>
              <Link className={buttonVariants({ variant: "ghost" })} href="/login">
                Sign in
              </Link>
              <Link className={buttonVariants()} href="/register">
                Start free
              </Link>
            </>
          )}
        </div>
        <div className="flex items-center gap-1 md:hidden">
          <ThemeToggle />
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger className="inline-flex size-9 items-center justify-center rounded-lg hover:bg-muted" aria-label="Open menu">
              <Menu className="size-5" />
            </SheetTrigger>
            <SheetContent className="w-[min(100%,20rem)]">
              <SheetHeader>
                <SheetTitle>Menu</SheetTitle>
              </SheetHeader>
              {links.length > 0 && (
                <div className="flex flex-col gap-2 px-4">
                  {links.map((link) => (
                    <Link
                      key={link.href}
                      href={link.href}
                      className="rounded-xl px-3 py-2 text-base hover:bg-muted"
                      onClick={() => setOpen(false)}
                    >
                      {link.label}
                    </Link>
                  ))}
                </div>
              )}
              <div className="mt-auto flex flex-col gap-2 p-4">
                {user ? (
                  <>
                    <Link className={buttonVariants({ className: "w-full" })} href="/app" onClick={() => setOpen(false)}>
                      Dashboard · {user.credits_available} credits
                    </Link>
                    <Button
                      type="button"
                      variant="outline"
                      className="w-full"
                      disabled={signingOut}
                      onClick={signOut}
                    >
                      {signingOut ? "Signing out…" : "Sign out"}
                    </Button>
                  </>
                ) : (
                  <>
                    <Link className={buttonVariants({ variant: "outline", className: "w-full" })} href="/login" onClick={() => setOpen(false)}>
                      Sign in
                    </Link>
                    <Link className={buttonVariants({ className: "w-full" })} href="/register" onClick={() => setOpen(false)}>
                      Start free
                    </Link>
                  </>
                )}
              </div>
            </SheetContent>
          </Sheet>
        </div>
      </div>
    </header>
  );
}
