from collections import defaultdict, deque

from lib.runevent import column_lineage_facet, dataset, to_wire
from lib.types import ColumnEdge, ColumnRef, DatasetRef, ImpactResult, RunContext


def reachable(origin: ColumnRef, edges: set[ColumnEdge]) -> dict[ColumnRef, list[ColumnRef]]:
    """Cấp sẵn: duyệt theo chiều rộng, trả {cột tới được: đường đi từ origin}, kể cả origin."""
    neighbors = defaultdict(list)
    for edge in sorted(edges):
        neighbors[edge.source].append(edge.target)
    visited = {origin: [origin]}
    queue = deque([origin])
    while queue:
        node = queue.popleft()
        for child in neighbors[node]:
            if child not in visited:
                visited[child] = visited[node] + [child]
                queue.append(child)
    return visited


def build_run_event(
    context: RunContext,
    event_type: str,
    inputs: list[DatasetRef],
    outputs: list[DatasetRef],
    column_edges: list[ColumnEdge],
) -> dict:
    """Nhận ngữ cảnh run, loại sự kiện, danh sách dataset vào, ra và cạnh cấp cột.
    Trả đối tượng RunEvent hợp lệ theo schema OpenLineage kèm facet thích hợp.
    """
    if event_type not in {"START", "COMPLETE", "FAIL"}:
        raise ValueError("Loại sự kiện lineage chưa được hỗ trợ")

    sources = [dataset(ref) for ref in sorted(inputs)]
    if event_type == "COMPLETE":
        targets = [
            dataset(ref, column_lineage_facet(ref, column_edges))
            for ref in sorted(outputs)
        ]
    else:
        targets = []

    return to_wire(context, event_type, sources, targets)


def trace_impact(
    events: list[dict],
    origin: ColumnRef,
    run_ids: set[str],
    expected_edges: set[ColumnEdge],
) -> ImpactResult:
    """Nhận RunEvent, cột gốc, tập runId của lô và tập cạnh kỳ vọng.
    Trả ImpactResult(coverage, observed_edges, impacts, paths).
    """
    # 1. Gom sự kiện theo runId thuộc batch
    by_run: dict[str, list[dict]] = defaultdict(list)
    for ev in events:
        run_id = ev.get("run", {}).get("runId")
        if run_id in run_ids:
            by_run[run_id].append(ev)

    # 2. Lọc run có đúng START -> COMPLETE của cùng một job và đọc cạnh quan sát
    observed: set[ColumnEdge] = set()
    for run_events in by_run.values():
        ordered = sorted(run_events, key=lambda e: e.get("eventTime", ""))
        if len(ordered) != 2:
            continue
        first, second = ordered
        if first.get("eventType") != "START" or second.get("eventType") != "COMPLETE":
            continue
        job1 = (first.get("job", {}).get("namespace"), first.get("job", {}).get("name"))
        job2 = (second.get("job", {}).get("namespace"), second.get("job", {}).get("name"))
        if job1 != job2:
            continue

        for out in second.get("outputs", []):
            target_namespace = out.get("namespace")
            target_name = out.get("name")
            col_facet = out.get("facets", {}).get("columnLineage", {})
            fields = col_facet.get("fields", {})
            for target_field, spec in fields.items():
                for inp in spec.get("inputFields", []):
                    src = ColumnRef(inp["namespace"], inp["name"], inp["field"])
                    dst = ColumnRef(target_namespace, target_name, target_field)
                    observed.add(ColumnEdge(src, dst))

    # 3. Tính độ phủ
    matched = len(observed & expected_edges)
    coverage = f"{matched}/{len(expected_edges)}"

    # 4. Tìm đường tác động (ưu tiên đường quan sát)
    confirmed = reachable(origin, observed)
    possible = reachable(origin, observed | expected_edges)

    # 5. Đóng gói kết quả
    impacts: dict[str, str] = {}
    paths: dict[str, list[ColumnRef]] = {}
    for col in sorted(possible):
        if col == origin:
            continue
        key = f"{col.name}/{col.field}"
        if col in confirmed:
            impacts[key] = "CONFIRMED_IMPACT"
            paths[key] = confirmed[col]
        else:
            impacts[key] = "POSSIBLE_IMPACT"
            paths[key] = possible[col]
            
    return ImpactResult(
        coverage=coverage,
        observed_edges=sorted(observed),
        impacts=impacts,
        paths=paths,
    )