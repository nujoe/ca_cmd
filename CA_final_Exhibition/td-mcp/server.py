"""TouchDesigner MCP server entrypoint."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

import tools


INSTRUCTIONS = """
Use this server to create and modify TouchDesigner operator networks.
Always inspect the network with get_network_snapshot before making broad edits.
For shader work, prefer create_shader_chain, then set_glsl_code on the returned
GLSL TOP path. For motion, create LFO or Noise CHOPs and link them to transform
parameters with export_chop_to_parameter. For visible 3D scenes, prefer
create_render_scene, apply_texture_material, compose_tops, then verify with
get_top_info or analyze_top_pixels. Use execute_batch for multi-step edits to
reduce TouchDesigner roundtrips. Keep get_network_snapshot in compact mode
unless parameters are needed; inspect one operator with get_operator_details or
get_node_parameters. Tool failures return ok=false with a human-readable error;
do not retry blindly if TouchDesigner or a path is missing. Use healthcheck
when connection state is unclear. Responses include elapsed_ms from
TouchDesigner and bridge_elapsed_ms from the MCP bridge for quick profiling.
""".strip()


mcp = FastMCP("td-mcp", instructions=INSTRUCTIONS)


@mcp.tool()
def healthcheck(parent: str = "/project1") -> dict[str, Any]:
    """Check whether the TouchDesigner bridge is reachable and ready."""

    return tools.healthcheck(parent)


@mcp.tool()
def create_operator(type: str, name: str, parent: str = "/project1") -> dict[str, Any]:
    """Create a TouchDesigner operator under a parent COMP."""

    return tools.create_operator(type, name, parent)


@mcp.tool()
def connect_nodes(
    src_path: str,
    dst_path: str,
    input_index: int = 0,
    src_output_index: int = 0,
) -> dict[str, Any]:
    """Connect two TouchDesigner operators."""

    return tools.connect_nodes(src_path, dst_path, input_index, src_output_index)


@mcp.tool()
def set_parameter(path: str, parameter: str, value: Any) -> dict[str, Any]:
    """Set one parameter on a TouchDesigner operator."""

    return tools.set_parameter(path, parameter, value)


@mcp.tool()
def set_transform(
    path: str,
    tx: float | None = None,
    ty: float | None = None,
    tz: float | None = None,
    rx: float | None = None,
    ry: float | None = None,
    rz: float | None = None,
    sx: float | None = None,
    sy: float | None = None,
    sz: float | None = None,
) -> dict[str, Any]:
    """Set transform parameters on a Geometry/Object COMP when present."""

    return tools.set_transform(path, tx, ty, tz, rx, ry, rz, sx, sy, sz)


@mcp.tool()
def set_glsl_code(path: str, fragment_shader: str) -> dict[str, Any]:
    """Attach fragment shader code to a GLSL TOP, GLSL MAT, or Text DAT."""

    return tools.set_glsl_code(path, fragment_shader)


@mcp.tool()
def create_shader_chain(name: str, parent: str = "/project1") -> dict[str, Any]:
    """Create a GLSL TOP -> Level TOP -> Null TOP chain."""

    return tools.create_shader_chain(name, parent)


@mcp.tool()
def create_motion_lfo(name: str, parent: str = "/project1") -> dict[str, Any]:
    """Create a slow LFO CHOP plus Null CHOP output."""

    return tools.create_motion_lfo(name, parent)


@mcp.tool()
def create_noise_motion(name: str, parent: str = "/project1") -> dict[str, Any]:
    """Create a Noise CHOP plus Null CHOP output."""

    return tools.create_noise_motion(name, parent)


@mcp.tool()
def export_chop_to_parameter(
    chop_path: str,
    target_path: str,
    parameter: str,
) -> dict[str, Any]:
    """Reference the first CHOP channel from a target parameter."""

    return tools.export_chop_to_parameter(chop_path, target_path, parameter)


@mcp.tool()
def get_network_snapshot(
    parent: str = "/project1",
    depth: int = 1,
    mode: str = "compact",
    include_flags: bool = True,
    include_parameters: bool = False,
    family: str | None = None,
    name_contains: str | None = None,
    path_contains: str | None = None,
    limit: int = 0,
    changed_only: bool = False,
) -> dict[str, Any]:
    """Return a JSON snapshot of operators under a parent COMP."""

    return tools.get_network_snapshot(
        parent,
        depth,
        mode,
        include_flags,
        include_parameters,
        family,
        name_contains,
        path_contains,
        limit,
        changed_only,
    )


@mcp.tool()
def get_operator_details(
    path: str,
    include_parameters: bool = True,
    changed_only: bool = False,
) -> dict[str, Any]:
    """Return detailed metadata for one TouchDesigner operator."""

    return tools.get_operator_details(path, include_parameters, changed_only)


@mcp.tool()
def get_node_parameters(
    path: str,
    changed_only: bool = True,
    max_parameters: int = 80,
) -> dict[str, Any]:
    """Return parameters for one operator, optionally only changed values."""

    return tools.get_node_parameters(path, changed_only, max_parameters)


@mcp.tool()
def delete_operator(path: str) -> dict[str, Any]:
    """Delete a TouchDesigner operator."""

    return tools.delete_operator(path)


@mcp.tool()
def set_operator_flags(
    path: str,
    display: bool | None = None,
    render: bool | None = None,
    viewer: bool | None = None,
) -> dict[str, Any]:
    """Set display/render/viewer flags when the operator supports them."""

    return tools.set_operator_flags(path, display, render, viewer)


@mcp.tool()
def get_top_info(path: str) -> dict[str, Any]:
    """Return TOP dimensions, pixel format, flags, inputs, and basic cook state."""

    return tools.get_top_info(path)


@mcp.tool()
def capture_top(
    path: str,
    output_path: str | None = None,
    force_cook: bool = True,
    preview_size: int = 0,
    use_cache: bool = False,
    cache_ttl_frames: int = 1,
) -> dict[str, Any]:
    """Save a TOP image to disk for visual inspection."""

    return tools.capture_top(
        path,
        output_path,
        force_cook,
        preview_size,
        use_cache,
        cache_ttl_frames,
    )


@mcp.tool()
def analyze_top_pixels(
    path: str,
    max_samples: int = 250000,
    downsample: int = 128,
    force_cook: bool = True,
    use_cache: bool = True,
    cache_ttl_frames: int = 1,
) -> dict[str, Any]:
    """Analyze TOP pixel statistics to catch blank, black, or transparent output."""

    return tools.analyze_top_pixels(
        path,
        max_samples,
        downsample,
        force_cook,
        use_cache,
        cache_ttl_frames,
    )


@mcp.tool()
def create_render_scene(
    geometry_path: str,
    name: str = "render_scene",
    parent: str = "/project1",
) -> dict[str, Any]:
    """Create camera, light, and Render TOP for a Geometry COMP."""

    return tools.create_render_scene(geometry_path, name, parent)


@mcp.tool()
def apply_texture_material(
    geo_path: str,
    texture_top_path: str,
    material_name: str | None = None,
    base_color: list[float] | None = None,
    pixelated: bool = True,
) -> dict[str, Any]:
    """Create/reuse a material, map a TOP texture to it, and assign it to geometry."""

    return tools.apply_texture_material(
        geo_path,
        texture_top_path,
        material_name,
        base_color,
        pixelated,
    )


@mcp.tool()
def set_material_color(
    mat_path: str,
    r: float = 1,
    g: float = 1,
    b: float = 1,
    emit: bool = False,
) -> dict[str, Any]:
    """Set common Phong/PBR material base color parameters."""

    return tools.set_material_color(mat_path, r, g, b, emit)


@mcp.tool()
def compose_tops(
    background_top_path: str,
    foreground_top_path: str,
    name: str = "scene_composite",
    parent: str = "/project1",
    out_path: str | None = "/project1/out1",
) -> dict[str, Any]:
    """Composite foreground over background and optionally connect to an Out TOP."""

    return tools.compose_tops(
        background_top_path,
        foreground_top_path,
        name,
        parent,
        out_path,
    )


@mcp.tool()
def create_bridge_component(
    parent: str = "/project1",
    name: str = "td_mcp_bridge",
    port: int = 9980,
    tox_path: str | None = None,
    start_active: bool = False,
) -> dict[str, Any]:
    """Create a reusable TouchDesigner bridge COMP and optionally export a .tox."""

    return tools.create_bridge_component(parent, name, port, tox_path, start_active)


@mcp.tool()
def execute_batch(
    actions: list[dict[str, Any]],
    continue_on_error: bool = False,
) -> dict[str, Any]:
    """Execute multiple TouchDesigner actions in one bridge request."""

    return tools.execute_batch(actions, continue_on_error)


@mcp.tool()
def run_python_script(script: str) -> dict[str, Any]:
    """Run arbitrary TouchDesigner Python when TD_MCP_ENABLE_PYTHON_EXEC=1."""

    return tools.run_python_script(script)


@mcp.tool()
def save_project() -> dict[str, Any]:
    """Save the current TouchDesigner project."""

    return tools.save_project()


if __name__ == "__main__":
    mcp.run()
