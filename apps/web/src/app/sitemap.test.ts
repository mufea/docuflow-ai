import { afterEach, describe, expect, it, vi } from "vitest";
import sitemap from "./sitemap";
import { TOOLS } from "@/lib/tools";

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("sitemap", () => {
  it("lists public pages and tools without authenticated app routes", () => {
    vi.stubEnv("DOCUFLOW_PUBLIC_WEB_URL", "https://example.com/");
    vi.stubEnv("RENDER_EXTERNAL_URL", "");

    const entries = sitemap();
    const urls = entries.map((entry) => entry.url);

    expect(urls).toContain("https://example.com/terms");
    expect(urls).toContain("https://example.com/privacy");
    expect(urls).toContain("https://example.com/tools/merge");
    expect(urls).toHaveLength(5 + TOOLS.filter((tool) => tool.href.startsWith("/tools/")).length);
    expect(urls.some((url) => url.includes("/app/"))).toBe(false);
  });

  it("uses the production fallback when no deployment URL is configured", () => {
    vi.stubEnv("DOCUFLOW_PUBLIC_WEB_URL", "");
    vi.stubEnv("RENDER_EXTERNAL_URL", "");

    expect(sitemap()[0]?.url).toBe("https://docuflow-web.onrender.com");
  });
});
