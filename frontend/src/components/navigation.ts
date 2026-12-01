import { LayoutDashboard, Upload, AudioLines, Library, Files, Search, BookOpen, ListChecks, ChartNoAxesCombined, Settings2 } from "lucide-react";

export const sections = [
  { name: "Workspace", links: [
    { path: "/", label: "Dashboard", icon: LayoutDashboard },
    { path: "/upload", label: "Upload", icon: Upload },
    { path: "/live", label: "Live Recording", icon: AudioLines },
    { path: "/recordings", label: "Recordings", icon: Library },
    { path: "/documents", label: "Documents", icon: Files },
  ]},
  { name: "Knowledge", links: [
    { path: "/search", label: "Search", icon: Search },
    { path: "/study-tools", label: "Study Tools", icon: BookOpen },
    { path: "/tasks", label: "Tasks", icon: ListChecks },
    { path: "/analytics", label: "Analytics", icon: ChartNoAxesCombined },
  ]},
  { name: "Preferences", links: [{ path: "/settings", label: "Settings", icon: Settings2 }] },
];
export const links = sections.flatMap(section => section.links);
