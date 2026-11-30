// Checks of a store's own website (Browser Use) for the current list, started from the
// compare page one store at a time: each takes a few minutes and costs Browser Use
// credits. Items that branch was checked for in the last 6 hours (by anyone) are reused,
// so only the rest are searched. When a check finishes, the comparison is fetched again,
// and for 6 hours it uses that store's website prices and stock.

import { useEffect, useRef, useState } from "react";
import { type CheckableStore, getHealth, getStoreCheck, type ListItem, type SavedLocation, startStoreCheck } from "./api";

export type StoreCheckState =
  | { status: "starting" }
  | { status: "running"; jobId: string; site: string | null }
  | { status: "failed"; error: string };

const POLL_MS = 5000;

export function useStoreChecks(location: SavedLocation, items: ListItem[], onFinished: () => void) {
  const [configured, setConfigured] = useState(false);
  const [checks, setChecks] = useState<Record<string, StoreCheckState>>({});
  const finished = useRef(onFinished);
  finished.current = onFinished;

  // The button only shows when the server has the keys a check needs.
  useEffect(() => {
    const controller = new AbortController();
    getHealth(controller.signal)
      .then((health) => setConfigured(health.storeChecksConfigured))
      .catch(() => setConfigured(false));
    return () => controller.abort();
  }, []);

  // Checks belong to one location.
  useEffect(() => {
    setChecks({});
  }, [location.canonicalName, location.lat, location.lng]);

  const running = Object.entries(checks).flatMap(([storeName, check]) =>
    check.status === "running" ? [[storeName, check.jobId] as const] : [],
  );
  const runningKey = running.map(([storeName, jobId]) => `${storeName}\n${jobId}`).join("\n\n");

  useEffect(() => {
    if (running.length === 0) return;
    const controller = new AbortController();
    const timer = window.setInterval(() => {
      for (const [storeName, jobId] of running) {
        getStoreCheck(jobId, controller.signal)
          .then((job) => {
            if (job.status === "running") {
              if (job.site) {
                setChecks((previous) =>
                  previous[storeName]?.status === "running"
                    ? { ...previous, [storeName]: { status: "running", jobId, site: job.site } }
                    : previous,
                );
              }
              return;
            }
            setChecks((previous) => {
              const next = { ...previous };
              if (job.status === "done") delete next[storeName];
              else next[storeName] = { status: "failed", error: job.error ?? "The store check failed." };
              return next;
            });
            if (job.status === "done") finished.current();
          })
          .catch((error: Error) => {
            if (controller.signal.aborted) return;
            setChecks((previous) => ({ ...previous, [storeName]: { status: "failed", error: error.message } }));
          });
      }
    }, POLL_MS);
    return () => {
      window.clearInterval(timer);
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runningKey]);

  function start(store: CheckableStore) {
    const { lat, lng } = location;
    if (lat == null || lng == null) return;
    setChecks((previous) => ({ ...previous, [store.name]: { status: "starting" } }));
    startStoreCheck(store, items, { lat, lng })
      .then((job) => {
        setChecks((previous) => {
          const next = { ...previous };
          if (job.status === "failed") next[store.name] = { status: "failed", error: job.error ?? "The store check failed." };
          else if (job.status === "running") next[store.name] = { status: "running", jobId: job.id, site: job.site };
          else delete next[store.name]; // every item was checked in the last 6 hours: nothing to search
          return next;
        });
        if (job.status === "done") finished.current();
      })
      .catch((error: Error) =>
        setChecks((previous) => ({ ...previous, [store.name]: { status: "failed", error: error.message } })),
      );
  }

  // A check needs the search location's coordinates to find the store's branch.
  const available = configured && location.lat != null && location.lng != null;
  return { available, checks, start };
}

export type StoreChecks = ReturnType<typeof useStoreChecks>;
