import {
  CalendarDays,
  ClipboardCheck,
  Gauge,
  Mail,
  Megaphone,
  MessagesSquare,
  ReceiptText,
  UserRound,
} from "lucide-react";

// `access`: the Access Control switch that can hide the page (owner request 2026-12-03).
export const navigationItems = [
  { href: "/dashboard", label: "Dashboard", icon: Gauge },
  { href: "/calendar", label: "Content Calendar", icon: CalendarDays, access: "feature.content_calendar" },
  // Approve videos or ask for changes (owner request 2026-12-08).
  { href: "/reviews", label: "Reviews", icon: ClipboardCheck, access: "page.reviews" },
  // Campaigns (owner request 2026-12-03): hidden unless the admin turns it on in Access Control.
  { href: "/campaigns", label: "Campaigns", icon: Megaphone, access: "page.campaigns", accessOff: true },
  { href: "/chat", label: "Chat", icon: MessagesSquare, access: "page.chat" },
  // Mail opens in its own tab (owner request 2026-11-15).
  { href: "/mail", label: "Mail", icon: Mail, access: "page.mail", newTab: true },
  { href: "/billing", label: "Billing", icon: ReceiptText, access: "page.billing" },
  { href: "/profile", label: "Profile", icon: UserRound },
] as const;
