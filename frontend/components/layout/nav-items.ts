import {
  Bell, Bookmark, Bot, Boxes, Cpu, FlaskConical, GitBranch, Home, LineChart, Newspaper, PlayCircle, Sparkles, Star,
  UserRound, Wrench, type LucideIcon,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  auth?: boolean;
}

export const NAV_ITEMS: NavItem[] = [
  { href: "/", label: "AI Today", icon: Home },
  { href: "/dashboard", label: "For you", icon: Sparkles, auth: true },
  { href: "/latest", label: "Latest", icon: Newspaper },
  { href: "/models", label: "Models", icon: Cpu },
  { href: "/research", label: "Research radar", icon: FlaskConical },
  { href: "/tools", label: "Tools & releases", icon: Wrench },
  { href: "/open-source", label: "Open source", icon: GitBranch },
  { href: "/videos", label: "Videos & podcasts", icon: PlayCircle },
  { href: "/trends", label: "Trends", icon: LineChart },
  { href: "/briefing", label: "Daily briefing", icon: Star },
  { href: "/categories", label: "Topics", icon: Boxes },
  { href: "/assistant", label: "Ask AI Pulse", icon: Bot },
  { href: "/alerts", label: "Alerts", icon: Bell, auth: true },
  { href: "/bookmarks", label: "Saved", icon: Bookmark, auth: true },
  { href: "/following", label: "Following", icon: UserRound, auth: true },
];
