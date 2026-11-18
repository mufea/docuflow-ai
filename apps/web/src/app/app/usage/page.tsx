"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { buttonVariants } from "@/components/ui/button";
import { Billing } from "@/lib/api";

export default function UsagePage() {
  const [usage, setUsage] = useState<Record<string, unknown> | null>(null);
  const [ledger, setLedger] = useState<Array<Record<string, unknown>>>([]);

  useEffect(() => {
    Billing.usage().then(setUsage);
    Billing.ledger().then(setLedger);
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="font-heading text-3xl tracking-tight">Usage and credits</h1>
            <p className="text-sm text-muted-foreground">
              Integer ledger of reservations, settlements, refunds, and Starter, Plus, or Studio top-ups.
            </p>
          </div>
          <Link className={buttonVariants()} href="/app/billing">
            Top up credits
          </Link>
        </div>
      </div>
      {usage && (
        <div className="grid gap-3 md:grid-cols-3">
          <Stat label="Available" value={String(usage.available)} />
          <Stat label="Reserved" value={String(usage.reserved)} />
          <Stat label="Used this period" value={String(usage.period_used)} />
        </div>
      )}
      <div className="overflow-x-auto rounded-3xl bg-card ring-1 ring-foreground/10">
        <table className="w-full min-w-[32rem] text-sm">
          <thead>
            <tr className="text-left text-muted-foreground">
              <th className="px-4 py-3">Type</th>
              <th>Amount</th>
              <th>Description</th>
            </tr>
          </thead>
          <tbody>
            {ledger.map((row) => (
              <tr key={String(row.id)} className="border-t">
                <td className="px-4 py-3">{String(row.entry_type)}</td>
                <td>{String(row.amount)}</td>
                <td className="pr-4">{String(row.description)}</td>
              </tr>
            ))}
            {ledger.length === 0 && (
              <tr>
                <td className="px-4 py-8 text-muted-foreground" colSpan={3}>
                  No ledger entries yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
      <p className="text-sm text-muted-foreground">{label}</p>
      <p className="font-heading text-3xl tracking-tight">{value}</p>
    </div>
  );
}
