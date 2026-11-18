import { describe, expect, it } from "vitest";
import { GUEST_HEADER_LINKS, headerNavLinks } from "./header-nav";

describe("header nav", () => {
  it("shows Tools, Pricing, and AI assistant only for guests", () => {
    expect(headerNavLinks(false)).toEqual(GUEST_HEADER_LINKS);
    expect(headerNavLinks(false).map((link) => link.label)).toEqual(["Tools", "Pricing", "AI assistant"]);
  });

  it("hides marketing links once the user is signed in", () => {
    expect(headerNavLinks(true)).toEqual([]);
  });
});
