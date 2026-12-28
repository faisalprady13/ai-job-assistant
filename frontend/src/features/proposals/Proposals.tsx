import { useState } from "react";
import { toast } from "sonner";
import { useProposalAction } from "@/api/queries";
import type { Proposal } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export const needsAnswer = (p: Proposal) => p.type === "add_extra_fact" && Boolean(p.params.question);

function ProposalCard({ p }: { p: Proposal }) {
  const [answer, setAnswer] = useState("");
  const act = useProposalAction();
  const run = (action: "apply" | "dismiss") =>
    act.mutate(
      { id: p.id, action, answer: needsAnswer(p) && action === "apply" ? answer : undefined },
      { onSuccess: (r) => toast.success(r.message), onError: (e) => toast.error(`Not applied: ${e.message}`) },
    );
  const blocked = needsAnswer(p) && !answer.trim();
  return (
    <article className="rounded-lg border px-3 py-2.5">
      <h4 className="font-semibold">{p.title}</h4>
      <p className="mt-0.5 mb-2 text-sm text-muted-foreground">{p.rationale}</p>
      <div className="flex flex-wrap items-center gap-2">
        {needsAnswer(p) && (
          <Input
            className="min-w-52 flex-1"
            aria-label="Your answer"
            placeholder="Your answer (saved to config as a fact the bot can reuse)"
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
          />
        )}
        <Button size="sm" disabled={act.isPending || blocked} onClick={() => run("apply")}>Apply</Button>
        <Button size="sm" variant="outline" disabled={act.isPending} onClick={() => run("dismiss")}>Dismiss</Button>
        <span className="ml-auto text-[11px] text-[var(--viz-ink-muted)]">week {p.week}</span>
      </div>
    </article>
  );
}

export function Proposals({ items }: { items: Proposal[] }) {
  if (!items.length) return <p className="text-sm text-muted-foreground">Nothing to change right now.</p>;
  return <div className="space-y-2.5">{items.map((p) => <ProposalCard key={p.id} p={p} />)}</div>;
}
