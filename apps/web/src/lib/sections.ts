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
  calendar: { title: "Calendar", summary: "See upcoming posts by date.", icon: CalendarDays },
  studio: { title: "Creative studio", summary: "Compose graphics and prepare reels.", icon: Palette },
  inbox: { title: "Inbox", summary: "Read customer conversations and draft replies.", icon: MessagesSquare },
  reviews: { title: "Reviews", summary: "Review outgoing content and sensitive cases.", icon: ClipboardCheck },
  brand: { title: "Brand", summary: "Set up your brand and choose visual references.", icon: SwatchBook },
  memory: { title: "Memory", summary: "Manage learned preferences and examples.", icon: History },
  settings: { title: "Settings", summary: "Manage connections, permissions and rules.", icon: Settings2 },
};
