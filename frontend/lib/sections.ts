import {
  ChartNoAxesCombined,
  Megaphone,
  CalendarDays,
  Palette,
  MessagesSquare,
  ClipboardCheck,
  SwatchBook,
  History,
  Settings2,
} from "lucide-react";

export const sections = {
  dashboard: { title: "Dashboard", summary: "Review performance and customer trends.", icon: ChartNoAxesCombined },
  campaigns: { title: "Campaigns", summary: "Plan posts and manage drafts.", icon: Megaphone },
  calendar: { title: "Calendar", summary: "Review scheduled drafts and see approved posts in your local time zone.", icon: CalendarDays },
  studio: { title: "Creative studio", summary: "Compose graphics and prepare reels.", icon: Palette },
  inbox: { title: "Inbox", summary: "Read customer conversations and draft replies.", icon: MessagesSquare },
  reviews: { title: "Reviews", summary: "Review outgoing content and sensitive cases.", icon: ClipboardCheck },
  brand: { title: "Brand", summary: "Set up your brand and choose visual references.", icon: SwatchBook },
  memory: { title: "Memory", summary: "Save facts and examples for future drafts.", icon: History },
  settings: { title: "Settings", summary: "Check access, control publishing and set message retention.", icon: Settings2 },
};
