import Link from "next/link";
import { BrandMark } from "@/components/brand-mark";

const columns = [
  {
    title: "Product",
    links: [
      { href: "/tools", label: "All tools" },
      { href: "/pricing", label: "Pricing" },
      { href: "/app/assistant", label: "AI assistant" },
      { href: "/app/workspace", label: "Workspace" },
    ],
  },
  {
    title: "Account",
    links: [
      { href: "/register", label: "Create account" },
      { href: "/login", label: "Sign in" },
      { href: "/app", label: "Dashboard" },
      { href: "/app/billing", label: "Billing" },
    ],
  },
  {
    title: "Trust",
    links: [
      { href: "/privacy", label: "Privacy" },
      { href: "/terms", label: "Terms of Service" },
      { href: "/pricing", label: "Credit packs" },
    ],
  },
];

export function SiteFooter() {
  return (
    <footer className="mt-auto border-t bg-card/70">
      <div className="mx-auto grid w-full max-w-6xl gap-10 px-4 py-12 md:grid-cols-[1.3fr_1fr_1fr_1fr]">
        <div>
          <BrandMark />
          <p className="mt-4 max-w-sm text-sm text-muted-foreground">
            Server-side PDF processing for people who need the file back, not a screenshot of a toolbar.
          </p>
        </div>
        {columns.map((column) => (
          <div key={column.title}>
            <p className="text-sm font-medium">{column.title}</p>
            <ul className="mt-3 space-y-2 text-sm text-muted-foreground">
              {column.links.map((link) => (
                <li key={link.href + link.label}>
                  <Link href={link.href} className="transition hover:text-foreground">
                    {link.label}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="border-t">
        <div className="mx-auto flex w-full max-w-6xl flex-col gap-2 px-4 py-5 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
          <p>© {new Date().getFullYear()} DocuFlow AI</p>
          <p>Uploads expire automatically. Live AI providers stay off until you enable them.</p>
        </div>
      </div>
    </footer>
  );
}
