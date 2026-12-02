"""MCP tool implementations for TouchDesigner control."""

from __future__ import annotations

from functools import wraps
from typing import Any, Callable

from td_bridge import TouchDesignerBridge


BridgeResult = dict[str, Any]
ToolFunc = Callable[..., BridgeResult]


def _bridge() -> TouchDesignerBridge:
    return TouchDesignerBridge.from_env()


def _guard(tool_name: str) -> Callable[[ToolFunc], ToolFunc]:
    def decorator(func: ToolFunc) -> ToolFunc:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> BridgeResult:
            try:
                return func(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - MCP tools should return errors
                return {
                    "ok": False,
                    "tool": tool_name,
                    "error": "MCP tool failed before reaching TouchDesigner.",
                    "detail": f"{type(exc).__name__}: {exc}",
                }

        return wrapper

    return decorator


def _call(action: str, **args: Any) -> BridgeResult:
    return _bridge().call(action, **args)


@_guard("healthcheck")
def healthcheck(parent: str = "/project1") -> BridgeResult:
    return _call("healthcheck", parent=parent)


@_guard("create_operator")
def create_operator(type: str, name: str, parent: str = "/project1") -> BridgeResult:
    return _call("create_operator", type=type, name=name, parent=parent)


@_guard("connect_nodes")
def connect_nodes(
    src_path: str,
    dst_path: str,
    input_index: int = 0,
    src_output_index: int = 0,
) -> BridgeResult:
    return _call(
        "connect_nodes",
        src_path=src_path,
        dst_path=dst_path,
        input_index=input_index,
        src_output_index=src_output_index,
    )


@_guard("set_parameter")
def set_parameter(path: str, parameter: str, value: Any) -> BridgeResult:
    return _call("set_parameter", path=path, parameter=parameter, value=value)


@_guard("set_transform")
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
) -> BridgeResult:
    return _call(
        "set_transform",
        path=path,
        tx=tx,
        ty=ty,
        tz=tz,
        rx=rx,
        ry=ry,
        rz=rz,
        sx=sx,
        sy=sy,
        sz=sz,
    )


@_guard("set_glsl_code")
def set_glsl_code(path: str, fragment_shader: str) -> BridgeResult:
    return _call("set_glsl_code", path=path, fragment_shader=fragment_shader)


@_guard("create_shader_chain")
def create_shader_chain(name: str, parent: str = "/project1") -> BridgeResult:
    return _call("create_shader_chain", name=name, parent=parent)


@_guard("create_motion_lfo")
def create_motion_lfo(name: str, parent: str = "/project1") -> BridgeResult:
    return _call("create_motion_lfo", name=name, parent=parent)


@_guard("create_noise_motion")
def create_noise_motion(name: str, parent: str = "/project1") -> BridgeResult:
    return _call("create_noise_motion", name=name, parent=parent)


@_guard("export_chop_to_parameter")
def export_chop_to_parameter(
    chop_path: str,
    target_path: str,
    parameter: str,
) -> BridgeResult:
    return _call(
        "export_chop_to_parameter",
        chop_path=chop_path,
        target_path=target_path,
        parameter=parameter,
    )


@_guard("get_network_snapshot")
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
) -> BridgeResult:
    return _call(
        "get_network_snapshot",
        parent=parent,
        depth=depth,
        mode=mode,
        include_flags=include_flags,
        include_parameters=include_parameters,
        family=family,
        name_contains=name_contains,
        path_contains=path_contains,
        limit=limit,
        changed_only=changed_only,
    )


@_guard("get_operator_details")
def get_operator_details(
    path: str,
    include_parameters: bool = True,
    changed_only: bool = False,
) -> BridgeResult:
    return _call(
        "get_operator_details",
        path=path,
        include_parameters=include_parameters,
        changed_only=changed_only,
    )


@_guard("get_node_parameters")
def get_node_parameters(
    path: str,
    changed_only: bool = True,
    max_parameters: int = 80,
) -> BridgeResult:
    return _call(
        "get_node_parameters",
        path=path,
        changed_only=changed_only,
        max_parameters=max_parameters,
    )


