import { Send } from "lucide-react";
import { FormEvent, useEffect, useRef, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useSend } from "@/hooks/useTrip";
import { cn } from "@/lib/utils";
import { useTripStore } from "@/store/trip";

const QUICK = ["Make it cheaper", "Add a day", "Make it relaxed", "We are vegetarian", "Avoid flights"];

export function ChatPanel({ onSend }: { onSend?: (text: string) => void }) {
  const messages = useTripStore((s) => s.messages);
  const hasTrip = useTripStore((s) => !!s.itinerary);
  const own = useSend();
  const send = onSend ?? own.send;
  const busy = own.busy;
  const [text, setText] = useState("");
  const log = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // scroll only the chat log; scrollIntoView would also scroll the whole page
    const el = log.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length]);

  function submit(e: FormEvent) {
    e.preventDefault();
    const msg = text.trim();
    if (!msg || busy) return;
    setText("");
    send(msg);
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div ref={log} className="min-h-[160px] flex-1 space-y-2 overflow-y-auto pr-1" data-testid="chat-log" aria-live="polite">
        {messages.length === 0 && <p className="text-sm text-muted-foreground">Ask for changes any time: cheaper stays, another day, a slower pace…</p>}
        {messages.map((m) => (
          <div
            key={m.id}
            className={cn(
              "max-w-[92%] rounded-2xl px-3 py-2 text-sm",
              m.role === "user" ? "ml-auto bg-primary text-primary-foreground" : "bg-muted",
              m.tone === "warning" && "border border-amber-500/50",
              m.tone === "emergency" && "border-2 border-destructive",
            )}
          >
            <p>{m.text}</p>
            {m.emergency && (
              <ul className="mt-2 space-y-1">
                {m.emergency.numbers.map((n) => (
                  <li key={n.number} className="flex flex-wrap items-center gap-2 font-semibold">
                    {n.label}:{" "}
                    <a href={`tel:${n.number}`} className="underline">
                      {n.number}
                    </a>
                    {n.verify_before_release && <Badge variant="warning">verify before release</Badge>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
        {busy && <p className="text-xs text-muted-foreground">Updating your plan…</p>}
      </div>
      {hasTrip && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {QUICK.map((q) => (
            <button key={q} type="button" disabled={busy} onClick={() => send(q)} className="rounded-full border border-border bg-card px-2.5 py-1 text-xs hover:bg-muted disabled:opacity-50">
              {q}
            </button>
          ))}
        </div>
      )}
      <form onSubmit={submit} className="mt-2 flex gap-2">
        <textarea
          data-testid="chat-input"
          className="min-h-[44px] flex-1 resize-none rounded-xl border border-border bg-card p-2 text-sm"
          placeholder={hasTrip ? "Edit: remove Amer Fort, add Pushkar, set comfort to premium…" : "Describe your trip"}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) submit(e);
          }}
          aria-label="Message"
        />
        <Button type="submit" size="icon" data-testid="chat-send" disabled={busy || !text.trim()} aria-label="Send">
          <Send className="h-4 w-4" />
        </Button>
      </form>
    </div>
  );
}
