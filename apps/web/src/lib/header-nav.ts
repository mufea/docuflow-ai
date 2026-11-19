export const GUEST_HEADER_LINKS = [
  { href: "/tools", label: "Tools" },
  { href: "/pricing", label: "Pricing" },
] as const;

export const SIGNED_IN_HEADER_LINKS = [
  { href: "/app/editor", label: "Editor" },
  { href: "/tools", label: "Tools" },
] as const;

export function headerNavLinks(signedIn: boolean) {
  return signedIn ? SIGNED_IN_HEADER_LINKS : GUEST_HEADER_LINKS;
}