@_guard("delete_operator")
def delete_operator(path: str) -> BridgeResult:
    return _call("delete_operator", path=path)


@_guard("set_operator_flags")
def set_operator_flags(
    path: str,
    display: bool | None = None,
    render: bool | None = None,
    viewer: bool | None = None,
) -> BridgeResult:
    return _call(
        "set_operator_flags",
        path=path,
        display=display,
        render=render,
        viewer=viewer,
    )


@_guard("get_top_info")
def get_top_info(path: str) -> BridgeResult:
    return _call("get_top_info", path=path)


@_guard("capture_top")
def capture_top(
    path: str,
    output_path: str | None = None,
    force_cook: bool = True,
    preview_size: int = 0,
    use_cache: bool = False,
    cache_ttl_frames: int = 1,
) -> BridgeResult:
    return _call(
        "capture_top",
        path=path,
        output_path=output_path,
        force_cook=force_cook,
        preview_size=preview_size,
        use_cache=use_cache,
        cache_ttl_frames=cache_ttl_frames,
    )


@_guard("analyze_top_pixels")
def analyze_top_pixels(
    path: str,
    max_samples: int = 250000,
    downsample: int = 128,
    force_cook: bool = True,
    use_cache: bool = True,
    cache_ttl_frames: int = 1,
) -> BridgeResult:
    return _call(
        "analyze_top_pixels",
        path=path,
        max_samples=max_samples,
        downsample=downsample,
        force_cook=force_cook,
        use_cache=use_cache,
        cache_ttl_frames=cache_ttl_frames,
    )


@_guard("create_render_scene")
def create_render_scene(
    geometry_path: str,
    name: str = "render_scene",
    parent: str = "/project1",
) -> BridgeResult:
    return _call(
        "create_render_scene",
        geometry_path=geometry_path,
        name=name,
        parent=parent,
    )


@_guard("apply_texture_material")
def apply_texture_material(
    geo_path: str,
    texture_top_path: str,
    material_name: str | None = None,
    base_color: list[float] | None = None,
    pixelated: bool = True,
) -> BridgeResult:
    return _call(
        "apply_texture_material",
        geo_path=geo_path,
        texture_top_path=texture_top_path,
        material_name=material_name,
        base_color=base_color,
        pixelated=pixelated,
    )


@_guard("set_material_color")
def set_material_color(
    mat_path: str,
    r: float = 1,
    g: float = 1,
    b: float = 1,
    emit: bool = False,
) -> BridgeResult:
    return _call(
        "set_material_color",
        mat_path=mat_path,
        r=r,
        g=g,
        b=b,
        emit=emit,
    )


@_guard("compose_tops")
def compose_tops(
    background_top_path: str,
    foreground_top_path: str,
    name: str = "scene_composite",
    parent: str = "/project1",
    out_path: str | None = "/project1/out1",
) -> BridgeResult:
    return _call(
        "compose_tops",
        background_top_path=background_top_path,
        foreground_top_path=foreground_top_path,
        name=name,
        parent=parent,
        out_path=out_path,
    )


@_guard("create_bridge_component")
def create_bridge_component(
    parent: str = "/project1",
    name: str = "td_mcp_bridge",
    port: int = 9980,
    tox_path: str | None = None,
    start_active: bool = False,
) -> BridgeResult:
    return _call(
        "create_bridge_component",
        parent=parent,
        name=name,
        port=port,
        tox_path=tox_path,
        start_active=start_active,
    )


@_guard("execute_batch")
def execute_batch(
    actions: list[dict[str, Any]],
    continue_on_error: bool = False,
) -> BridgeResult:
    return _call(
        "execute_batch",
        actions=actions,
        continue_on_error=continue_on_error,
    )


@_guard("run_python_script")
def run_python_script(script: str) -> BridgeResult:
    return _call("run_python_script", script=script)


@_guard("save_project")
def save_project() -> BridgeResult:
    return _call("save_project")
