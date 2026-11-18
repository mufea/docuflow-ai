import { describe, expect, it } from "vitest";
import { formatIdr, formatTopupAmount, formatUsdFromCents } from "./money";

describe("money", () => {
  it("formats PayPal USD from cents", () => {
    expect(formatUsdFromCents(499)).toBe("$4.99");
    expect(formatTopupAmount("USD", 1499)).toBe("$14.99");
  });

  it("formats bank transfer IDR without decimals", () => {
    expect(formatIdr(79000)).toMatch(/79.?000/);
    expect(formatTopupAmount("IDR", 239000)).toMatch(/239.?000/);
  });
});
