"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { toast } from "sonner";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  Billing,
  type CreditPackage,
  type CreditTopup,
  type TopupCatalog,
} from "@/lib/api";
import { formatIdr, formatTopupAmount, formatUsdFromCents } from "@/lib/money";

function statusVariant(status: string): "default" | "secondary" | "destructive" | "outline" {
  if (status === "paid") return "default";
  if (status === "rejected" || status === "cancelled") return "destructive";
  if (status === "submitted") return "secondary";
  return "outline";
}

async function copyText(value: string) {
  await navigator.clipboard.writeText(value);
  toast.success("Copied");
}

export default function BillingPage() {
  return (
    <Suspense fallback={<p className="text-muted-foreground">Loading billing…</p>}>
      <BillingBody />
    </Suspense>
  );
}

function BillingBody() {
  const params = useSearchParams();
  const router = useRouter();
  const [catalog, setCatalog] = useState<TopupCatalog | null>(null);
  const [topups, setTopups] = useState<CreditTopup[]>([]);
  const [active, setActive] = useState<CreditTopup | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  function loadCatalog() {
    return Promise.all([Billing.catalog(), Billing.topups()]).then(([nextCatalog, nextTopups]) => {
      const rows = Array.isArray(nextTopups) ? nextTopups : [];
      setCatalog(nextCatalog);
      setTopups(rows);
      return rows;
    });
  }

  useEffect(() => {
    loadCatalog().catch((err) => setError(err instanceof Error ? err.message : "Unable to load billing"));
  }, []);

  useEffect(() => {
    const id = params.get("topup");
    const capture = params.get("capture");
    const cancelled = params.get("cancelled");
    const token = params.get("token");
    if (!id) return;
    if (cancelled) {
      toast.message("PayPal checkout was cancelled. No credits were added.");
      router.replace("/app/billing");
      return;
    }
    if (!capture) return;
    let ignore = false;
    void Promise.resolve()
      .then(() => {
        if (ignore) return null;
        setBusy("capture");
        return Billing.captureTopup(id, token);
      })
      .then((row) => {
        if (ignore || !row) return;
        setActive(row);
        toast.success(`${row.credits} credits added`);
        window.dispatchEvent(new Event("docuflow:credits"));
        return loadCatalog();
      })
      .catch((err) => {
        if (!ignore) setError(err instanceof Error ? err.message : "PayPal capture failed");
      })
      .finally(() => {
        if (!ignore) {
          setBusy(null);
          router.replace("/app/billing");
        }
      });
    return () => {
      ignore = true;
    };
  }, [params, router]);

  async function startTopup(pkg: CreditPackage, method: "paypal" | "bank_transfer") {
    setError(null);
    setBusy(`${pkg.id}:${method}`);
    try {
      const row = await Billing.createTopup({ package_id: pkg.id, method });
      setActive(row);
      const approval = typeof row.payment.approval_url === "string" ? row.payment.approval_url : "";
      if (method === "paypal" && approval) {
        window.location.assign(approval);
        return;
      }
      await loadCatalog();
      toast.success("Top-up created. Follow the payment instructions.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to start top-up");
    } finally {
      setBusy(null);
    }
  }

  async function markPaid() {
    if (!active) return;
    setBusy("submit");
    try {
      const row = await Billing.submitTopup(active.id, note);
      setActive(row);
      setNote("");
      await loadCatalog();
      toast.success("Marked as paid. Credits are added after confirmation.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to submit payment");
    } finally {
      setBusy(null);
    }
  }

  async function cancelTopup(id: string) {
    setBusy(`cancel:${id}`);
    try {
      await Billing.cancelTopup(id);
      if (active?.id === id) setActive(null);
      await loadCatalog();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to cancel");
    } finally {
      setBusy(null);
    }
  }

  const paypalReady = Boolean(catalog?.paypal.available);
  const bankReady = Boolean(catalog?.bank_transfer.available);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-heading text-3xl tracking-tight">Credits and billing</h1>
        <p className="text-muted-foreground">
          Stay on Free. Buy extra credits with PayPal in USD or bank transfer in IDR.
        </p>
      </div>
      <Alert>
        <AlertTitle>Free plan only</AlertTitle>
        <AlertDescription>
          Paid Pro and Business checkout is still closed. Credit packs are added after PayPal capture or an
          administrator confirms your bank transfer.
        </AlertDescription>
      </Alert>
      {error && <p className="text-sm text-destructive">{error}</p>}

      <section className="space-y-3">
        <h2 className="font-heading text-xl">Credit packs</h2>
        {!paypalReady && !bankReady && (
          <p className="text-sm text-muted-foreground">
            Top-up is not open yet. An administrator needs to add a PayPal address or bank account in the admin
            panel.
          </p>
        )}
        <ul className="grid gap-3 md:grid-cols-3">
          {(catalog?.packages ?? []).map((pkg) => (
            <li key={pkg.id} className="flex flex-col rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
              <p className="font-heading text-xl">{pkg.name}</p>
              <p className="mt-1 text-sm text-muted-foreground">{pkg.credits} credits</p>
              <p className="mt-4 font-heading text-2xl">{formatUsdFromCents(pkg.usd_cents)}</p>
              <p className="text-sm text-muted-foreground">{formatIdr(pkg.idr)}</p>
              <div className="mt-5 grid gap-2">
                <Button
                  disabled={!paypalReady || busy !== null}
                  onClick={() => startTopup(pkg, "paypal")}
                >
                  {busy === `${pkg.id}:paypal` ? "Starting PayPal…" : "PayPal · USD"}
                </Button>
                <Button
                  variant="outline"
                  disabled={!bankReady || busy !== null}
                  onClick={() => startTopup(pkg, "bank_transfer")}
                >
                  {busy === `${pkg.id}:bank_transfer` ? "Creating…" : "Bank transfer · IDR"}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      </section>

      {active && <TopupInstructions topup={active} />}

      {active && (active.status === "pending" || active.status === "submitted") && (
        <section className="space-y-3 rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
          <h2 className="font-heading text-xl">I have paid</h2>
          <p className="text-sm text-muted-foreground">
            Credits are not added from a browser return alone. For bank transfer, tell us the transfer detail.
            Manual PayPal payments wait for an administrator.
          </p>
          <Label htmlFor="payer-note">Payment note</Label>
          <Textarea
            id="payer-note"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder="Sender name, time, or PayPal transaction id"
          />
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy !== null} onClick={markPaid}>
              {active.status === "submitted" ? "Update note" : "Mark as paid"}
            </Button>
            <Button variant="ghost" disabled={busy !== null} onClick={() => cancelTopup(active.id)}>
              Cancel this top-up
            </Button>
          </div>
        </section>
      )}

      <section className="space-y-3">
        <h2 className="font-heading text-xl">Your top-ups</h2>
        <ul className="divide-y rounded-3xl bg-card ring-1 ring-foreground/10">
          {topups.map((row) => (
            <li key={row.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
              <div>
                <p className="font-medium">
                  {row.package_name} · {row.credits} credits · {formatTopupAmount(row.currency, row.amount_minor)}
                </p>
                <p className="text-xs text-muted-foreground">
                  {row.method === "paypal" ? "PayPal USD" : "Bank transfer IDR"} · {row.reference}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Badge variant={statusVariant(row.status)}>{row.status}</Badge>
                <Button size="sm" variant="ghost" onClick={() => setActive(row)}>
                  Details
                </Button>
              </div>
            </li>
          ))}
          {topups.length === 0 && (
            <li className="px-4 py-8 text-sm text-muted-foreground">No credit purchases yet.</li>
          )}
        </ul>
      </section>

      <Link className={buttonVariants({ variant: "outline" })} href="/pricing">
        View public pricing
      </Link>
    </div>
  );
}

function TopupInstructions({ topup }: { topup: CreditTopup }) {
  const payment = topup.payment;
  const bankName = String(payment.bank_name || "");
  const accountName = String(payment.account_name || "");
  const accountNumber = String(payment.account_number || "");
  const branch = String(payment.branch || "");
  const instructions = String(payment.instructions || "");
  const email = String(payment.email || "");
  const meLink = String(payment.me_link || "");
  const mode = String(payment.mode || "");

  return (
    <section className="space-y-4 rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-heading text-xl">Pay {formatTopupAmount(topup.currency, topup.amount_minor)}</h2>
        <Badge variant={statusVariant(topup.status)}>{topup.status}</Badge>
      </div>
      <p className="text-sm text-muted-foreground">
        {topup.package_name} · {topup.credits} credits · include reference{" "}
        <button className="font-medium text-foreground underline-offset-2 hover:underline" onClick={() => copyText(topup.reference)}>
          {topup.reference}
        </button>
      </p>
      {topup.method === "bank_transfer" && (
        <dl className="grid gap-3 sm:grid-cols-2">
          <Detail label="Bank" value={bankName} />
          <Detail label="Account name" value={accountName} />
          <Detail label="Account number" value={accountNumber} copy />
          {branch ? <Detail label="Branch" value={branch} /> : null}
          <Detail label="Amount" value={formatIdr(topup.amount_minor)} />
        </dl>
      )}
      {topup.method === "paypal" && (
        <dl className="grid gap-3 sm:grid-cols-2">
          <Detail label="Currency" value="USD" />
          <Detail label="Amount" value={formatUsdFromCents(topup.amount_minor)} />
          {email ? <Detail label="PayPal email" value={email} copy /> : null}
          {meLink ? (
            <div>
              <p className="text-xs text-muted-foreground">PayPal.me</p>
              <a className="text-sm text-primary hover:underline" href={meLink} target="_blank" rel="noreferrer">
                {meLink}
              </a>
            </div>
          ) : null}
          {mode === "checkout" ? (
            <p className="sm:col-span-2 text-sm text-muted-foreground">
              If PayPal did not open, start the pack again to get a fresh checkout link.
            </p>
          ) : (
            <p className="sm:col-span-2 text-sm text-muted-foreground">
              Send the USD amount to the administrator PayPal account and include {topup.reference}.
            </p>
          )}
        </dl>
      )}
      {instructions ? <p className="text-sm">{instructions}</p> : null}
    </section>
  );
}

function Detail({ label, value, copy }: { label: string; value: string; copy?: boolean }) {
  return (
    <div>
      <p className="text-xs text-muted-foreground">{label}</p>
      {copy ? (
        <button className="text-left text-sm font-medium hover:underline" onClick={() => copyText(value)}>
          {value}
        </button>
      ) : (
        <p className="text-sm font-medium">{value}</p>
      )}
    </div>
  );
}
