"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import { Billing, type LedgerEntry } from "@/lib/api";

const LEDGER_PAGE_SIZE = 20;

export default function UsagePage() {
  const [usage, setUsage] = useState<Record<string, unknown> | null>(null);
  const [ledger, setLedger] = useState<LedgerEntry[]>([]);
  const [ledgerPage, setLedgerPage] = useState(1);
  const [ledgerTotal, setLedgerTotal] = useState(0);

  useEffect(() => {
    Billing.usage().then(setUsage);
  }, []);

  useEffect(() => {
    let cancelled = false;
    Billing.ledger(ledgerPage, LEDGER_PAGE_SIZE).then((result) => {
      if (cancelled) return;
      setLedger(result.items);
      setLedgerTotal(result.total);
    });
    return () => {
      cancelled = true;
    };
  }, [ledgerPage]);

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
              <tr key={row.id} className="border-t">
                <td className="px-4 py-3">{row.entry_type}</td>
                <td>{row.amount}</td>
                <td className="pr-4">{row.description}</td>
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
      {ledgerTotal > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-muted-foreground">
            Showing {(ledgerPage - 1) * LEDGER_PAGE_SIZE + 1}–{Math.min(ledgerPage * LEDGER_PAGE_SIZE, ledgerTotal)} of{" "}
            {ledgerTotal}
          </p>
          <div className="flex gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={ledgerPage <= 1}
              onClick={() => setLedgerPage((page) => Math.max(1, page - 1))}
            >
              Previous
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={ledgerPage * LEDGER_PAGE_SIZE >= ledgerTotal}
              onClick={() => setLedgerPage((page) => page + 1)}
            >
              Next
            </Button>
          </div>
        </div>
      )}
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
