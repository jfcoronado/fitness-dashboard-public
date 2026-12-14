import { Bike, ChartLine, Dumbbell, Ellipsis, LayoutDashboard, type LucideIcon, Moon, Scale, Settings, Utensils } from "lucide-react";

export type Page = {
  path: string;
  label: string;
  /** Label in the phone tab bar. */
  short: string;
  icon: LucideIcon;
  description: string;
};

export const PAGES: Page[] = [
  { path: "/", label: "Dashboard", short: "Home", icon: LayoutDashboard, description: "This week at a glance." },
  {
    path: "/overview",
    label: "Overview",
    short: "Trends",
    icon: ChartLine,
    description: "Long-term trends for weight, recovery, calories and activity.",
  },
  {
    path: "/body",
    label: "Body",
    short: "Body",
    icon: Scale,
    description: "Weight, body fat, lean mass and BMI.",
  },
  {
    path: "/recovery",
    label: "Recovery",
    short: "Recovery",
    icon: Moon,
    description: "Sleep, HRV, resting heart rate and recovery score.",
  },
  {
    path: "/cardio",
    label: "Cardio",
    short: "Cardio",
    icon: Bike,
    description: "Rides and runs from Strava, plus planned rides.",
  },
  {
    path: "/nutrition",
    label: "Nutrition",
    short: "Food",
    icon: Utensils,
    description: "Calories and macros from FatSecret.",
  },
  {
    path: "/gym",
    label: "Gym",
    short: "Gym",
    icon: Dumbbell,
    description: "Workouts from Hevy, volume and muscle groups.",
  },
];

/** Connections, syncs and the Apple Health token: below the pages in the sidebar, in "More" on phones. */
export const SETTINGS: Page = {
  path: "/settings",
  label: "Settings",
  short: "Settings",
  icon: Settings,
  description: "Connect services, sync now and Apple Health.",
};

/** The "More" screen on phones: pages that do not fit in the tab bar, plus the account. */
export const MORE: Page = { path: "/more", label: "More", short: "More", icon: Ellipsis, description: "" };

// Phones get five tabs (the iOS convention): the most used pages and "More" for the rest.
export const TAB_PATHS = ["/", "/body", "/cardio", "/nutrition", MORE.path];

export function findPage(path: string): Page | undefined {
  return [...PAGES, SETTINGS, MORE].find((page) => page.path === path);
}

