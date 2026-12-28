import type { Filters } from "@/api/types";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const ALL = "__all"; // Radix Select can't use "" as an item value
const FIELDS: { key: keyof Filters; label: string; options: [string, string][] }[] = [
  { key: "range", label: "Applied in", options: [["all", "All time"], ["365", "Last 12 months"], ["90", "Last 3 months"], ["28", "Last 4 weeks"]] },
  { key: "track", label: "Track", options: [[ALL, "All tracks"], ["primary", "Full-stack / Frontend"], ["ai", "AI / LLM"], ["java", "Java / Spring"], ["dx", "DevEx / Tooling"]] },
  { key: "mode", label: "Applied via", options: [[ALL, "Bot + manual"], ["auto", "Bot (auto-apply)"], ["manual", "Manual"]] },
  { key: "lang", label: "Posting language", options: [[ALL, "DE + EN"], ["en", "English"], ["de", "German"]] },
];

/** One row, above everything it scopes (dataviz rule: date range first). */
export function FilterBar({ value, onChange }: { value: Filters; onChange: (f: Filters) => void }) {
  return (
    <nav aria-label="Filters" className="mb-4 flex flex-wrap gap-3.5">
      {FIELDS.map((f) => (
        <div key={f.key} className="flex flex-col gap-1">
          <Label htmlFor={`f-${f.key}`} className="text-xs font-normal text-muted-foreground">{f.label}</Label>
          <Select
            value={value[f.key] === "" ? ALL : value[f.key]}
            onValueChange={(v) => onChange({ ...value, [f.key]: v === ALL ? "" : v } as Filters)}
          >
            <SelectTrigger id={`f-${f.key}`} className="min-w-40 bg-card"><SelectValue /></SelectTrigger>
            <SelectContent>
              {f.options.map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
      ))}
    </nav>
  );
}
