import { Auth } from "@/lib/api";

export const PASSWORD_RESET_SENT_MESSAGE = "Email containing reset link has been sent. Thank you";

export async function requestPasswordResetEmail(email: string): Promise<void> {
  try {
    await Auth.forgot(email);
  } catch {
    // Always show the same confirmation. Do not reveal missing accounts or send failures.
  }
}
