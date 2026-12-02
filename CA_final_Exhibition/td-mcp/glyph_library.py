"""Deterministic, structured 36x36 cellular glyph generation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

GRID_SIZE = 36
MARGIN = 3
RULE_NAME = "B3/S23"

Grid = list[list[int]]


@dataclass(frozen=True)
class GlyphResult:
    seed_id: int
    base_structure: int
    stroke_variant: int
    hole_variant: int
    symmetry: int
    signature: str
    seed_grid: Grid
    final_grid: Grid


def _blank() -> Grid:
    return [[0 for _ in range(GRID_SIZE)] for _ in range(GRID_SIZE)]


def _copy(grid: Grid) -> Grid:
    return [row[:] for row in grid]


def _inside(x: int, y: int) -> bool:
    return MARGIN <= x < GRID_SIZE - MARGIN and MARGIN <= y < GRID_SIZE - MARGIN


def _set(grid: Grid, x: int, y: int, value: int = 1) -> None:
    if _inside(x, y):
        grid[y][x] = 1 if value else 0


def _line(grid: Grid, x0: int, y0: int, x1: int, y1: int, thickness: int = 1) -> None:
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    error = dx + dy
    x, y = x0, y0
    while True:
        radius = max(0, thickness - 1)
        for oy in range(-radius, radius + 1):
            for ox in range(-radius, radius + 1):
                _set(grid, x + ox, y + oy)
        if x == x1 and y == y1:
            break
        double_error = 2 * error
        if double_error >= dy:
            error += dy
            x += sx
        if double_error <= dx:
            error += dx
            y += sy


def _polyline(grid: Grid, points: Iterable[tuple[int, int]], thickness: int = 1) -> None:
    points = list(points)
    for first, second in zip(points, points[1:]):
        _line(grid, first[0], first[1], second[0], second[1], thickness)


def _rect(grid: Grid, left: int, top: int, right: int, bottom: int, thickness: int = 1) -> None:
    _line(grid, left, top, right, top, thickness)
    _line(grid, right, top, right, bottom, thickness)
    _line(grid, right, bottom, left, bottom, thickness)
    _line(grid, left, bottom, left, top, thickness)


def _circle(grid: Grid, cx: int, cy: int, radius: int, thickness: int = 1) -> None:
    for y in range(cy - radius - 1, cy + radius + 2):
        for x in range(cx - radius - 1, cx + radius + 2):
            distance = abs((x - cx) ** 2 + (y - cy) ** 2 - radius**2)
            if distance <= max(2, radius * thickness * 2):
                _set(grid, x, y)


def _base_structure(base_id: int, thickness: int) -> Grid:
    grid = _blank()
    c = GRID_SIZE // 2
    lo, hi = 7, 28
    t = 1 + (thickness % 2)

    patterns = [
        lambda: _polyline(grid, [(lo, hi), (c, lo), (hi, hi)], t),
        lambda: _polyline(grid, [(lo, lo), (hi, lo), (c, c), (lo, hi), (hi, hi)], t),
        lambda: (_rect(grid, 10, 8, 26, 27, t), _line(grid, 10, c, 26, c, t)),
        lambda: (_line(grid, lo, lo, lo, hi, t), _line(grid, lo, lo, hi, lo, t), _line(grid, lo, hi, hi, hi, t)),
        lambda: _polyline(grid, [(lo, lo), (c, 13), (hi, lo), (c, c), (lo, hi), (c, 23), (hi, hi)], t),
        lambda: (_line(grid, c, lo, c, hi, t), _line(grid, lo, c, hi, c, t), _circle(grid, c, c, 6, t)),
        lambda: (_circle(grid, c, c, 9, t), _line(grid, c, 9, c, 27, t)),
        lambda: _polyline(grid, [(lo, hi), (lo, 18), (18, 18), (18, lo), (hi, lo)], t),
        lambda: (_line(grid, lo, lo, hi, hi, t), _line(grid, hi, lo, lo, hi, t), _line(grid, c, lo, c, hi, t)),
        lambda: _polyline(grid, [(lo, hi), (lo, lo), (c, lo), (hi, c), (c, hi), (lo, hi)], t),
        lambda: (_line(grid, lo, lo, hi, lo, t), _line(grid, c, lo, c, hi, t), _line(grid, lo, hi, hi, hi, t)),
        lambda: _polyline(grid, [(lo, lo), (hi, lo), (hi, hi), (lo, hi), (lo, lo), (c, c), (hi, hi)], t),
        lambda: _polyline(grid, [(lo, hi), (13, 23), (18, 18), (23, 13), (hi, lo)], t),
        lambda: (_line(grid, lo, 12, hi, 12, t), _line(grid, lo, 18, hi, 18, t), _line(grid, lo, 24, hi, 24, t), _line(grid, c, 8, c, 28, t)),
        lambda: (_circle(grid, c, c, 10, t), _circle(grid, c, c, 4, t)),
        lambda: _polyline(grid, [(lo, lo), (13, 13), (13, 23), (23, 23), (23, 13), (hi, hi)], t),
    ]
    patterns[base_id % len(patterns)]()
    return grid


def _dilate(grid: Grid, radius: int) -> Grid:
    if radius <= 0:
        return _copy(grid)
    result = _blank()
    for y in range(GRID_SIZE):
        for x in range(GRID_SIZE):
            if grid[y][x]:
                for oy in range(-radius, radius + 1):
                    for ox in range(-radius, radius + 1):
                        _set(result, x + ox, y + oy)
    return result


def _symmetry(grid: Grid, mode: int) -> Grid:
    result = _blank()
    for y in range(GRID_SIZE):
        for x in range(GRID_SIZE):
            if not grid[y][x]:
                continue
            if mode == 0:
                tx, ty = x, y
            elif mode == 1:
                tx, ty = GRID_SIZE - 1 - x, y
            elif mode == 2:
                tx, ty = x, GRID_SIZE - 1 - y
            elif mode == 3:
                tx, ty = GRID_SIZE - 1 - x, GRID_SIZE - 1 - y
            elif mode == 4:
                tx, ty = y, GRID_SIZE - 1 - x
            elif mode == 5:
                tx, ty = GRID_SIZE - 1 - y, x
            elif mode == 6:
                tx, ty = y, x
            else:
                tx, ty = GRID_SIZE - 1 - y, GRID_SIZE - 1 - x
            _set(result, tx, ty)
    return result


def _remove_hole(grid: Grid, hole_variant: int) -> Grid:
    result = _copy(grid)
    c = GRID_SIZE // 2
    holes = [
        [(c, c)],
        [(c - 1, c), (c, c), (c + 1, c)],
        [(c, c - 1), (c, c), (c, c + 1)],
        [(c - 1, c - 1), (c, c - 1), (c - 1, c), (c, c)],
    ]
    for x, y in holes[hole_variant % len(holes)]:
        if _inside(x, y):
            result[y][x] = 0
    return result


def _hash32(value: int) -> int:
    value = (value + 0x9E3779B9) & 0xFFFFFFFF
    value = ((value ^ (value >> 16)) * 0x85EBCA6B) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 0xC2B2AE35) & 0xFFFFFFFF
    return (value ^ (value >> 16)) & 0xFFFFFFFF


def generate_seed(seed_id: int) -> Grid:
    """Generate a structured, deterministic 36x36 binary seed."""

    mixed = _hash32(int(seed_id))
    base_id = int(seed_id) % 16
    stroke_variant = (mixed >> 4) % 8
    hole_variant = (mixed >> 9) % 4
    symmetry = (mixed >> 13) % 8
    stroke_width = 1 + (stroke_variant % 3)

    grid = _base_structure(base_id, stroke_width)
    if stroke_variant in {2, 5, 7}:
        grid = _dilate(grid, 1)
    grid = _remove_hole(grid, hole_variant)
    grid = _symmetry(grid, symmetry)

    # Add one deterministic structural accent instead of independent pixel noise.
    accent = _hash32(mixed)
    if accent % 3 == 0:
        _line(grid, 9, 9 + (accent % 7), 26, 9 + (accent % 7), 1)
    elif accent % 3 == 1:
        _line(grid, 9 + (accent % 7), 9, 9 + (accent % 7), 26, 1)
    else:
        _line(grid, 10, 25, 18, 10 + (accent % 5), 1)

    # Restore a hard dead border so glyphs never touch or wrap around the edge.
    for index in range(GRID_SIZE):
        for border in range(MARGIN):
            grid[border][index] = 0
            grid[GRID_SIZE - 1 - border][index] = 0
            grid[index][border] = 0
            grid[index][GRID_SIZE - 1 - border] = 0
    return grid


def apply_life(grid: Grid) -> Grid:
    """Apply one B3/S23 generation with a dead border."""

    result = _blank()
    for y in range(1, GRID_SIZE - 1):
        for x in range(1, GRID_SIZE - 1):
            neighbors = sum(
                grid[y + oy][x + ox]
                for oy in (-1, 0, 1)
                for ox in (-1, 0, 1)
                if ox or oy
            )
            alive = grid[y][x]
            result[y][x] = int(neighbors in (2, 3) if alive else neighbors == 3)
    return result


def _run_ca(grid: Grid, steps: int) -> Grid:
    current = _copy(grid)
    for _ in range(max(0, steps)):
        current = apply_life(current)
    return current


def _signature(grid: Grid) -> str:
    payload = bytes(cell for row in grid for cell in row)
    return hashlib.sha256(payload).hexdigest()[:16]


def _active_count(grid: Grid) -> int:
    return sum(sum(row) for row in grid)


def generate_library(count: int = 1024, ca_steps: int = 5) -> list[GlyphResult]:
    """Generate unique final glyphs, advancing candidates when CA outputs collide."""

    if count < 1:
        return []
    results: list[GlyphResult] = []
    signatures: set[str] = set()
    candidate_id = 0
    max_candidates = max(count * 64, count + 1)

    while len(results) < count and candidate_id < max_candidates:
        seed = generate_seed(candidate_id)
        final = _run_ca(seed, ca_steps)
        signature = _signature(final)
        if _active_count(final) >= 8 and signature not in signatures:
            mixed = _hash32(candidate_id)
            results.append(
                GlyphResult(
                    seed_id=candidate_id,
                    base_structure=candidate_id % 16,
                    stroke_variant=(mixed >> 4) % 8,
                    hole_variant=(mixed >> 9) % 4,
                    symmetry=(mixed >> 13) % 8,
                    signature=signature,
                    seed_grid=seed,
                    final_grid=final,
                )
            )
            signatures.add(signature)
        candidate_id += 1

    if len(results) != count:
        raise RuntimeError(
            f"Could only find {len(results)} unique glyphs after {candidate_id} candidates"
        )
    return results


def _image_from_grid(grid: Grid, scale: int = 8) -> Image.Image:
    from PIL import Image
    image = Image.new("L", (GRID_SIZE, GRID_SIZE), 255)
    pixels = image.load()
    for y, row in enumerate(grid):
        for x, value in enumerate(row):
            pixels[x, y] = 0 if value else 255
    if scale != 1:
        image = image.resize((GRID_SIZE * scale, GRID_SIZE * scale), Image.Resampling.NEAREST)
    return image


def _save_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def save_library(output_dir: str | Path, count: int = 1024, ca_steps: int = 5, scale: int = 8) -> dict:
    """Generate PNGs, JSON arrays, a manifest, and a clean contact sheet."""

    from PIL import Image

    output = Path(output_dir)
    glyph_dir = output / "glyphs"
    seed_dir = output / "seeds"
    glyph_dir.mkdir(parents=True, exist_ok=True)
    seed_dir.mkdir(parents=True, exist_ok=True)
    results = generate_library(count=count, ca_steps=ca_steps)

    for index, item in enumerate(results):
        _image_from_grid(item.final_grid, scale=scale).save(glyph_dir / f"glyph_{index:04d}.png")
        _image_from_grid(item.seed_grid, scale=scale).save(seed_dir / f"seed_{index:04d}.png")

    _save_json(output / "glyphs.json", [item.final_grid for item in results])
    _save_json(output / "seeds.json", [item.seed_grid for item in results])
    manifest = {
        "count": len(results),
        "grid_size": GRID_SIZE,
        "rule": RULE_NAME,
        "ca_steps": ca_steps,
        "image_scale": scale,
        "encoding": "0=white, 1=black in JSON arrays",
        "items": [
            {
                "index": index,
                "seed_id": item.seed_id,
                "base_structure": item.base_structure,
                "stroke_variant": item.stroke_variant,
                "hole_variant": item.hole_variant,
                "symmetry": item.symmetry,
                "signature": item.signature,
            }
            for index, item in enumerate(results)
        ],
    }
    _save_json(output / "manifest.json", manifest)

    columns = 32
    tile = GRID_SIZE + 6
    rows = (len(results) + columns - 1) // columns
    atlas = Image.new("L", (columns * tile, rows * tile), 220)
    seed_atlas = Image.new("L", (columns * tile, rows * tile), 220)
    for index, item in enumerate(results):
        x = (index % columns) * tile + 3
        y = (index // columns) * tile + 3
        atlas.paste(_image_from_grid(item.final_grid, scale=1), (x, y))
        seed_atlas.paste(_image_from_grid(item.seed_grid, scale=1), (x, y))
    atlas.save(output / "glyph_atlas_1024.png")
    seed_atlas.save(output / "seed_atlas_1024.png")

    return {
        "output_dir": str(output),
        "count": len(results),
        "grid_size": GRID_SIZE,
        "rule": RULE_NAME,
        "ca_steps": ca_steps,
        "atlas": str(output / "glyph_atlas_1024.png"),
        "seed_atlas": str(output / "seed_atlas_1024.png"),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate a deterministic 36x36 glyph library")
    parser.add_argument("--output", default="generated/glyph_library_1024")
    parser.add_argument("--count", type=int, default=1024)
    parser.add_argument("--ca-steps", type=int, default=5)
    parser.add_argument("--scale", type=int, default=8)
    args = parser.parse_args()
    print(json.dumps(save_library(args.output, args.count, args.ca_steps, args.scale), indent=2))
