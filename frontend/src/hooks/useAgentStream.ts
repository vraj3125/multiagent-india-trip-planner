import { useEffect } from "react";
import { api } from "@/api/client";
import type { AgentEvent } from "@/api/types";
import { useTripStore } from "@/store/trip";

/** Subscribe to the SSE progress stream of a trip; closes when the supervisor reports it is finished. */
export function useAgentStream(tripId: string | null, active: boolean) {
  useEffect(() => {
    if (!tripId || !active || typeof EventSource === "undefined") return;
    const events: AgentEvent[] = [];
    const es = new EventSource(api.streamUrl(tripId));
    es.onmessage = (m) => {
      const ev = JSON.parse(m.data) as AgentEvent;
      events.push(ev);
      useTripStore.getState().setProgress([...events]);
      if (ev.agent === "supervisor" && ev.status === "finished") es.close();
    };
    es.onerror = () => es.close();
    return () => es.close();
  }, [tripId, active]);
}
