// Checks of a store's own website (Browser Use) for the current list, started from the
// compare page one store at a time: each takes a few minutes and costs Browser Use
// credits. When a check finishes, the comparison is fetched again, and for 6 hours it
// uses that store's website prices and stock. The server also checks the best stores
// of each comparison by itself and keeps them fresh (store_refresher.py); those running
// checks arrive with the comparison and are followed here the same way.

import { useEffect, useRef, useState } from "react";
import { getHealth, getStoreCheck, type ListItem, type SavedLocation, startStoreCheck, type StoreResult } from "./api";

export type StoreCheckState =
  | { status: "starting" }
  | { status: "running"; jobId: string; site: string | null }
  | { status: "failed"; error: string };

const POLL_MS = 5000;

export function useStoreChecks(
  location: SavedLocation,
  items: ListItem[],
  onFinished: () => void,
  comparedStores?: StoreResult[],
) {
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
  }, [location.canonicalName]);

  // Follow checks the server started on its own (or that outlived a page reload).
  const serverRunning = (comparedStores ?? [])
    .flatMap((store) => (store.runningCheck ? [`${store.name}\n${store.runningCheck.id}`] : []))
    .join("\n\n");
  useEffect(() => {
    if (!comparedStores) return;
    setChecks((previous) => {
      let next = previous;
      for (const store of comparedStores) {
        const job = store.runningCheck;
        const current = previous[store.name];
        if (!job || current?.status === "starting" || (current?.status === "running" && current.jobId === job.id)) continue;
        next = { ...next, [store.name]: { status: "running", jobId: job.id, site: job.site } };
      }
      return next;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [serverRunning]);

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

  function start(store: StoreResult) {
    const { lat, lng } = location;
    if (lat == null || lng == null) return;
    setChecks((previous) => ({ ...previous, [store.name]: { status: "starting" } }));
    startStoreCheck(store, items, { lat, lng })
      .then((job) =>
        setChecks((previous) => ({
          ...previous,
          [store.name]:
            job.status === "failed"
              ? { status: "failed", error: job.error ?? "The store check failed." }
              : { status: "running", jobId: job.id, site: job.site },
        })),
      )
      .catch((error: Error) =>
        setChecks((previous) => ({ ...previous, [store.name]: { status: "failed", error: error.message } })),
      );
  }

  // A check needs the search location's coordinates to find the store's branch.
  const available = configured && location.lat != null && location.lng != null;
  return { available, checks, start };
}

export type StoreChecks = ReturnType<typeof useStoreChecks>;
