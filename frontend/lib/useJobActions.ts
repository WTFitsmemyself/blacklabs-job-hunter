"use client";
import { useCallback } from "react";
import { apiJson } from "./api";
import type { Job } from "./api";

export function useJobState(onChange: (job: Job, state: Job["state"]) => void) {
  return useCallback(async (job: Job, s: "saved" | "dismissed" | "none") => {
    try {
      await apiJson(`/jobs/${job.id}/state`, "POST", { state: s });
      onChange(job, s === "none" ? null : s);
    } catch {}
  }, [onChange]);
}
