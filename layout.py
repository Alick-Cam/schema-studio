"""Deterministic entity placement and relationship line geometry."""

from __future__ import annotations

from collections import defaultdict, deque
import math
from typing import Callable

from model import Diagram, Entity


LEFT = 80
TOP = 160
COLUMN_GAP = 190
ROW_GAP = 90
GROUP_GAP = 170
MAX_ROW_WIDTH = 1800


def auto_layout(diagram: Diagram, height_of: Callable[[Entity], float]) -> None:
    """Place connected groups in columns and route their links through open lanes."""
    if not diagram.entities:
        return
    entities = {entity.id: entity for entity in diagram.entities}
    order = lambda entity_id: (entities[entity_id].display_name.casefold(), entity_id)
    neighbors: dict[str, set[str]] = {entity_id: set() for entity_id in entities}
    incoming: dict[str, set[str]] = {entity_id: set() for entity_id in entities}
    for relation in diagram.relationships:
        source, target = relation.source_id, relation.target_id
        if source == target or source not in entities or target not in entities:
            continue
        neighbors[source].add(target)
        neighbors[target].add(source)
        if relation.source_cardinality == "many" and relation.target_cardinality == "one":
            source, target = target, source
        incoming[target].add(source)

    remaining = set(entities)
    groups: list[set[str]] = []
    while remaining:
        start = min(remaining, key=order)
        group = {start}
        queue = deque([start])
        remaining.remove(start)
        while queue:
            for neighbor in sorted(neighbors[queue.popleft()], key=order):
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    group.add(neighbor)
                    queue.append(neighbor)
        groups.append(group)
    connected = sorted((group for group in groups if len(group) > 1),
                       key=lambda group: (-len(group), min(order(item) for item in group)))
    isolated = sorted((next(iter(group)) for group in groups if len(group) == 1), key=order)

    rank_of: dict[str, int] = {}
    group_of: dict[str, int] = {}
    group_top: dict[int, float] = {}
    rank_right: dict[tuple[int, int], float] = {}
    row_x, row_y, row_height = LEFT, TOP, 0.0

    for group_index, group in enumerate(connected):
        roots = sorted((item for item in group if not incoming[item].intersection(group)), key=order)
        if not roots:
            roots = [min(group, key=lambda item: (-len(neighbors[item]), order(item)))]
        level = {item: 0 for item in roots}
        queue = deque(roots)
        while queue:
            item = queue.popleft()
            for neighbor in sorted(neighbors[item], key=order):
                if neighbor not in level:
                    level[neighbor] = level[item] + 1
                    queue.append(neighbor)
        columns: dict[int, list[str]] = defaultdict(list)
        for item, depth in level.items():
            columns[depth].append(item)
        previous_order: dict[str, int] = {}
        for depth in sorted(columns):
            column = columns[depth]
            column.sort(key=lambda item: (
                sum(previous_order[neighbor] for neighbor in neighbors[item] if neighbor in previous_order) /
                max(1, sum(neighbor in previous_order for neighbor in neighbors[item]))
                if any(neighbor in previous_order for neighbor in neighbors[item]) else float("inf"),
                order(item),
            ))
            previous_order = {item: index for index, item in enumerate(column)}
        widths = {depth: max(entities[item].width for item in column)
                  for depth, column in columns.items()}
        heights = {depth: sum(height_of(entities[item]) for item in column) +
                   ROW_GAP * (len(column) - 1) for depth, column in columns.items()}
        group_width = sum(widths.values()) + COLUMN_GAP * (len(columns) - 1)
        group_height = max(heights.values())
        if row_x > LEFT and row_x + group_width > MAX_ROW_WIDTH:
            row_x, row_y, row_height = LEFT, row_y + row_height + GROUP_GAP, 0
        group_top[group_index] = row_y
        column_x = row_x
        for depth in sorted(columns):
            column_y = row_y + (group_height - heights[depth]) / 2
            for item in columns[depth]:
                entity = entities[item]
                entity.x, entity.y = column_x, column_y
                rank_of[item] = depth
                group_of[item] = group_index
                column_y += height_of(entity) + ROW_GAP
            rank_right[group_index, depth] = column_x + widths[depth]
            column_x += widths[depth] + COLUMN_GAP
        row_x += group_width + GROUP_GAP
        row_height = max(row_height, group_height)

    if connected:
        row_x, row_y, row_height = LEFT, row_y + row_height + GROUP_GAP, 0
    for item in isolated:
        entity = entities[item]
        if row_x > LEFT and row_x + entity.width > MAX_ROW_WIDTH:
            row_x, row_y, row_height = LEFT, row_y + row_height + ROW_GAP, 0
        entity.x, entity.y = row_x, row_y
        row_x += entity.width + ROW_GAP
        row_height = max(row_height, height_of(entity))

    lane_counts: dict[tuple[int, int, int], int] = defaultdict(int)
    for relation in diagram.relationships:
        source = entities[relation.source_id]
        target = entities[relation.target_id]
        if source.id == target.id:
            relation.vertices = []
            continue
        group_index = group_of[source.id]
        source_rank, target_rank = rank_of[source.id], rank_of[target.id]
        lane_key = (group_index, min(source_rank, target_rank), max(source_rank, target_rank))
        lane = lane_counts[lane_key]
        lane_counts[lane_key] += 1
        source_y = source.y + height_of(source) / 2
        target_y = target.y + height_of(target) / 2
        if source_rank == target_rank:
            gutter = rank_right[group_index, source_rank] + 55 + min(lane, 4) * 18
            relation.vertices = [[gutter, source_y], [gutter, target_y]]
            continue
        forward = source_rank < target_rank
        source_edge = source.x + source.width if forward else source.x
        target_edge = target.x if forward else target.x + target.width
        if abs(source_rank - target_rank) == 1:
            offset = 0 if lane == 0 else (1 if lane % 2 == 0 else -1) * ((lane + 1) // 2) * 14
            gutter = (source_edge + target_edge) / 2 + offset
            relation.vertices = ([[gutter, source_y], [gutter, target_y]]
                                 if abs(source_y - target_y) > 1 else [])
        else:
            direction = 1 if forward else -1
            top_lane = max(25, group_top[group_index] - 60 - min(lane, 4) * 18)
            source_stub = source_edge + direction * 35
            target_stub = target_edge - direction * 35
            relation.vertices = [[source_stub, source_y], [source_stub, top_lane],
                                 [target_stub, top_lane], [target_stub, target_y]]


def segment_crossing(a: tuple[float, float], b: tuple[float, float],
                     c: tuple[float, float], d: tuple[float, float]) -> float | None:
    """Return the fraction along ab at a proper crossing with cd."""
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    denominator = rx * sy - ry * sx
    if abs(denominator) < 1e-9:
        return None
    qx, qy = c[0] - a[0], c[1] - a[1]
    along_ab = (qx * sy - qy * sx) / denominator
    along_cd = (qx * ry - qy * rx) / denominator
    if 1e-6 < along_ab < 1 - 1e-6 and 1e-6 < along_cd < 1 - 1e-6:
        return along_ab
    return None


def bridged_segment(a: tuple[float, float], b: tuple[float, float],
                    crossings: list[float], radius: float) -> list[list[tuple[float, float]]]:
    """Split a segment into straight pieces and semicircular bridges."""
    length = math.dist(a, b)
    if length == 0:
        return []
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    px, py = -uy, ux
    margin = radius / length
    current = 0.0
    pieces: list[list[tuple[float, float]]] = []
    for fraction in sorted(crossings):
        start, end = fraction - margin, fraction + margin
        if start <= current + 1e-6 or end >= 1:
            continue
        pieces.append([(a[0] + ux * current * length, a[1] + uy * current * length),
                       (a[0] + ux * start * length, a[1] + uy * start * length)])
        cx, cy = a[0] + ux * fraction * length, a[1] + uy * fraction * length
        pieces.append([(cx + ux * radius * math.cos(math.pi - math.pi * index / 8)
                        - px * radius * math.sin(math.pi - math.pi * index / 8),
                        cy + uy * radius * math.cos(math.pi - math.pi * index / 8)
                        - py * radius * math.sin(math.pi - math.pi * index / 8))
                       for index in range(9)])
        current = end
    if current < 1:
        pieces.append([(a[0] + ux * current * length, a[1] + uy * current * length), b])
    return pieces
