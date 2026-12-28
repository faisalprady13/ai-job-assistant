import { toast } from "sonner";
import { useUndoChange } from "@/api/queries";
import type { Change } from "@/api/types";
import { Button } from "@/components/ui/button";
import { fmtDate } from "@/lib/format";

export function Changes({ items }: { items: Change[] }) {
  const undo = useUndoChange();
  if (!items.length) return <p className="text-sm text-muted-foreground">No changes applied yet.</p>;
  return (
    <ul className="space-y-2">
      {items.map((c) => (
        <li key={c.id} className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm">
          <span>{c.undone ? "↩ Undone: " : "✓ "}{c.summary}</span>
          <span className="ml-auto text-[11px] text-[var(--viz-ink-muted)]">{fmtDate(c.at)}</span>
          {!c.undone && (
            <Button size="sm" variant="outline" disabled={undo.isPending}
              onClick={() => undo.mutate(c.id, { onSuccess: (r) => toast.success(r.message), onError: (e) => toast.error(e.message) })}>
              Undo
            </Button>
          )}
        </li>
      ))}
    </ul>
  );
}
