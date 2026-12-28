import { toast } from "sonner";
import { useApplication, useSaveStages } from "@/api/queries";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { fmtDate } from "@/lib/format";
import { ICON } from "@/features/sankey/layout";
import { StageEditor } from "./StageEditor";
import { stageRole } from "./outcome";

const SOURCE = { manual: "edited by you", rule: "no news (rule)", email: "from email", app: "recorded" } as const;

function Timeline({ items }: { items: { key: string; role?: string; title: string; meta: string }[] }) {
  return (
    <ol className="mb-3 ml-1.5 border-l-2 border-[var(--viz-grid)]">
      {items.map((it) => (
        <li key={it.key} className="relative py-1.5 pl-4">
          <span
            aria-hidden
            className="absolute top-3 -left-[7px] size-3 rounded-full border-2 border-card"
            style={{ background: `var(--viz-${it.role ?? "applied"})` }}
          />
          <div className="text-sm">{it.title}</div>
          <div className="text-xs text-muted-foreground">{it.meta}</div>
        </li>
      ))}
    </ol>
  );
}

export function ApplicationSheet({ id, jobUrl, onClose }: { id: number | null; jobUrl?: string | null; onClose: () => void }) {
  const q = useApplication(id);
  const save = useSaveStages(id ?? -1);
  const d = q.data;

  return (
    <Sheet open={id !== null} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-[460px]">
        <SheetHeader>
          <SheetTitle>{d?.app.company ?? "…"}</SheetTitle>
          <SheetDescription>{d ? `${d.app.title ?? ""} · applied ${fmtDate(d.app.at)}` : "Loading…"}</SheetDescription>
        </SheetHeader>
        {d && (
          <div className="px-4 pb-6">
            {jobUrl && <a className="text-sm underline" href={jobUrl} target="_blank" rel="noopener noreferrer">Open posting ↗</a>}
            <h3 className="mt-4 mb-2 text-sm font-semibold text-muted-foreground">Timeline</h3>
            <Timeline items={d.stages.map((s) => ({
              key: `s${s.id}`, role: stageRole(s),
              title: `${ICON[s.kind] ?? ""}${s.label ?? s.kind}`, meta: `${fmtDate(s.at)} · ${SOURCE[s.source]}`,
            }))} />
            {d.emails.length > 0 && (
              <>
                <h3 className="mb-2 text-sm font-semibold text-muted-foreground">Emails</h3>
                <Timeline items={d.emails.map((e, i) => ({
                  key: `e${i}`, title: e.subject ?? e.event, meta: `${fmtDate(e.received_at)} · ${e.event} · ${e.summary ?? ""}`,
                }))} />
              </>
            )}
            <h3 className="mb-1 text-sm font-semibold text-muted-foreground">Correct the path</h3>
            <p className="mb-3 text-xs text-muted-foreground">
              Missed a phone interview or a rejection? Edit the steps after “Applied”. Your version wins over what I
              inferred from emails.
            </p>
            <StageEditor
              key={d.stages.map((s) => s.id).join(",")}
              initial={d.stages}
              saving={save.isPending}
              onSave={(stages) => save.mutate(stages, {
                onSuccess: () => toast.success("Path saved"),
                onError: (e) => toast.error(`Couldn't save: ${e.message}`),
              })}
            />
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
