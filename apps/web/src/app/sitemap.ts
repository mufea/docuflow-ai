import type { MetadataRoute } from "next";
import { TOOLS } from "@/lib/tools";

const fallbackSiteUrl = "https://docuflow-web.onrender.com";

function getSiteUrl() {
  const configuredUrl =
    process.env.DOCUFLOW_PUBLIC_WEB_URL || process.env.RENDER_EXTERNAL_URL || fallbackSiteUrl;

  return configuredUrl.replace(/\/+$/, "");
}

export default function sitemap(): MetadataRoute.Sitemap {
  const siteUrl = getSiteUrl();
  const staticPages: MetadataRoute.Sitemap = [
    { url: siteUrl, changeFrequency: "weekly", priority: 1 },
    { url: `${siteUrl}/tools`, changeFrequency: "weekly", priority: 0.9 },
    { url: `${siteUrl}/pricing`, changeFrequency: "monthly", priority: 0.8 },
    { url: `${siteUrl}/privacy`, changeFrequency: "yearly", priority: 0.3 },
    { url: `${siteUrl}/terms`, changeFrequency: "yearly", priority: 0.3 },
  ];
  const toolPages: MetadataRoute.Sitemap = TOOLS.filter((tool) => tool.href.startsWith("/tools/")).map(
    (tool) => ({
      url: `${siteUrl}${tool.href}`,
      changeFrequency: "monthly",
      priority: 0.7,
    }),
  );

  return [...staticPages, ...toolPages];
}
