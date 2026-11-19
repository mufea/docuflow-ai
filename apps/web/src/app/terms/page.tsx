import type { Metadata } from "next";
import Link from "next/link";
import { PageHeader } from "@/components/page-header";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";

export const metadata: Metadata = {
  title: "Terms of Service",
  description: "Terms governing your access to and use of DocuFlow AI.",
};

const sections = [
  {
    title: "1. Using DocuFlow AI",
    body: [
      "You must be legally able to enter into these terms and provide accurate account information. You are responsible for activity under your account and for keeping your sign-in credentials secure.",
      "You may use the service only in compliance with applicable law and these terms. You must have the rights and permissions needed to upload, process, convert, or analyze every file you submit.",
    ],
  },
  {
    title: "2. Acceptable use",
    body: [
      "Do not use the service to process unlawful, infringing, deceptive, abusive, or malicious material; violate another person’s privacy or intellectual-property rights; distribute malware; probe or disrupt the service; bypass access, usage, or credit limits; or automate access in a way that creates an unreasonable load.",
      "We may restrict or suspend access when reasonably necessary to protect users, the service, or third parties, or to comply with law.",
    ],
  },
  {
    title: "3. Files, results, and AI features",
    body: [
      "You retain your rights in files you upload. You grant DocuFlow AI the limited permission needed to store, copy, and process those files and to provide your requested results. Files are subject to the retention and deletion practices described in the Privacy page.",
      "PDF conversion, OCR, extraction, and AI-generated output can be incomplete or inaccurate. Review results before relying on them, especially for legal, financial, medical, or other high-impact decisions. AI output is not professional advice.",
    ],
  },
  {
    title: "4. Credits and payments",
    body: [
      "Some actions consume credits. The applicable credit cost is shown in the service and may vary by tool. Free credits, purchased credit packs, prices, payment methods, and pack terms may change for future transactions.",
      "Payments are handled by the payment method shown at checkout. Except where required by law or expressly stated at purchase, completed purchases are non-refundable. You are responsible for applicable taxes and payment details.",
    ],
  },
  {
    title: "5. Service availability",
    body: [
      "We may change, limit, suspend, or discontinue features, and we may perform maintenance without notice when urgent. We do not promise that the service will always be available, error-free, secure, or compatible with every file.",
      "Third-party providers may support hosting, storage, payments, email, or optional AI features. Their availability and terms may affect the service.",
    ],
  },
  {
    title: "6. Intellectual property",
    body: [
      "DocuFlow AI and its software, design, branding, and service content are protected by intellectual-property laws. These terms do not transfer ownership of the service to you. You may not copy, sell, reverse engineer, or create derivative works from the service except as permitted by law or an applicable open-source license.",
      "If you submit feedback, you allow us to use it without restriction or compensation.",
    ],
  },
  {
    title: "7. Disclaimers and liability",
    body: [
      "To the maximum extent permitted by law, the service is provided “as is” and “as available,” without warranties of merchantability, fitness for a particular purpose, non-infringement, or uninterrupted operation.",
      "To the maximum extent permitted by law, DocuFlow AI will not be liable for indirect, incidental, special, consequential, or punitive damages, lost profits or data, or loss caused by files, results, third-party services, or unauthorized account access. Any aggregate liability relating to the service will not exceed the amount you paid for the service during the 12 months before the event giving rise to the claim.",
      "Some jurisdictions do not allow certain exclusions or limits. In those jurisdictions, these provisions apply only to the extent permitted by law.",
    ],
  },
  {
    title: "8. Termination",
    body: [
      "You may stop using the service at any time. We may suspend or terminate access if you materially breach these terms, create risk or harm, fail to pay amounts due, or if we are required to do so by law.",
      "Provisions that by their nature should survive termination—including ownership, disclaimers, liability limits, and payment obligations—will remain in effect.",
    ],
  },
  {
    title: "9. Changes to these terms",
    body: [
      "We may update these terms as the service or legal requirements change. The updated version will be posted here with a new revision date. If a change is material, we will provide reasonable notice through the service when practical. Continued use after the updated terms take effect means you accept them.",
    ],
  },
];

export default function TermsPage() {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-12">
        <PageHeader
          eyebrow="Legal"
          title="Terms of Service"
          description="These terms explain the rules for using DocuFlow AI, including file processing, credits, payments, and account responsibilities."
        />
        <p className="mt-5 text-sm text-muted-foreground">Last updated: November 19, 2026</p>
        <div className="mt-10 space-y-4">
          {sections.map((section) => (
            <section key={section.title} className="rounded-2xl bg-card p-5 ring-1 ring-foreground/10">
              <h2 className="font-heading text-xl">{section.title}</h2>
              <div className="mt-3 space-y-3 text-sm leading-6 text-pretty text-muted-foreground">
                {section.body.map((paragraph) => (
                  <p key={paragraph}>{paragraph}</p>
                ))}
              </div>
            </section>
          ))}
          <section className="rounded-2xl bg-card p-5 ring-1 ring-foreground/10">
            <h2 className="font-heading text-xl">10. Privacy</h2>
            <p className="mt-3 text-sm leading-6 text-pretty text-muted-foreground">
              Our{" "}
              <Link href="/privacy" className="font-medium text-foreground underline underline-offset-4">
                Privacy page
              </Link>{" "}
              explains how DocuFlow AI handles uploads, account data, and optional AI processing.
            </p>
          </section>
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
