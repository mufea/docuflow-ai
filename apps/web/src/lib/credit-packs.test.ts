import { describe, expect, it } from "vitest";
import { CREDIT_PACKS, FREE_PLAN, creditPackNames } from "./credit-packs";
import { formatUsdFromCents } from "./money";

describe("credit packs", () => {
  it("matches the live Starter, Plus, and Studio top-up catalog", () => {
    expect(CREDIT_PACKS.map((pack) => pack.id)).toEqual(["starter", "plus", "studio"]);
    expect(CREDIT_PACKS.map((pack) => pack.credits)).toEqual([50, 200, 500]);
    expect(CREDIT_PACKS.map((pack) => pack.usdCents)).toEqual([499, 1499, 3499]);
    expect(CREDIT_PACKS.map((pack) => pack.idr)).toEqual([79_000, 239_000, 549_000]);
    expect(formatUsdFromCents(CREDIT_PACKS[0].usdCents)).toBe("$4.99");
  });

  it("keeps Free as the monthly starting allowance", () => {
    expect(FREE_PLAN.monthlyCredits).toBe(50);
    expect(creditPackNames()).toBe("Starter, Plus, or Studio");
  });
});
