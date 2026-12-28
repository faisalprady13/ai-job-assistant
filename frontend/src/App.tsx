import { useMemo, useState } from "react";
import { Moon, Sun } from "lucide-react";
import { toast } from "sonner";
import { useReport, useRunEvaluation, useSankey } from "@/api/queries";
import type { Filters } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApplicationSheet } from "@/features/applications/ApplicationSheet";
import { ApplicationsTable } from "@/features/applications/ApplicationsTable";
import { FilterBar } from "@/features/filters/FilterBar";
import { KpiTiles } from "@/features/kpis/KpiTiles";
import { Changes } from "@/features/proposals/Changes";
import { Proposals } from "@/features/proposals/Proposals";
import { Narrative } from "@/features/review/Narrative";
import { Sankey } from "@/features/sankey/Sankey";
import { SankeyLegend } from "@/features/sankey/SankeyLegend";
import { SankeyTable } from "@/features/sankey/SankeyTable";
import { HBarChart } from "@/features/stats/HBarChart";
import { ApplyHealth, BoardsTable, EmailsList } from "@/features/stats/Panels";
import { ScoreHistogram } from "@/features/stats/ScoreHistogram";
import { fmtDate } from "@/lib/format";
import { useTheme } from "@/lib/theme";

function Panel({ title, description, children, className }: { title: string; description?: string; children: React.ReactNode; className?: string }) {
  return (
    <Card className={className}>
      <CardHeader>
        <CardTitle><h2>{title}</h2></CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

export default function App() {
  const [filters, setFilters] = useState<Filters>({ range: "all", track: "", mode: "", lang: "" });
  const [selected, setSelected] = useState<{ label: string; ids: number[] } | null>(null);
  const [openApp, setOpenApp] = useState<number | null>(null);
  const report = useReport();
  const sankey = useSankey(filters);
  const evaluate = useRunEvaluation();
  const { resolvedTheme, setTheme } = useTheme();

  const apps = useMemo(() => sankey.data?.apps ?? [], [sankey.data]);
  const shown = useMemo(() => (selected ? apps.filter((a) => selected.ids.includes(a.id)) : apps), [apps, selected]);
  const r = report.data;
  const m = r?.report?.metrics;
  const lastSync = r ? (JSON.parse(r.mail_last_sync || "null") as string | null) : null;

  const select = (label: string, ids: number[]) => {
    setSelected({ label, ids });
    document.getElementById("applications")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  if (report.isError || sankey.isError) {
    return <main className="mx-auto max-w-3xl p-10 text-sm">Couldn't load the dashboard: {(report.error ?? sankey.error)?.message}</main>;
  }

  return (
    <main className="mx-auto max-w-[1240px] px-6 pt-6 pb-16">
      <header className="mb-4 flex items-start justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold">jobbot <span className="text-muted-foreground">· weekly review</span></h1>
          <p className="mt-1 text-sm text-[var(--viz-ink-muted)]">
            {r?.report ? `Week ${r.report.week} · generated ${fmtDate(r.report.created_at)} · match threshold ${r.threshold}`
              : r ? "No weekly report yet. Click “Run evaluation now” to create the first one." : "Loading…"}
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="icon" aria-label="Toggle dark mode" onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}>
            {resolvedTheme === "dark" ? <Sun /> : <Moon />}
          </Button>
          <Button variant="outline" disabled={evaluate.isPending}
            onClick={() => evaluate.mutate(undefined, { onSuccess: (x) => toast.success(x.message), onError: (e) => toast.error(e.message) })}>
            Run evaluation now
          </Button>
        </div>
      </header>

      <FilterBar value={filters} onChange={(f) => { setFilters(f); setSelected(null); }} />

      <div className={sankey.isPlaceholderData ? "opacity-50 transition-opacity" : "transition-opacity"}>
        {sankey.data && <KpiTiles s={sankey.data.stats} />}
        <Panel className="mb-4" title="What happened to your applications"
          description="Each band is a group of applications; its width is how many. Hover for details, click a stage to list its applications.">
          <SankeyLegend />
          {sankey.data && <Sankey data={sankey.data.sankey} apps={apps} onSelect={select} />}
          {sankey.data && <SankeyTable data={sankey.data.sankey} />}
        </Panel>

        <Card id="applications" className="mb-4 scroll-mt-4">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle><h2>{selected ? `Applications: ${selected.label} (${shown.length})` : `Applications (${shown.length})`}</h2></CardTitle>
            {selected && <Button variant="ghost" size="sm" onClick={() => setSelected(null)}>Show all</Button>}
          </CardHeader>
          <CardContent><ApplicationsTable apps={shown} onOpen={setOpenApp} /></CardContent>
        </Card>
      </div>

      <div className="mb-4 grid gap-4 lg:grid-cols-2">
        <Panel title="Improvements I propose" description="Nothing changes until you click Apply. Ethics rules and apply safeguards can't be changed from here.">
          <Proposals items={r?.proposals ?? []} />
          <h3 className="mt-5 mb-2 text-sm font-semibold text-muted-foreground">Recent changes</h3>
          <Changes items={r?.changes ?? []} />
        </Panel>
        <Panel title="My review of the week" description={r?.report ? `Week ${r.report.week}` : undefined}>
          <Narrative report={r?.report ?? null} />
        </Panel>
      </div>

      <div className="mb-4 grid gap-4 lg:grid-cols-2">
        <Panel title="Bot pipeline this week"><HBarChart rows={(m?.pipeline ?? []).map((s) => ({ label: s.stage, n: s.n }))} /></Panel>
        <Panel title="Why jobs were dropped"><HBarChart rows={(m?.filters ?? []).map((f) => ({ label: f.reason, n: f.n }))} /></Panel>
        <Panel title="Claude's fit scores this week">{m ? <ScoreHistogram bins={m.score_hist} threshold={r!.threshold} /> : null}</Panel>
        <Panel title="Apply bot health">{m ? <ApplyHealth m={m} /> : <p className="text-sm text-muted-foreground">No report yet.</p>}</Panel>
        <Panel title="Best boards (last 4 weeks)">{m ? <BoardsTable m={m} /> : null}</Panel>
        <Panel title="Recent job emails" description={lastSync ? `Last Gmail sync ${new Date(lastSync).toLocaleString()}` : "Gmail not connected yet"}>
          <EmailsList emails={r?.emails ?? []} onOpen={setOpenApp} />
        </Panel>
      </div>

      <ApplicationSheet id={openApp} jobUrl={apps.find((a) => a.id === openApp)?.job_url} onClose={() => setOpenApp(null)} />
    </main>
  );
}
