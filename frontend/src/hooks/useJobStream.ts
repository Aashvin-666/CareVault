import { useEffect, useState } from "react";
import type { Job } from "../services/api";

export function useJobStream(enabled: boolean) {
  const [jobs, setJobs] = useState<Record<string, Job>>({});
  useEffect(() => {
    if (!enabled) return;
    const es = new EventSource("/api/v1/jobs/stream");
    es.onmessage = (e) => { const j = JSON.parse(e.data) as Job; setJobs((p) => ({ ...p, [j.job_id]: j })); };
    return () => es.close();
  }, [enabled]);
  return jobs;
}
