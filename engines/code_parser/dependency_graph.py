"""Cross-file module dependency graph and circular-import detector."""

from dataclasses import dataclass, field
from pathlib import Path

from engines.code_parser.python_ast import ParsedFileSummary


@dataclass
class DependencyGraphReport:
    nodes: list[str] = field(default_factory=list)
    edges: list[dict[str, str]] = field(default_factory=list)
    circular_dependencies: list[list[str]] = field(default_factory=list)
    high_fan_in_modules: list[dict] = field(default_factory=list)


def _module_name_from_path(rel_path: str) -> str:
    p = Path(rel_path)
    parts = list(p.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def build_dependency_graph(summaries: list[ParsedFileSummary]) -> DependencyGraphReport:
    """Resolve internal module imports across parsed Python files and detect cycles."""
    module_to_file: dict[str, str] = {}
    for s in summaries:
        mod = _module_name_from_path(s.file_path)
        if mod:
            module_to_file[mod] = s.file_path

    nodes = sorted(s.file_path for s in summaries)
    adj: dict[str, set[str]] = {n: set() for n in nodes}
    in_degree: dict[str, int] = {n: 0 for n in nodes}
    edges: list[dict[str, str]] = []

    for s in summaries:
        src_file = s.file_path
        for imp in s.imports:
            # Match longest module prefix in internal project
            parts = imp.split(".")
            matched_target: str | None = None
            for i in range(len(parts), 0, -1):
                candidate = ".".join(parts[:i])
                if candidate in module_to_file:
                    matched_target = module_to_file[candidate]
                    break
            if matched_target and matched_target != src_file and matched_target not in adj[src_file]:
                adj[src_file].add(matched_target)
                in_degree[matched_target] = in_degree.get(matched_target, 0) + 1
                edges.append({"source": src_file, "target": matched_target})

    # Detect simple cycles with DFS
    cycles: list[list[str]] = []
    seen_cycle_keys: set[tuple[str, ...]] = set()
    visiting: list[str] = []
    visited: set[str] = set()

    def _dfs(node: str) -> None:
        visiting.append(node)
        for nxt in sorted(adj.get(node, ())):
            if nxt in visiting:
                idx = visiting.index(nxt)
                cycle = visiting[idx:] + [nxt]
                canon = tuple(sorted(set(cycle)))
                if canon not in seen_cycle_keys:
                    seen_cycle_keys.add(canon)
                    cycles.append(cycle)
            elif nxt not in visited:
                _dfs(nxt)
        visiting.pop()
        visited.add(node)

    for n in nodes:
        if n not in visited:
            _dfs(n)

    high_fan_in = [
        {"file": f, "dependents": deg}
        for f, deg in sorted(in_degree.items(), key=lambda x: -x[1])
        if deg >= 2
    ]

    return DependencyGraphReport(
        nodes=nodes,
        edges=edges,
        circular_dependencies=cycles,
        high_fan_in_modules=high_fan_in,
    )
