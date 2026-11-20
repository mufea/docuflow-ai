import { beforeEach, describe, expect, it, vi } from "vitest";
import { Auth } from "@/lib/api";
import { PASSWORD_RESET_SENT_MESSAGE, requestPasswordResetEmail } from "./password-reset";

vi.mock("@/lib/api", () => ({
  Auth: {
    forgot: vi.fn(),
  },
}));

describe("requestPasswordResetEmail", () => {
  beforeEach(() => {
    vi.mocked(Auth.forgot).mockReset();
  });

  it("sends a reset for the typed email", async () => {
    vi.mocked(Auth.forgot).mockResolvedValue({ ok: true });
    await requestPasswordResetEmail("ada@example.com");
    expect(Auth.forgot).toHaveBeenCalledWith("ada@example.com");
  });

  it("does not throw when sending fails", async () => {
    vi.mocked(Auth.forgot).mockRejectedValue(new Error("API is starting"));
    await expect(requestPasswordResetEmail("ada@example.com")).resolves.toBeUndefined();
  });

  it("uses the public confirmation copy", () => {
    expect(PASSWORD_RESET_SENT_MESSAGE).toBe("Email containing reset link has been sent. Thank you");
  });
});
