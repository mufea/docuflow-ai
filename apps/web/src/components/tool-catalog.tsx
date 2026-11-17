"use client";

import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import { ToolCard } from "@/components/tool-card";
import { Input } from "@/components/ui/input";
import { GroupIcon, TOOL_GROUP_META } from "@/lib/tool-visuals";
import { TOOLS, type ToolDefinition } from "@/lib/tools";

const groups: ToolDefinition["group"][] = ["edit", "convert", "ai"];

export function ToolCatalog() {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState<"all" | ToolDefinition["group"]>("all");

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return TOOLS.filter((tool) => {
      const matchesGroup = active === "all" || tool.group === active;
      const matchesQuery =
        !needle ||
        tool.name.toLowerCase().includes(needle) ||
        tool.description.toLowerCase().includes(needle);
      return matchesGroup && matchesQuery;
    });
  }, [active, query]);

  return (
    <div>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap gap-2">
          <FilterChip label="All tools" selected={active === "all"} onClick={() => setActive("all")} />
          {groups.map((group) => (
            <FilterChip
              key={group}
              label={TOOL_GROUP_META[group].title}
              selected={active === group}
              onClick={() => setActive(group)}
            />
          ))}
        </div>
        <label className="relative w-full sm:max-w-xs">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search merge, OCR, Word…"
            className="h-10 pl-9"
            aria-label="Search tools"
          />
        </label>
      </div>

      {groups
        .filter((group) => active === "all" || active === group)
        .map((group) => {
          const tools = filtered.filter((tool) => tool.group === group);
          if (tools.length === 0) return null;
          const meta = TOOL_GROUP_META[group];
          return (
            <section key={group} className="mt-10">
              <div className="mb-4 flex items-start gap-3">
                <span className="mt-0.5 flex size-10 items-center justify-center rounded-2xl bg-primary/10 text-primary">
                  <GroupIcon group={group} className="size-5" />
                </span>
                <div>
                  <h2 className="font-heading text-2xl">{meta.title}</h2>
                  <p className="text-sm text-muted-foreground">{meta.description}</p>
                </div>
              </div>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {tools.map((tool) => (
                  <ToolCard key={tool.slug} tool={tool} />
                ))}
              </div>
            </section>
          );
        })}

      {filtered.length === 0 && (
        <p className="mt-12 rounded-2xl bg-card p-8 text-center text-muted-foreground ring-1 ring-foreground/10">
          No tools match that search. Try merge, compress, or OCR.
        </p>
      )}
    </div>
  );
}

function FilterChip({
  label,
  selected,
  onClick,
}: {
  label: string;
  selected: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-full px-3.5 py-1.5 text-sm transition ${
        selected ? "bg-primary text-primary-foreground shadow-sm" : "bg-secondary text-secondary-foreground hover:bg-muted"
      }`}
    >
      {label}
    </button>
  );
}
