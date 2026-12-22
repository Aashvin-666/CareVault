import { useQuery } from "@tanstack/react-query";
import { useApp } from "../app/AppContext";
import { api } from "../services/api";

export function useProfileId(): string | null {
  const { profileId } = useApp();
  const q = useQuery({ queryKey: ["profiles"], queryFn: () => api<{ id: string }[]>("/profiles") });
  return profileId ?? q.data?.[0]?.id ?? null;
}
