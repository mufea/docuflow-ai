import { describe, expect, it } from "vitest";
import { GUEST_HEADER_LINKS, SIGNED_IN_HEADER_LINKS, headerNavLinks } from "./header-nav";

describe("header nav", () => {
  it("shows Tools, Pricing, and AI assistant only for guests", () => {
    expect(headerNavLinks(false)).toEqual(GUEST_HEADER_LINKS);
    expect(headerNavLinks(false).map((link) => link.label)).toEqual(["Tools", "Pricing", "AI assistant"]);
  });

  it("moves Editor into the header once the user is signed in", () => {
    expect(headerNavLinks(true)).toEqual(SIGNED_IN_HEADER_LINKS);
    expect(headerNavLinks(true).map((link) => link.label)).toEqual(["Editor"]);
  });
});
