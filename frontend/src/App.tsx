import { CheckCheck, CheckCircle2, Compass, Luggage, Map as MapIcon, RotateCcw } from "lucide-react";
import { BudgetPanel } from "@/components/BudgetPanel";
import { ChatPanel } from "@/components/ChatPanel";
import { CitationsPanel } from "@/components/CitationsPanel";
import { DisruptionMenu } from "@/components/DisruptionMenu";
import { ItineraryTimeline } from "@/components/ItineraryTimeline";
import { Landing } from "@/components/Landing";
import { MapView } from "@/components/MapView";
import { StayFoodPanel } from "@/components/StayFoodPanel";
import { TripsPage } from "@/components/TripsPage";
import { RequestMatch } from "@/components/RequestMatch";
import { TripSummary } from "@/components/TripSummary";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { VersionHistory } from "@/components/VersionHistory";
import { WarningsPanel } from "@/components/WarningsPanel";
import { useAgentStream } from "@/hooks/useAgentStream";
import { useApprove, useDisruption, useSend, useTrips, useVersion, useVersionActions, useVersions } from "@/hooks/useTrip";
import { cn } from "@/lib/utils";
import { useTripStore } from "@/store/trip";

export default function App() {
  const s = useTripStore();
  const { send, planning, updating } = useSend();
  const approve = useApprove();
  const disrupt = useDisruption();
  const { archive, restore, purge } = useVersionActions(s.tripId);
  const { data: trips = [] } = useTrips();
  const { data: versions = [] } = useVersions(s.tripId && s.itinerary ? s.tripId : null, `${s.itinerary?.version}-${s.status}`);
  const { data: viewed } = useVersion(s.tripId, s.viewVersion);
  const shown = s.viewVersion !== null && viewed ? viewed : s.itinerary;
  const busy = planning || updating || disrupt.isPending || archive.isPending || restore.isPending || purge.isPending;
  useAgentStream(s.tripId, planning);

  const latestApproved = s.approvedVersion !== null && s.itinerary?.version === s.approvedVersion;
  const approvedCount = trips.filter((t) => t.status === "booked_simulated").length;
  const canApprove = !!s.tripId && !!s.itinerary && s.viewVersion === null && !latestApproved && !busy;
  const warningCount = shown ? shown.flags.filter((f) => f.severity !== "info").length : 0;
  const inTrips = s.view === "trips";

  const nav = (active: boolean) => cn("inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition", active ? "bg-primary text-primary-foreground" : "hover:bg-muted");

  return (
    <div className="mx-auto min-h-full max-w-[1400px] px-3 pb-10 pt-3 sm:px-5">
      <header className="sticky top-0 z-30 -mx-3 mb-4 flex flex-wrap items-center justify-between gap-2 bg-background/85 px-3 py-2 backdrop-blur sm:-mx-5 sm:px-5">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary text-primary-foreground">
              <Compass className="h-5 w-5" />
            </span>
            <span className="font-display text-xl font-semibold">BharatVoyage</span>
          </div>
          <nav className="flex gap-1" aria-label="Sections">
            <button type="button" className={nav(!inTrips)} onClick={() => s.setView("plan")} data-testid="nav-plan">
              <MapIcon className="h-4 w-4" /> Plan
            </button>
            <button type="button" className={nav(inTrips)} onClick={() => { s.setJustApproved(false); s.setView("trips"); }} data-testid="nav-trips">
              <Luggage className="h-4 w-4" /> My trips
              {approvedCount > 0 && <Badge variant="outline" className={cn(inTrips && "border-white/60 text-primary-foreground")}>{approvedCount}</Badge>}
            </button>
          </nav>
        </div>
        {!inTrips && shown && (
          <div className="flex flex-wrap items-center gap-2">
            {s.status && (
              <Badge variant={s.status === "booked_simulated" ? "success" : "outline"} data-testid="trip-status">
                {s.status.replace(/_/g, " ")}
              </Badge>
            )}
            <DisruptionMenu
              disabled={!s.tripId || busy}
              onPick={(kind) => s.tripId && disrupt.mutate({ tripId: s.tripId, kind, startDay: Math.min(1, (s.itinerary?.days.length ?? 1) - 1) })}
            />
            <Button data-testid="approve-button" className="bg-accent" disabled={!canApprove || approve.isPending} onClick={() => s.tripId && approve.mutate(s.tripId)}>
              <CheckCheck className="h-4 w-4" /> {latestApproved ? `Approved v${s.approvedVersion}` : "Approve plan"}
            </Button>
            <Button variant="ghost" size="icon" aria-label="New trip" onClick={() => s.reset()}>
              <RotateCcw className="h-4 w-4" />
            </Button>
          </div>
        )}
      </header>

      {inTrips ? (
        <TripsPage />
      ) : !shown ? (
        <Landing
          onPlan={(t) => send(t)}
          planning={planning}
          awaitingAnswer={!!s.pendingTripId}
          events={s.progress}
          notice={s.messages.length && s.messages[s.messages.length - 1].role === "assistant" ? s.messages[s.messages.length - 1] : null}
        />
      ) : (
        <div className="space-y-4">
          {latestApproved && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-600/40 bg-emerald-600/10 p-3 text-sm" data-testid="approved-banner">
              <span className="inline-flex items-center gap-2 font-medium">
                <CheckCircle2 className="h-4 w-4 text-emerald-600" /> Version {s.approvedVersion} is approved. Further changes become a new version that needs approval again.
              </span>
              <Button size="sm" variant="outline" onClick={() => { s.setJustApproved(true); s.setView("trips"); }}>
                View confirmation
              </Button>
            </div>
          )}
          <TripSummary itinerary={shown} busy={busy} onComfort={(c) => send(`set comfort to ${c}`, `Set stay and food budget to ${c === "mid" ? "Comfort" : c}`)} />
          <RequestMatch itinerary={shown} />
          {busy && (
            <div className="rounded-xl bg-sky px-3 py-2 text-sm" role="status">
              Updating your plan…
            </div>
          )}
          {s.viewVersion !== null && (
            <div className="flex items-center justify-between rounded-xl border border-border bg-muted p-2 text-sm">
              Viewing version {s.viewVersion} (read-only)
              <Button size="sm" variant="outline" onClick={() => s.setViewVersion(null)}>
                Back to latest
              </Button>
            </div>
          )}
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
            <Tabs defaultValue="itinerary" className="min-w-0">
              <TabsList className="h-auto flex-wrap justify-start">
                <TabsTrigger value="itinerary">Itinerary</TabsTrigger>
                <TabsTrigger value="map">Map</TabsTrigger>
                <TabsTrigger value="stay">Stay &amp; Food</TabsTrigger>
                <TabsTrigger value="budget">Budget</TabsTrigger>
                <TabsTrigger value="warnings">Warnings{warningCount > 0 ? ` (${warningCount})` : ""}</TabsTrigger>
                <TabsTrigger value="sources">Sources</TabsTrigger>
                <TabsTrigger value="versions">Versions</TabsTrigger>
              </TabsList>
              <TabsContent value="itinerary">
                <ItineraryTimeline itinerary={shown} onSource={(id) => s.selectSource(id)} />
              </TabsContent>
              <TabsContent value="map">
                <MapView itinerary={shown} height={560} />
              </TabsContent>
              <TabsContent value="stay">
                <StayFoodPanel itinerary={shown} busy={busy} onChoose={(m) => send(m)} />
              </TabsContent>
              <TabsContent value="budget">
                <div className="rounded-2xl border border-border bg-card p-4 shadow-soft">
                  <BudgetPanel itinerary={shown} />
                </div>
              </TabsContent>
              <TabsContent value="warnings">
                <div className="rounded-2xl border border-border bg-card p-4 shadow-soft">
                  <WarningsPanel itinerary={shown} />
                </div>
              </TabsContent>
              <TabsContent value="sources">
                <div className="rounded-2xl border border-border bg-card p-4 shadow-soft">
                  <CitationsPanel itinerary={shown} selected={s.selectedSource} onSelect={(id) => s.selectSource(id)} />
                </div>
              </TabsContent>
              <TabsContent value="versions">
                <div className="rounded-2xl border border-border bg-card p-4 shadow-soft">
                  {s.tripId && (
                    <VersionHistory
                      tripId={s.tripId}
                      versions={versions}
                      current={s.viewVersion}
                      onView={s.setViewVersion}
                      onDelete={(v) => archive.mutate(v)}
                      onRestore={(v) => restore.mutate(v)}
                      onPurge={(v) => purge.mutate(v)}
                      busy={busy}
                    />
                  )}
                </div>
              </TabsContent>
            </Tabs>
            <aside className="lg:sticky lg:top-16 lg:h-[calc(100vh-6rem)]">
              <div className="flex h-[480px] flex-col rounded-2xl border border-border bg-card p-3 shadow-soft lg:h-full">
                <h2 className="font-display mb-2 text-lg font-semibold">Tweak your trip</h2>
                <ChatPanel onSend={(t) => send(t)} />
              </div>
            </aside>
          </div>
        </div>
      )}
    </div>
  );
}
