export const GUEST_HEADER_LINKS = [
  { href: "/tools", label: "Tools" },
  { href: "/pricing", label: "Pricing" },
  { href: "/app/assistant", label: "AI assistant" },
] as const;

export function headerNavLinks(signedIn: boolean) {
  return signedIn ? [] : GUEST_HEADER_LINKS;
}
