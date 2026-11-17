import { PageHeader } from "@/components/page-header";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";

const sections = [
  {
    title: "Where files live",
    body: "Uploaded files are stored in your account on object storage (filesystem locally, S3-compatible in production). They expire automatically.",
  },
  {
    title: "What the tools send",
    body: "Core PDF tools run on the DocuFlow servers. Document bytes are not sent to an external AI provider unless a live provider is configured and you run an AI tool.",
  },
  {
    title: "How AI is used",
    body: "AI features extract text first. The current default provider is a deterministic mock. Enabling openai_compatible sends extracted excerpts, not necessarily the original PDF bytes, to that provider.",
  },
  {
    title: "Passwords",
    body: "Passwords used to protect or unlock PDFs are used for that job and are not returned in job listings.",
  },
  {
    title: "Account deletion",
    body: "Account deletion removes stored files and revokes sessions.",
  },
];

export default function PrivacyPage() {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-12">
        <PageHeader
          eyebrow="Trust"
          title="Privacy and data processing"
          description="A short record of how DocuFlow handles uploads, jobs, and optional AI — without burying the parts that matter."
        />
        <div className="mt-10 space-y-4">
          {sections.map((section) => (
            <article key={section.title} className="rounded-2xl bg-card p-5 ring-1 ring-foreground/10">
              <h2 className="font-heading text-xl">{section.title}</h2>
              <p className="mt-2 text-sm text-pretty text-muted-foreground">{section.body}</p>
            </article>
          ))}
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
