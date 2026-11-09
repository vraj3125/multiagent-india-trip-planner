import { Zap } from "lucide-react";
import type { DisruptionKind } from "@/api/types";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";

const ITEMS: { kind: DisruptionKind; label: string }[] = [
  { kind: "train_delay", label: "Train delay (3 h)" },
  { kind: "road_closure", label: "Road closure" },
  { kind: "weather_alert", label: "Weather alert" },
];

export function DisruptionMenu({ disabled, onPick }: { disabled?: boolean; onPick: (k: DisruptionKind) => void }) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" disabled={disabled} data-testid="disrupt-trigger">
          <Zap className="h-4 w-4" /> Simulate disruption
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {ITEMS.map((i) => (
          <DropdownMenuItem key={i.kind} data-testid={`disrupt-${i.kind}`} onSelect={() => onPick(i.kind)}>
            {i.label}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
