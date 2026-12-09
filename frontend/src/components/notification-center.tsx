import Link from "next/link";
import { Bell } from "lucide-react";

export function NotificationCenter() { return <Link href="/notifications" aria-label="Ouvrir les notifications" title="Notifications" className="relative grid size-10 place-items-center rounded-xl muted hover:bg-black/5 dark:hover:bg-white/5"><Bell className="size-[18px]" /></Link>; }
