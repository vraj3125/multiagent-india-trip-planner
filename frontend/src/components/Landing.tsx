import { Compass, MapPinned, ShieldCheck, Sparkles, Wallet } from "lucide-react";
import { FormEvent, useState } from "react";
import type { AgentEvent } from "@/api/types";
import { PlanningProgress } from "@/components/PlanningProgress";
import { Button } from "@/components/ui/button";
import { EXAMPLES, REGIONS } from "@/lib/travel";

function Mountains() {
  return (
    <svg viewBox="0 0 1200 220" className="absolute inset-x-0 bottom-0 h-40 w-full" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0 220V140l120-70 110 80 150-110 130 100 140-90 160 120 120-80 140 90 130-60v200z" fill="rgba(255,255,255,0.10)" />
      <path d="M0 220v-50l140-60 130 70 170-90 150 100 150-80 170 90 140-60 150 50v130z" fill="rgba(255,255,255,0.16)" />
    </svg>
  );
}

interface Props {
  onPlan: (text: string) => void;
  planning: boolean;
  /** True while we are waiting for the answer to a clarifying question. */
  awaitingAnswer?: boolean;
  events: AgentEvent[];
  /** Latest assistant reply (a clarifying question or refusal) shown before any itinerary exists. */
  notice?: { text: string; tone?: string } | null;
}

export function Landing({ onPlan, planning, awaitingAnswer, events, notice }: Props) {
  const [text, setText] = useState("");

  function submit(e: FormEvent) {
    e.preventDefault();
    if (text.trim() && !planning) onPlan(text.trim());
  }

  return (
    <div className="space-y-10">
      <section className="sunset relative overflow-hidden rounded-2xl px-5 pb-28 pt-10 text-white shadow-soft sm:px-10 sm:pt-14">
        <div className="drift absolute right-10 top-8 h-24 w-24 rounded-full bg-amber-300/80 blur-[2px]" aria-hidden="true" />
        <Mountains />
        <div className="relative z-10 max-w-3xl">
          <p className="mb-3 inline-flex items-center gap-2 rounded-full bg-white/15 px-3 py-1 text-xs font-medium backdrop-blur">
            <Sparkles className="h-3.5 w-3.5" /> India-only trip planner · English, हिंदी, Hinglish
          </p>
          <h1 className="font-display text-4xl font-semibold leading-tight sm:text-5xl">Plan your India, day by day.</h1>
          <p className="mt-3 max-w-xl text-white/85">
            Tell us where, when and your budget. We build a realistic itinerary with permits, weather, stays and lunch spots, all priced in rupees.
          </p>

          <form onSubmit={submit} className="mt-6 rounded-xl bg-card p-2 text-foreground shadow-soft">
            {planning ? (
              <div className="p-4">
                <p className="mb-3 font-medium">Planning your trip…</p>
                <PlanningProgress events={events} />
              </div>
            ) : (
              <div className="flex flex-col gap-2 sm:flex-row">
                <textarea
                  data-testid="hero-input"
                  className="min-h-[64px] flex-1 resize-none rounded-lg bg-transparent p-3 text-sm outline-none placeholder:text-muted-foreground"
                  placeholder={awaitingAnswer ? "Reply with the missing details, e.g. from Delhi, 4 days, 2 adults" : "e.g. 5 day trip to Jaipur and Udaipur from Delhi starting 10 December 2026, 2 adults, budget 60000"}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) submit(e);
                  }}
                  aria-label="Describe your trip"
                />
                <Button type="submit" data-testid="hero-send" className="h-auto bg-accent px-6 py-3 text-base" disabled={!text.trim()}>
                  <Compass className="h-5 w-5" /> {awaitingAnswer ? "Continue" : "Plan my trip"}
                </Button>
              </div>
            )}
          </form>

          {!planning && notice?.text && (
            <p role="status" data-testid="landing-notice" className="mt-3 rounded-xl bg-white/90 px-4 py-3 text-sm font-medium text-slate-900 shadow-soft">
              {notice.text}
            </p>
          )}

          {!planning && (
            <div className="mt-4 flex flex-wrap gap-2">
              {EXAMPLES.map((e) => (
                <button
                  key={e.title}
                  type="button"
                  onClick={() => setText(e.text)}
                  className="rounded-full bg-white/15 px-3 py-1.5 text-xs font-medium backdrop-blur transition hover:bg-white/25"
                >
                  {e.emoji} {e.title}
                </button>
              ))}
            </div>
          )}
        </div>
      </section>

      <section aria-label="Regions we cover">
        <h2 className="font-display mb-3 text-xl font-semibold">Where we can take you</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {REGIONS.map((r) => (
            <div key={r.name} className="rise rounded-xl p-4 text-white shadow-soft" style={{ background: `linear-gradient(135deg, ${r.from}, ${r.to})` }}>
              <div className="text-3xl">{r.emoji}</div>
              <h3 className="mt-6 font-display text-lg font-semibold">{r.name}</h3>
              <p className="text-sm text-white/85">{r.blurb}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="grid gap-4 sm:grid-cols-3" aria-label="How it works">
        {[
          { icon: MapPinned, t: "Realistic days", d: "Opening hours, travel time, lunch breaks and rest days are checked by code, not guessed." },
          { icon: ShieldCheck, t: "Permits and safety", d: "Permit, season, road and altitude flags, each labelled so you know what to verify before travel." },
          { icon: Wallet, t: "Your budget, your comfort", d: "Pick Budget, Comfort or Premium for stays and meals. Every price shows whether it is live or estimated." },
        ].map(({ icon: Icon, t, d }) => (
          <div key={t} className="rounded-xl border border-border bg-card p-4 shadow-soft">
            <Icon className="mb-2 h-6 w-6 text-primary" />
            <h3 className="font-semibold">{t}</h3>
            <p className="mt-1 text-sm text-muted-foreground">{d}</p>
          </div>
        ))}
      </section>
    </div>
  );
}
