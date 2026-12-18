import type { DocStatus } from "@/lib/api";
import { cn } from "@/lib/utils";

// DESIGN.md: green = current, amber = deprecated, red = removed / superseded / withdrawn.
const TONE: Record<DocStatus, string> = {
  current: "bg-emerald-50 text-emerald-800 ring-emerald-600/20",
  deprecated: "bg-amber-50 text-amber-800 ring-amber-600/20",
  superseded: "bg-red-50 text-red-800 ring-red-600/20",
  removed: "bg-red-50 text-red-800 ring-red-600/20",
  withdrawn: "bg-red-50 text-red-800 ring-red-600/20",
};

export function StatusChip({ status }: { status: DocStatus }) {
  return (
    <span className={cn("inline-flex items-center rounded px-1.5 py-0.5 text-xs font-medium ring-1 ring-inset", TONE[status])}>
      {status}
    </span>
  );
}
