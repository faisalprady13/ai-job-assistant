import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson, postJson } from "./client";
import type { ActionResult, AppDetail, Filters, ReportResponse, SankeyResponse, StageInput } from "./types";

export const keys = {
  report: ["report"] as const,
  sankey: (f: Filters) => ["sankey", f] as const,
  app: (id: number) => ["app", id] as const,
};

export function useReport() {
  return useQuery({ queryKey: keys.report, queryFn: () => getJson<ReportResponse>("/api/report") });
}

export function useSankey(f: Filters) {
  const q = new URLSearchParams({ range: f.range, track: f.track, mode: f.mode, lang: f.lang });
  return useQuery({
    queryKey: keys.sankey(f),
    queryFn: () => getJson<SankeyResponse>(`/api/sankey?${q}`),
    placeholderData: keepPreviousData, // dataviz: refetch keeps the previous frame (dimmed), no flash
  });
}

export function useApplication(id: number | null) {
  return useQuery({
    queryKey: keys.app(id ?? -1),
    queryFn: () => getJson<AppDetail>(`/api/applications/${id}`),
    enabled: id !== null,
  });
}

function useInvalidateAll() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries();
}

export function useSaveStages(appId: number) {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (stages: StageInput[]) => postJson<AppDetail>(`/api/applications/${appId}/stages`, { stages }),
    onSuccess: invalidate,
  });
}

export function useProposalAction() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ id, action, answer }: { id: number; action: "apply" | "dismiss"; answer?: string }) =>
      postJson<ActionResult>(`/api/proposals/${id}/${action}`, answer !== undefined ? { answer } : {}),
    onSuccess: invalidate,
  });
}

export function useUndoChange() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (id: number) => postJson<ActionResult>(`/api/changes/${id}/undo`),
    onSuccess: invalidate,
  });
}

export function useRunEvaluation() {
  return useMutation({ mutationFn: () => postJson<ActionResult>("/api/evaluate") });
}
