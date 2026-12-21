import React from "react";

export function DiffViewer({ diffPatch }: { diffPatch: string }) {
  const lines = diffPatch.split(/\r?\n/);

  return (
    <pre className="overflow-x-auto rounded-md border border-border bg-[#080C14] p-3 font-mono text-xs leading-relaxed">
      {lines.map((line, idx) => {
        let cls = "text-slate-300";
        if (line.startsWith("+") && !line.startsWith("+++")) {
          cls = "bg-emerald-500/15 text-emerald-300 block px-1 -mx-1";
        } else if (line.startsWith("-") && !line.startsWith("---")) {
          cls = "bg-rose-500/15 text-rose-300 block px-1 -mx-1";
        } else if (line.startsWith("@@")) {
          cls = "text-blue-400 block";
        } else if (line.startsWith("---") || line.startsWith("+++")) {
          cls = "text-slate-400 font-semibold block";
        }
        return (
          <span key={idx} className={cls}>
            {line || " "}
            {"\n"}
          </span>
        );
      })}
    </pre>
  );
}
