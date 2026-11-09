import type { Comfort } from "@/api/types";
import { cn } from "@/lib/utils";

const OPTIONS: { value: Comfort; label: string; hint: string }[] = [
  { value: "auto", label: "Auto", hint: "Match my budget" },
  { value: "budget", label: "Budget", hint: "Simple stays, local meals" },
  { value: "mid", label: "Comfort", hint: "Good hotels, nice meals" },
  { value: "premium", label: "Premium", hint: "Best stays and dining" },
];

/** Stay-and-food budget level. Changing it re-runs only stay, scheduling (lunch picks) and budget. */
export function ComfortSelect({ value, onChange, disabled }: { value: Comfort; onChange: (v: Comfort) => void; disabled?: boolean }) {
  return (
    <div role="radiogroup" aria-label="Stay and food budget" className="inline-flex rounded-lg bg-muted p-1" data-testid="comfort-select">
      {OPTIONS.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          title={o.hint}
          disabled={disabled}
          data-testid={`comfort-${o.value}`}
          onClick={() => value !== o.value && onChange(o.value)}
          className={cn(
            "rounded-md px-3 py-1.5 text-xs font-medium transition disabled:opacity-60",
            value === o.value ? "bg-card text-foreground shadow" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
