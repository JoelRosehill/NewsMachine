// Owner (unlocked with the access code) or guest (came in through the guest link: reads shared topics only).
// Known before the app first renders (see main.tsx); the server enforces it, this only shapes the interface.
export type Role = "owner" | "guest";

let current: Role = "owner";

export const isGuest = () => current === "guest";

export function setRole(role: Role | null) {
  current = role === "guest" ? "guest" : "owner";
}
