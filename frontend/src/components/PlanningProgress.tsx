import { Check, Loader2 } from "lucide-react";
import type { AgentEvent } from "@/api/types";
import { currentStage, STAGES } from "@/lib/travel";
import { cn } from "@/lib/utils";

/** Friendly planning steps; never exposes internal guard or agent names. */
export function PlanningProgress({ events, className }: { events: AgentEvent[]; className?: string }) {
  const cur = Math.max(0, currentStage(events));
  return (
    <ol className={cn("space-y-2", className)} data-testid="progress" aria-live="polite">
      {STAGES.map((s, i) => (
        <li key={s.label} className={cn("flex items-center gap-3 text-sm transition-opacity", i > cur && "opacity-40")}>
          <span
            className={cn(
              "flex h-6 w-6 items-center justify-center rounded-full border text-xs",
              i < cur ? "border-emerald-500 bg-emerald-500 text-white" : i === cur ? "border-accent text-accent" : "border-border",
            )}
          >
            {i < cur ? <Check className="h-3.5 w-3.5" /> : i === cur ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : i + 1}
          </span>
          {s.label}
        </li>
      ))}
    </ol>
  );
}
