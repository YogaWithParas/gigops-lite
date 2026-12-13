import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

// Which menu link is "current": the one whose address matches the page, or
// the longest one the page sits under (so /crew/jobs/job-301 lights up /crew,
// while /worker/payouts lights up only My Payouts, not My Tasks).
export function activeHref(pathname: string, items: { href: string }[]): string | undefined {
  return items
    .filter((item) => pathname === item.href || (item.href !== "/" && pathname.startsWith(`${item.href}/`)))
    .sort((a, b) => b.href.length - a.href.length)[0]?.href
}
