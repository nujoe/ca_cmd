# TouchDesigner Web Server DAT callbacks for td-mcp.
#
# Install inside TouchDesigner:
# 1. Create a Text DAT named td_mcp_callbacks.
# 2. Paste this file into it.
# 3. Create a Web Server DAT named td_mcp_server.
# 4. Set Port=9980, Callbacks DAT=td_mcp_callbacks, Active=On.

import json
import io
import os
import re
import sys
import tempfile
import time
import traceback


BRIDGE_VERSION = "0.2.0"
MAX_CACHE_ENTRIES = 32
PIXEL_ANALYSIS_CACHE = {}
CAPTURE_CACHE = {}

DEFAULT_PIXEL_SHADER = """
out vec4 fragColor;

float hash(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

void main() {
    vec2 uv = vUV.st;
    vec2 cell = floor(uv * 96.0);
    float n = hash(cell);
    float bw = step(0.5, n);
    fragColor = vec4(vec3(bw), 1.0);
}
""".strip()

FAMILY_DEFAULTS = {
    "top": "nullTOP",
    "chop": "constantCHOP",
    "sop": "sphereSOP",
    "dat": "textDAT",
    "comp": "baseCOMP",
    "mat": "phongMAT",
}

TYPE_ALIASES = {
    "glsl": "glslTOP",
    "glsltop": "glslTOP",
    "leveltop": "levelTOP",
    "nulltop": "nullTOP",
    "noisetop": "noiseTOP",
    "transformtop": "transformTOP",
    "rendertop": "renderTOP",
    "compositetop": "compositeTOP",
    "displacetop": "displaceTOP",
    "resolutiontop": "resolutionTOP",
    "blurtop": "blurTOP",
    "cachetop": "cacheTOP",
    "constanttop": "constantTOP",
    "feedbacktop": "feedbackTOP",
    "fit": "fitTOP",
    "fittop": "fitTOP",
    "lookup": "lookupTOP",
    "lookuptop": "lookupTOP",
    "mathmix": "mathMixTOP",
    "mathmixtop": "mathMixTOP",
    "moviefilein": "movieFileInTOP",
    "moviefileintop": "movieFileInTOP",
    "out": "outTOP",
    "outtop": "outTOP",
    "ramp": "rampTOP",
    "ramptop": "rampTOP",
    "rectangle": "rectangleTOP",
    "rectangletop": "rectangleTOP",
    "select": "selectTOP",
    "selecttop": "selectTOP",
    "switch": "switchTOP",
    "switchtop": "switchTOP",
    "texttop": "textTOP",
    "chopto": "chopToTOP",
    "choptotop": "chopToTOP",
    "sopto": "sopToCHOP",
    "soptochop": "sopToCHOP",
    "lfchop": "lfoCHOP",
    "lfo": "lfoCHOP",
    "lfochop": "lfoCHOP",
    "noise": "noiseCHOP",
    "noisechop": "noiseCHOP",
    "nullchop": "nullCHOP",
    "mathchop": "mathCHOP",
    "constantchop": "constantCHOP",
    "analyzechop": "analyzeCHOP",
    "filterchop": "filterCHOP",
    "lagchop": "lagCHOP",
    "limit": "limitCHOP",
    "limitchop": "limitCHOP",
    "logic": "logicCHOP",
    "logicchop": "logicCHOP",
    "rename": "renameCHOP",
    "renamechop": "renameCHOP",
    "selectchop": "selectCHOP",
    "speed": "speedCHOP",
    "speedchop": "speedCHOP",
    "trigger": "triggerCHOP",
    "triggerchop": "triggerCHOP",
    "wave": "waveCHOP",
    "wavechop": "waveCHOP",
    "sphere": "sphereSOP",
    "spheresop": "sphereSOP",
    "box": "boxSOP",
    "boxsop": "boxSOP",
    "torus": "torusSOP",
    "torussop": "torusSOP",
    "grid": "gridSOP",
    "gridsop": "gridSOP",
    "circle": "circleSOP",
    "circlesop": "circleSOP",
    "merge": "mergeSOP",
    "mergesop": "mergeSOP",
    "noiseSOP": "noiseSOP",
    "noisesop": "noiseSOP",
    "nullsop": "nullSOP",
    "outsop": "outSOP",
    "selectsop": "selectSOP",
    "switchsop": "switchSOP",
    "transformsop": "transformSOP",
    "geo": "geometryCOMP",
    "geometry": "geometryCOMP",
    "geometrycomp": "geometryCOMP",
    "geocomp": "geometryCOMP",
    "base": "baseCOMP",
    "basecomp": "baseCOMP",
    "camera": "cameraCOMP",
    "cameracomp": "cameraCOMP",
    "light": "lightCOMP",
    "lightcomp": "lightCOMP",
    "text": "textDAT",
    "textdat": "textDAT",
    "table": "tableDAT",
    "tabledat": "tableDAT",
    "glslmat": "glslMAT",
    "phong": "phongMAT",
    "phongmat": "phongMAT",
    "pbr": "pbrMAT",
    "pbrmat": "pbrMAT",
}

IMPORTANT_PARAMETERS = {
    "tx",
    "ty",
    "tz",
    "rx",
    "ry",
    "rz",
    "sx",
    "sy",
    "sz",
    "pixeldat",
    "pdat",
    "vdat",
    "vertexdat",
    "frequency",
    "amp",
    "offset",
    "phase",
    "period",
    "harm",
    "rough",
    "monochrome",
    "brightness",
    "contrast",
    "blacklevel",
    "whitelevel",
    "opacity",
    "mat",
    "material",
    "colormap",
    "colormapfilter",
    "colormapextendu",
    "colormapextendv",
    "diffr",
    "diffg",
    "diffb",
    "ambr",
    "ambg",
    "ambb",
    "emitr",
    "emitg",
    "emitb",
    "specr",
    "specg",
    "specb",
    "sop",
    "camera",
    "lights",
    "geometry",
    "resolutionw",
    "resolutionh",
}


def _jsonable(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(val) for key, val in value.items()}
    if hasattr(value, "path"):
        return value.path
    return repr(value)


def _ok(tool, **data):
    payload = {"ok": True, "tool": tool}
    payload.update(_jsonable(data))
    return payload


def _error(tool, message, detail=None):
    payload = {"ok": False, "tool": tool, "error": message}
    if detail is not None:
        payload["detail"] = detail
    return payload


def _elapsed_ms(started):
    return round((time.perf_counter() - started) * 1000.0, 3)


def _current_frame():
    try:
        return int(absTime.frame)
    except Exception:
        return None


def _current_time_seconds():
    try:
        return float(absTime.seconds)
    except Exception:
        return time.time()


def _cache_lookup(cache, key, ttl_frames):
    try:
        ttl_frames = int(ttl_frames or 0)
    except Exception:
        ttl_frames = 0
    if ttl_frames <= 0:
        return None

    item = cache.get(key)
    if not item:
        return None

    frame = _current_frame()
    item_frame = item.get("frame")
    if frame is not None and item_frame is not None:
        age_frames = max(0, frame - int(item_frame))
        if age_frames <= ttl_frames:
            return {
                "value": item.get("value"),
                "age_frames": age_frames,
                "age_seconds": max(0.0, _current_time_seconds() - item.get("time", 0.0)),
            }
        cache.pop(key, None)
        return None

    age_seconds = max(0.0, _current_time_seconds() - item.get("time", 0.0))
    # Fallback for environments without absTime.frame. Keep this deliberately tiny.
    if age_seconds <= min(0.25, ttl_frames * 0.05):
        return {
            "value": item.get("value"),
            "age_frames": None,
            "age_seconds": age_seconds,
        }

    cache.pop(key, None)
    return None


def _cache_store(cache, key, value):
    cache[key] = {
        "frame": _current_frame(),
        "time": _current_time_seconds(),
        "value": value,
    }
    while len(cache) > MAX_CACHE_ENTRIES:
        oldest_key = min(cache, key=lambda item_key: cache[item_key].get("time", 0.0))
        cache.pop(oldest_key, None)


def _safe_call(tool, func, **kwargs):
    started = time.perf_counter()
    try:
        result = func(**kwargs)
        if not isinstance(result, dict):
            result = _ok(tool, result=result)
        result.setdefault("tool", tool)
        result["elapsed_ms"] = _elapsed_ms(started)
        return result
    except Exception as exc:
        result = _error(
            tool,
            str(exc),
            {
                "exception": type(exc).__name__,
                "traceback": traceback.format_exc(limit=5),
            },
        )
        result["elapsed_ms"] = _elapsed_ms(started)
        return result


def _normalize_type(type_name):
    raw = str(type_name or "").strip()
    if not raw:
        raise ValueError("Operator type is required.")

    clean = re.sub(r"[\s_-]+", "", raw)
    lower = clean.lower()
    if lower in FAMILY_DEFAULTS:
        return FAMILY_DEFAULTS[lower]
    if lower in TYPE_ALIASES:
        return TYPE_ALIASES[lower]

    for suffix in ("top", "chop", "sop", "dat", "comp", "mat"):
        if lower.endswith(suffix):
            base = clean[: -len(suffix)]
            return base + suffix.upper()

    return raw


def _get_op(path, label="operator"):
    node = op(path)
    if node is None:
        raise ValueError("%s not found: %s" % (label, path))
    return node


def _get_parent(path):
    parent_node = _get_op(path, "parent")
    if not hasattr(parent_node, "create"):
        raise ValueError("Parent is not a COMP and cannot create children: %s" % path)
    return parent_node


def _parameter_value_if_exists(node, parameter):
    try:
        par = getattr(node.par, parameter)
        if par is not None:
            try:
                return par.eval()
            except Exception:
                return par.val
    except Exception:
        return None
    return None


def _healthcheck(parent="/project1"):
    parent_node = op(parent)
    server = op("/project1/td_mcp_server") or op("/project1/td_mcp_bridge/td_mcp_server")
    callbacks = op("/project1/td_mcp_callbacks") or op(
        "/project1/td_mcp_bridge/td_mcp_callbacks"
    )

    try:
        project_path = project.name
    except Exception:
        project_path = None

    frame = _current_frame()
    try:
        seconds = float(absTime.seconds)
    except Exception:
        seconds = None

    server_status = None
    if server is not None:
        server_status = {
            "path": server.path,
            "active": bool(_parameter_value_if_exists(server, "active")),
            "port": _jsonable(_parameter_value_if_exists(server, "port")),
        }

    return _ok(
        "healthcheck",
        service="td-mcp",
        version=BRIDGE_VERSION,
        parent=parent,
        parent_exists=parent_node is not None,
        callback_dat=callbacks.path if callbacks is not None else None,
        webserver=server_status,
        project=project_path,
        frame=frame,
        seconds=seconds,
        actions=sorted(ACTIONS.keys()) if "ACTIONS" in globals() else [],
        python_exec_enabled=_python_exec_enabled(),
        cache={
            "pixel_analysis_entries": len(PIXEL_ANALYSIS_CACHE),
            "capture_entries": len(CAPTURE_CACHE),
            "max_entries": MAX_CACHE_ENTRIES,
        },
    )


def _op_type(node):
    for attr in ("OPType", "type"):
        try:
            value = getattr(node, attr)
        except Exception:
            value = None
        if value is not None:
            text = str(value)
            if text:
                return text
    return node.__class__.__name__


def _family(node):
    try:
        return str(node.family)
    except Exception:
        text = _op_type(node)
        for suffix in ("TOP", "CHOP", "SOP", "DAT", "COMP", "MAT"):
            if text.endswith(suffix):
                return suffix
    return ""


def _find_par(node, parameter):
    name = str(parameter)
    try:
        par = getattr(node.par, name)
        if par is not None and getattr(par, "valid", True):
            return par
    except Exception:
        pass

    try:
        for par in node.pars():
            if par.name == name:
                return par
    except Exception:
        pass

    raise ValueError("Parameter '%s' not found on %s" % (name, node.path))


def _set_par_value(node, parameter, value):
    par = _find_par(node, parameter)
    if getattr(par, "isPulse", False):
        if value not in (False, None, 0, "0", ""):
            par.pulse()
        return
    par.val = value


def _set_par_if_exists(node, parameter, value):
    try:
        _set_par_value(node, parameter, value)
        return True
    except Exception:
        return False


def _set_first_existing(node, parameters, value):
    for parameter in parameters:
        if _set_par_if_exists(node, parameter, value):
            return parameter
    return None


def _connect(src, dst, input_index=0, src_output_index=0):
    input_index = int(input_index or 0)
    src_output_index = int(src_output_index or 0)
    if input_index < 0:
        raise ValueError("input_index must be >= 0.")
    if src_output_index < 0:
        raise ValueError("src_output_index must be >= 0.")

    try:
        normal_outputs = list(src.outputConnectors)
        normal_inputs = list(dst.inputConnectors)
    except Exception:
        normal_outputs = []
        normal_inputs = []

    if (
        normal_outputs
        and input_index < len(normal_inputs)
        and src_output_index < len(normal_outputs)
    ):
        normal_outputs[src_output_index].connect(normal_inputs[input_index])
        return "operator"

    try:
        comp_outputs = list(src.outputCOMPConnectors)
        comp_inputs = list(dst.inputCOMPConnectors)
    except Exception:
        comp_outputs = []
        comp_inputs = []

    if (
        comp_outputs
        and input_index < len(comp_inputs)
        and src_output_index < len(comp_outputs)
    ):
        comp_outputs[src_output_index].connect(comp_inputs[input_index])
        return "component"

    raise ValueError(
        "Cannot connect %s output %s to %s input %s. Operators may be different "
        "families or the requested connector index may not exist."
        % (src.path, src_output_index, dst.path, input_index)
    )


def _set_node_pos(node, x, y):
    try:
        node.nodeX = x
        node.nodeY = y
    except Exception:
        pass


def _text_dat(parent_node, name, text):
    existing = op(parent_node.path + "/" + name)
    if existing is not None and hasattr(existing, "text"):
        dat = existing
    else:
        dat = parent_node.create("textDAT", name)
    dat.text = text
    return dat


def _create_operator(type, name, parent="/project1"):
    parent_node = _get_parent(parent)
    td_type = _normalize_type(type)
    try:
        node = parent_node.create(td_type, str(name))
    except Exception:
        raw_type = str(type or "").strip()
        if raw_type and raw_type != td_type:
            node = parent_node.create(raw_type, str(name))
            td_type = raw_type
        else:
            raise
    return _ok(
        "create_operator",
        path=node.path,
        name=node.name,
        requested_type=type,
        td_type=td_type,
        family=_family(node),
    )


def _connect_nodes(src_path, dst_path, input_index=0, src_output_index=0):
    src = _get_op(src_path, "source")
    dst = _get_op(dst_path, "destination")
    connection_kind = _connect(src, dst, input_index, src_output_index)
    return _ok(
        "connect_nodes",
        src_path=src.path,
        dst_path=dst.path,
        input_index=int(input_index or 0),
        src_output_index=int(src_output_index or 0),
        connection_kind=connection_kind,
    )


def _set_parameter(path, parameter, value):
    node = _get_op(path)
    _set_par_value(node, parameter, value)
    return _ok("set_parameter", path=node.path, parameter=parameter, value=value)


def _set_transform(path, **values):
    node = _get_op(path)
    changed = {}
    for parameter, value in values.items():
        if value is None:
            continue
        _set_par_value(node, parameter, value)
        changed[parameter] = value
    if not changed:
        raise ValueError("No transform values were provided.")
    return _ok("set_transform", path=node.path, changed=changed)


def _set_glsl_code(path, fragment_shader):
    target = _get_op(path)
    type_text = _op_type(target).lower()

    if hasattr(target, "text") and "textdat" in type_text:
        target.text = fragment_shader
        return _ok("set_glsl_code", path=target.path, code_dat=target.path)

    parent_node = target.parent()
    dat = _text_dat(parent_node, target.name + "_pixel", fragment_shader)
    assigned_parameter = None

    if "glsltop" in type_text:
        assigned_parameter = _set_first_existing(
            target,
            ("pixeldat", "pixelshader", "fragmentdat"),
            dat.path,
        )
    elif "glslmat" in type_text:
        assigned_parameter = _set_first_existing(
            target,
            ("pdat", "pixeldat", "pixelshader", "fragmentdat"),
            dat.path,
        )
    else:
        assigned_parameter = _set_first_existing(
            target,
            ("pixeldat", "pdat", "pixelshader", "fragmentdat"),
            dat.path,
        )

    if not assigned_parameter:
        raise ValueError(
            "Operator %s is not a GLSL TOP/MAT and has no known shader DAT parameter."
            % target.path
        )

    _set_par_if_exists(target, "mode", "vertexpixel")
    try:
        _find_par(target, "loaduniformnames").pulse()
    except Exception:
        pass

    return _ok(
        "set_glsl_code",
        path=target.path,
        code_dat=dat.path,
        assigned_parameter=assigned_parameter,
    )


def _create_shader_chain(name, parent="/project1"):
    parent_node = _get_parent(parent)
    base = re.sub(r"[^0-9A-Za-z_]+", "_", str(name)).strip("_") or "shader"

    glsl = parent_node.create("glslTOP", base + "_glsl")
    level = parent_node.create("levelTOP", base + "_level")
    null = parent_node.create("nullTOP", base + "_out")
    code_dat = _text_dat(parent_node, base + "_pixel", DEFAULT_PIXEL_SHADER)

    _set_first_existing(glsl, ("pixeldat", "pixelshader", "fragmentdat"), code_dat.path)
    _set_par_if_exists(glsl, "mode", "vertexpixel")
    _set_par_if_exists(level, "monochrome", 1)
    _connect(glsl, level, 0)
    _connect(level, null, 0)

    _set_node_pos(code_dat, -200, -160)
    _set_node_pos(glsl, 0, 0)
    _set_node_pos(level, 220, 0)
    _set_node_pos(null, 440, 0)

    return _ok(
        "create_shader_chain",
        name=base,
        parent=parent_node.path,
        glsl_top=glsl.path,
        pixel_dat=code_dat.path,
        level_top=level.path,
        output_top=null.path,
    )


def _create_motion_lfo(name, parent="/project1"):
    parent_node = _get_parent(parent)
    base = re.sub(r"[^0-9A-Za-z_]+", "_", str(name)).strip("_") or "motion"
    lfo = parent_node.create("lfoCHOP", base + "_lfo")
    null = parent_node.create("nullCHOP", base + "_lfo_out")

    _set_par_if_exists(lfo, "wavetype", "sin")
    _set_par_if_exists(lfo, "frequency", 0.08)
    _set_par_if_exists(lfo, "amp", 45)
    _set_par_if_exists(lfo, "offset", 0)
    _connect(lfo, null, 0)

    _set_node_pos(lfo, 0, -260)
    _set_node_pos(null, 220, -260)

    return _ok(
        "create_motion_lfo",
        name=base,
        lfo_chop=lfo.path,
        output_chop=null.path,
        defaults={"frequency": 0.08, "amp": 45, "offset": 0},
    )


def _create_noise_motion(name, parent="/project1"):
    parent_node = _get_parent(parent)
    base = re.sub(r"[^0-9A-Za-z_]+", "_", str(name)).strip("_") or "noise_motion"
    noise = parent_node.create("noiseCHOP", base + "_noise")
    null = parent_node.create("nullCHOP", base + "_noise_out")

    _set_par_if_exists(noise, "period", 8)
    _set_par_if_exists(noise, "amp", 1)
    _set_par_if_exists(noise, "harm", 2)
    _set_par_if_exists(noise, "rough", 0.35)
    _connect(noise, null, 0)

    _set_node_pos(noise, 0, -420)
    _set_node_pos(null, 220, -420)

    return _ok(
        "create_noise_motion",
        name=base,
        noise_chop=noise.path,
        output_chop=null.path,
        defaults={"period": 8, "amp": 1, "harm": 2, "rough": 0.35},
    )


def _export_chop_to_parameter(chop_path, target_path, parameter):
    chop = _get_op(chop_path, "CHOP")
    target = _get_op(target_path, "target")
    par = _find_par(target, parameter)
    expr = "op(%r)[0]" % chop.path
    par.expr = expr
    return _ok(
        "export_chop_to_parameter",
        chop_path=chop.path,
        target_path=target.path,
        parameter=parameter,
        expression=expr,
        link_type="expression_reference",
        note=(
            "MVP uses a CHOP reference expression instead of TouchDesigner's "
            "green export flag for stable scripted setup."
        ),
    )


def _parameter_snapshot(node, changed_only=False, max_parameters=40):
    result = {}
    try:
        pars = list(node.pars())
    except Exception:
        return result

    max_parameters = max(1, int(max_parameters or 40))
    for par in pars:
        include = False
        try:
            is_default = bool(par.isDefault)
        except Exception:
            is_default = False

        if changed_only:
            include = not is_default
        else:
            include = par.name in IMPORTANT_PARAMETERS or not is_default
        if not include:
            continue
        try:
            value = par.eval()
        except Exception:
            try:
                value = par.val
            except Exception:
                value = None
        try:
            mode = str(par.mode)
        except Exception:
            mode = None
        result[par.name] = {
            "value": _jsonable(value),
            "mode": mode,
            "is_default": is_default,
        }
        if len(result) >= max_parameters:
            break
    return result


def _input_paths(node):
    inputs = []
    for attr in ("inputs", "inputCOMPs"):
        try:
            value = getattr(node, attr)
            if callable(value):
                value = value()
            for item in value:
                inputs.append(item.path if item is not None else None)
        except Exception:
            pass
    return inputs


def _operator_flags(node):
    flags = {}
    for flag_name in ("display", "render", "viewer", "bypass", "lock"):
        try:
            flags[flag_name] = bool(getattr(node, flag_name))
        except Exception:
            pass
    return flags


def _operator_dimensions(node):
    result = {}
    for attr in ("width", "height", "numChannels"):
        try:
            value = getattr(node, attr)
        except Exception:
            value = None
        if value is not None:
            result[attr] = _jsonable(value)
    for attr in ("pixelFormat", "aspect"):
        try:
            value = getattr(node, attr)
        except Exception:
            value = None
        if value is not None:
            result[attr] = str(value)
    return result


def _operator_cook_info(node):
    result = {}
    for attr in ("cookTime", "cookFrame", "isCooking"):
        try:
            value = getattr(node, attr)
        except Exception:
            value = None
        if value is not None:
            result[attr] = _jsonable(value)
    for method_name in ("errors", "warnings"):
        try:
            method = getattr(node, method_name)
            value = method() if callable(method) else method
        except Exception:
            continue
        if value:
            result[method_name] = _jsonable(value)
    return result


def _operator_record(
    node,
    include_flags=True,
    include_parameters=False,
    mode="compact",
    changed_only=False,
):
    record = {
        "path": node.path,
        "name": node.name,
        "type": _op_type(node),
        "family": _family(node),
        "inputs": _input_paths(node),
    }
    if include_flags:
        record["flags"] = _operator_flags(node)
    if include_parameters:
        record["parameters"] = _parameter_snapshot(node, changed_only=changed_only)
    if mode != "compact":
        dimensions = _operator_dimensions(node)
        if dimensions:
            record["dimensions"] = dimensions
        cook_info = _operator_cook_info(node)
        if cook_info:
            record["cook"] = cook_info
    return record


def _children(parent_node):
    try:
        value = parent_node.children
        if callable(value):
            value = value()
        return list(value)
    except Exception:
        try:
            return list(parent_node.findChildren(maxDepth=1))
        except Exception:
            return []


def _family_filter_values(family):
    if family is None or family == "":
        return None
    if isinstance(family, (list, tuple)):
        parts = family
    else:
        parts = str(family).split(",")
    values = set()
    for part in parts:
        text = str(part).strip().upper()
        if not text:
            continue
        if not text.endswith(("TOP", "CHOP", "SOP", "DAT", "COMP", "MAT")):
            text = text.upper()
        values.add(text)
    return values or None


def _matches_operator_filters(node, family_values=None, name_contains=None, path_contains=None):
    if family_values is not None and _family(node).upper() not in family_values:
        return False
    if name_contains:
        if str(name_contains).lower() not in node.name.lower():
            return False
    if path_contains:
        if str(path_contains).lower() not in node.path.lower():
            return False
    return True


def _append_operator_records(
    parent_node,
    operators,
    depth,
    mode="compact",
    include_flags=True,
    include_parameters=False,
    changed_only=False,
    family_values=None,
    name_contains=None,
    path_contains=None,
    limit=0,
    stats=None,
):
    stats = stats if stats is not None else {"visited": 0, "truncated": False}
    for child in _children(parent_node):
        stats["visited"] = stats.get("visited", 0) + 1
        if _matches_operator_filters(child, family_values, name_contains, path_contains):
            if limit and len(operators) >= limit:
                stats["truncated"] = True
                return False
            operators.append(
                _operator_record(
                    child,
                    include_flags,
                    include_parameters,
                    mode,
                    changed_only=changed_only,
                )
            )
        if depth > 1 and hasattr(child, "children"):
            should_continue = _append_operator_records(
                child,
                operators,
                depth - 1,
                mode,
                include_flags,
                include_parameters,
                changed_only,
                family_values,
                name_contains,
                path_contains,
                limit,
                stats,
            )
            if should_continue is False:
                return False
    return True


def _get_network_snapshot(
    parent="/project1",
    depth=1,
    mode="compact",
    include_flags=True,
    include_parameters=False,
    family=None,
    name_contains=None,
    path_contains=None,
    limit=0,
    changed_only=False,
):
    parent_node = _get_parent(parent)
    depth = max(1, int(depth or 1))
    if mode not in ("compact", "full"):
        mode = "compact"
    limit = max(0, int(limit or 0))
    family_values = _family_filter_values(family)
    operators = []
    stats = {"visited": 0, "truncated": False}
    _append_operator_records(
        parent_node,
        operators,
        depth,
        mode,
        include_flags,
        include_parameters,
        changed_only,
        family_values,
        name_contains,
        path_contains,
        limit,
        stats,
    )
    filters = {}
    if family_values is not None:
        filters["family"] = sorted(family_values)
    if name_contains:
        filters["name_contains"] = str(name_contains)
    if path_contains:
        filters["path_contains"] = str(path_contains)
    return _ok(
        "get_network_snapshot",
        parent=parent_node.path,
        depth=depth,
        mode=mode,
        include_parameters=bool(include_parameters),
        changed_only=bool(changed_only),
        limit=limit,
        filters=filters,
        visited=stats["visited"],
        truncated=bool(stats["truncated"]),
        count=len(operators),
        operators=operators,
    )


def _get_operator_details(path, include_parameters=True, changed_only=False):
    node = _get_op(path)
    return _ok(
        "get_operator_details",
        operator=_operator_record(
            node,
            include_flags=True,
            include_parameters=include_parameters,
            mode="full",
            changed_only=changed_only,
        ),
    )


def _get_node_parameters(path, changed_only=True, max_parameters=80):
    node = _get_op(path)
    return _ok(
        "get_node_parameters",
        path=node.path,
        parameters=_parameter_snapshot(
            node,
            changed_only=changed_only,
            max_parameters=max_parameters,
        ),
    )


def _delete_operator(path):
    node = _get_op(path)
    deleted_path = node.path
    node.destroy()
    return _ok("delete_operator", path=deleted_path)


def _set_operator_flags(path, display=None, render=None, viewer=None):
    node = _get_op(path)
    changed = {}
    for flag_name, value in (
        ("display", display),
        ("render", render),
        ("viewer", viewer),
    ):
        if value is None:
            continue
        try:
            setattr(node, flag_name, bool(value))
        except Exception as exc:
            raise ValueError(
                "Cannot set %s flag on %s: %s" % (flag_name, node.path, exc)
            )
        changed[flag_name] = bool(value)
    if not changed:
        raise ValueError("No flags were provided.")
    return _ok("set_operator_flags", path=node.path, changed=changed)


def _force_cook(node):
    try:
        node.cook(force=True)
        return True
    except TypeError:
        try:
            node.cook()
            return True
        except Exception:
            return False
    except Exception:
        return False


def _get_top_info(path):
    node = _get_op(path, "TOP")
    if _family(node) != "TOP":
        raise ValueError("Operator is not a TOP: %s" % node.path)
    return _ok(
        "get_top_info",
        path=node.path,
        info=_operator_record(
            node,
            include_flags=True,
            include_parameters=True,
            mode="full",
        ),
    )


def _default_capture_path(node):
    safe = re.sub(r"[^0-9A-Za-z_]+", "_", node.path).strip("_") or "top"
    return os.path.join(tempfile.gettempdir(), "td_mcp_%s.png" % safe)


def _capture_top(
    path,
    output_path=None,
    force_cook=True,
    preview_size=0,
    use_cache=False,
    cache_ttl_frames=1,
):
    node = _get_op(path, "TOP")
    if _family(node) != "TOP":
        raise ValueError("Operator is not a TOP: %s" % node.path)

    output_path = output_path or _default_capture_path(node)
    output_path = os.path.expanduser(str(output_path))
    try:
        preview_size = max(0, int(preview_size or 0))
    except Exception:
        preview_size = 0

    cache_key = ("capture", node.path, output_path, preview_size, bool(force_cook))
    if use_cache:
        cached = _cache_lookup(CAPTURE_CACHE, cache_key, cache_ttl_frames)
        if cached and os.path.exists(output_path):
            result = dict(cached["value"])
            result["cache_hit"] = True
            result["cache_age_frames"] = cached["age_frames"]
            result["cache_age_seconds"] = round(cached["age_seconds"], 4)
            return result

    save_node = node
    did_downsample = False
    if preview_size > 0:
        save_node, did_downsample = _downsample_top_for_analysis(node, preview_size)

    cooked = _force_cook(save_node) if force_cook else False
    folder = os.path.dirname(output_path)
    if folder and not os.path.exists(folder):
        os.makedirs(folder)
    try:
        save_node.save(output_path)
    except Exception as exc:
        raise ValueError(
            "Failed to save TOP %s to %s: %s" % (save_node.path, output_path, exc)
        )
    try:
        file_size = os.path.getsize(output_path)
    except Exception:
        file_size = None
    result = _ok(
        "capture_top",
        path=node.path,
        save_path=save_node.path,
        output_path=output_path,
        force_cook=bool(force_cook),
        cooked=bool(cooked),
        preview_size=preview_size,
        did_downsample=bool(did_downsample),
        dimensions=_operator_dimensions(save_node),
        file_size=file_size,
        cache_hit=False,
    )
    if use_cache:
        _cache_store(CAPTURE_CACHE, cache_key, result)
    return result


def _analysis_parent_for(node):
    bridge = op("/project1/td_mcp_bridge")
    if bridge is not None and hasattr(bridge, "create"):
        return bridge
    parent_node = node.parent()
    if parent_node is not None and hasattr(parent_node, "create"):
        return parent_node
    return _get_parent("/project1")


def _downsample_top_for_analysis(node, downsample=128):
    try:
        width = int(getattr(node, "width"))
        height = int(getattr(node, "height"))
    except Exception:
        return node, False

    downsample = int(downsample or 0)
    if downsample <= 0 or max(width, height) <= downsample:
        return node, False

    parent_node = _analysis_parent_for(node)
    helper = op(parent_node.path + "/td_mcp_analysis_resolution")
    if helper is None:
        helper = parent_node.create("resolutionTOP", "td_mcp_analysis_resolution")
    try:
        _connect(node, helper, 0, 0)
    except Exception:
        # If reconnect fails, still fall back to the source TOP.
        return node, False

    if width >= height:
        target_w = downsample
        target_h = max(1, int(round(float(height) * float(downsample) / float(width))))
    else:
        target_h = downsample
        target_w = max(1, int(round(float(width) * float(downsample) / float(height))))

    _set_par_if_exists(helper, "resolutionw", target_w)
    _set_par_if_exists(helper, "resolutionh", target_h)
    _set_par_if_exists(helper, "w", target_w)
    _set_par_if_exists(helper, "h", target_h)
    _set_par_if_exists(helper, "outputresolution", "custom")
    _set_operator_flags(helper.path, display=False, render=False, viewer=False)
    return helper, True


def _analyze_top_pixels(
    path,
    max_samples=250000,
    downsample=128,
    force_cook=True,
    use_cache=True,
    cache_ttl_frames=1,
):
    node = _get_op(path, "TOP")
    if _family(node) != "TOP":
        raise ValueError("Operator is not a TOP: %s" % node.path)
    try:
        max_samples = max(1, int(max_samples or 1))
    except Exception:
        max_samples = 250000
    try:
        downsample = max(0, int(downsample or 0))
    except Exception:
        downsample = 128

    cache_key = (
        "analyze",
        node.path,
        max_samples,
        downsample,
        bool(force_cook),
    )
    if use_cache:
        cached = _cache_lookup(PIXEL_ANALYSIS_CACHE, cache_key, cache_ttl_frames)
        if cached:
            result = dict(cached["value"])
            result["cache_hit"] = True
            result["cache_age_frames"] = cached["age_frames"]
            result["cache_age_seconds"] = round(cached["age_seconds"], 4)
            return result

    read_node, did_downsample = _downsample_top_for_analysis(node, downsample)
    cooked = _force_cook(read_node) if force_cook else False
    try:
        arr = read_node.numpyArray(delayed=False)
    except TypeError:
        arr = read_node.numpyArray()
    except Exception as exc:
        raise ValueError("Could not read TOP pixels from %s: %s" % (read_node.path, exc))

    if arr is None:
        raise ValueError("TOP returned no pixel array: %s" % node.path)

    try:
        import numpy
    except Exception as exc:
        raise ValueError("NumPy is required inside TouchDesigner for pixel analysis: %s" % exc)

    sample = arr
    try:
        height = int(sample.shape[0])
        width = int(sample.shape[1])
        channels = int(sample.shape[2]) if len(sample.shape) > 2 else 1
    except Exception as exc:
        raise ValueError("Unexpected pixel array shape for %s: %s" % (node.path, exc))

    pixel_count = max(1, width * height)
    if pixel_count > max_samples:
        step = int((float(pixel_count) / float(max_samples)) ** 0.5) + 1
        sample = sample[::step, ::step]

    sample = sample.astype("float64")
    if sample.size == 0:
        raise ValueError("TOP pixel sample is empty: %s" % node.path)

    channel_min = numpy.min(sample, axis=(0, 1)).tolist()
    channel_max = numpy.max(sample, axis=(0, 1)).tolist()
    channel_mean = numpy.mean(sample, axis=(0, 1)).tolist()
    dynamic_range = float(numpy.max(sample) - numpy.min(sample))

    alpha_summary = None
    if channels >= 4:
        alpha = sample[:, :, 3]
        alpha_summary = {
            "min": float(numpy.min(alpha)),
            "max": float(numpy.max(alpha)),
            "mean": float(numpy.mean(alpha)),
            "mostly_transparent": bool(float(numpy.mean(alpha)) < 0.05),
        }

    nonzero_ratio = float(numpy.count_nonzero(sample[:, :, : min(channels, 3)]) / float(sample[:, :, : min(channels, 3)].size))
    is_blank = bool(dynamic_range < 0.0001 or nonzero_ratio < 0.0001)
    result = _ok(
        "analyze_top_pixels",
        path=node.path,
        read_path=read_node.path,
        downsample=downsample,
        did_downsample=bool(did_downsample),
        force_cook=bool(force_cook),
        cooked=bool(cooked),
        use_cache=bool(use_cache),
        cache_ttl_frames=int(cache_ttl_frames or 0),
        cache_hit=False,
        width=width,
        height=height,
        channels=channels,
        sampled_pixels=int(sample.shape[0] * sample.shape[1]),
        channel_min=channel_min,
        channel_max=channel_max,
        channel_mean=channel_mean,
        dynamic_range=dynamic_range,
        nonzero_ratio=nonzero_ratio,
        alpha=alpha_summary,
        is_blank=is_blank,
    )
    if use_cache:
        _cache_store(PIXEL_ANALYSIS_CACHE, cache_key, result)
    return result


def _set_material_color(mat_path, r=1, g=1, b=1, emit=False):
    mat = _get_op(mat_path, "material")
    changed = {}
    color_sets = (
        ("diffr", "diffg", "diffb"),
        ("ambr", "ambg", "ambb"),
        ("basecolorr", "basecolorg", "basecolorb"),
        ("albedor", "albedog", "albedob"),
    )
    for names in color_sets:
        local_changed = False
        for par_name, value in zip(names, (r, g, b)):
            if _set_par_if_exists(mat, par_name, value):
                changed[par_name] = value
                local_changed = True
        if local_changed and names[0].startswith("basecolor"):
            break

    if emit:
        for par_name, value in (("emitr", r), ("emitg", g), ("emitb", b)):
            if _set_par_if_exists(mat, par_name, value):
                changed[par_name] = value

    if not changed:
        raise ValueError("No known color parameters found on material: %s" % mat.path)

    _set_par_if_exists(mat, "ambdiff", 1)
    return _ok("set_material_color", path=mat.path, color=[r, g, b], changed=changed)


def _apply_texture_material(
    geo_path,
    texture_top_path,
    material_name=None,
    base_color=None,
    pixelated=True,
):
    geo = _get_op(geo_path, "geometry")
    texture = _get_op(texture_top_path, "texture TOP")
    if _family(texture) != "TOP":
        raise ValueError("Texture source is not a TOP: %s" % texture.path)

    parent_node = geo.parent()
    if material_name:
        safe_name = re.sub(r"[^0-9A-Za-z_]+", "_", str(material_name)).strip("_")
    else:
        safe_name = geo.name + "_texture_mat"
    mat = op(parent_node.path + "/" + safe_name)
    if mat is None:
        mat = parent_node.create("phongMAT", safe_name)

    assigned_texture_parameter = _set_first_existing(
        mat,
        (
            "colormap",
            "basecolormap",
            "albedomap",
            "diffusemap",
            "map",
        ),
        texture.path,
    )
    if not assigned_texture_parameter:
        raise ValueError("Material has no known texture map parameter: %s" % mat.path)

    if pixelated:
        _set_par_if_exists(mat, "colormapfilter", "nearest")
        _set_par_if_exists(mat, "filter", "nearest")
    _set_par_if_exists(mat, "colormapextendu", "repeat")
    _set_par_if_exists(mat, "colormapextendv", "repeat")

    color = base_color or [1, 1, 1]
    _set_material_color(mat.path, color[0], color[1], color[2], emit=False)

    assigned_material_parameter = _set_first_existing(
        geo,
        ("material", "mat"),
        mat.path,
    )
    if not assigned_material_parameter:
        raise ValueError("Geometry has no material parameter: %s" % geo.path)

    return _ok(
        "apply_texture_material",
        geo_path=geo.path,
        texture_top_path=texture.path,
        material_path=mat.path,
        texture_parameter=assigned_texture_parameter,
        material_parameter=assigned_material_parameter,
        pixelated=bool(pixelated),
    )


def _create_render_scene(geometry_path, name="render_scene", parent="/project1"):
    parent_node = _get_parent(parent)
    geometry = _get_op(geometry_path, "geometry")
    base = re.sub(r"[^0-9A-Za-z_]+", "_", str(name)).strip("_") or "render_scene"

    camera = op(parent_node.path + "/" + base + "_camera")
    if camera is None:
        camera = parent_node.create("cameraCOMP", base + "_camera")
    light = op(parent_node.path + "/" + base + "_light")
    if light is None:
        light = parent_node.create("lightCOMP", base + "_light")
    render = op(parent_node.path + "/" + base + "_render")
    if render is None:
        render = parent_node.create("renderTOP", base + "_render")

    _set_transform(camera.path, tx=0, ty=0, tz=5, rx=0, ry=0, rz=0, sx=1, sy=1, sz=1)
    _set_transform(light.path, tx=2, ty=3, tz=4, rx=0, ry=0, rz=0, sx=1, sy=1, sz=1)
    _set_first_existing(render, ("geometry", "geo"), geometry.path)
    _set_first_existing(render, ("camera", "cam"), camera.path)
    _set_first_existing(render, ("lights", "light"), light.path)
    _set_par_if_exists(render, "resolutionw", 1280)
    _set_par_if_exists(render, "resolutionh", 720)

    _set_operator_flags(geometry.path, display=True, render=True, viewer=True)
    _set_operator_flags(render.path, display=True, render=True, viewer=True)
    _set_node_pos(camera, 0, 260)
    _set_node_pos(light, 180, 260)
    _set_node_pos(render, 360, 260)

    return _ok(
        "create_render_scene",
        geometry_path=geometry.path,
        camera_path=camera.path,
        light_path=light.path,
        render_top=render.path,
    )


def _compose_tops(
    background_top_path,
    foreground_top_path,
    name="scene_composite",
    parent="/project1",
    out_path="/project1/out1",
):
    parent_node = _get_parent(parent)
    background = _get_op(background_top_path, "background TOP")
    foreground = _get_op(foreground_top_path, "foreground TOP")
    if _family(background) != "TOP":
        raise ValueError("Background is not a TOP: %s" % background.path)
    if _family(foreground) != "TOP":
        raise ValueError("Foreground is not a TOP: %s" % foreground.path)

    safe_name = re.sub(r"[^0-9A-Za-z_]+", "_", str(name)).strip("_") or "scene_composite"
    composite = op(parent_node.path + "/" + safe_name)
    if composite is None:
        composite = parent_node.create("compositeTOP", safe_name)

    # TouchDesigner Composite TOP's Over operation expects foreground first.
    _connect(foreground, composite, 0)
    _connect(background, composite, 1)
    _set_par_if_exists(composite, "operand", "over")

    connected_out = None
    if out_path:
        out_top = _get_op(out_path, "output TOP")
        _connect(composite, out_top, 0)
        _set_operator_flags(out_top.path, display=True, render=True, viewer=True)
        connected_out = out_top.path

    _set_operator_flags(composite.path, display=True, render=True, viewer=True)
    _set_node_pos(composite, 620, 0)
    return _ok(
        "compose_tops",
        background_top_path=background.path,
        foreground_top_path=foreground.path,
        composite_top=composite.path,
        out_path=connected_out,
        operand="over",
        input_order="foreground_input_0_background_input_1",
    )


def _create_bridge_component(
    parent="/project1",
    name="td_mcp_bridge",
    port=9980,
    tox_path=None,
    start_active=False,
):
    parent_node = _get_parent(parent)
    safe_name = re.sub(r"[^0-9A-Za-z_]+", "_", str(name)).strip("_") or "td_mcp_bridge"
    bridge = op(parent_node.path + "/" + safe_name)
    if bridge is None:
        bridge = parent_node.create("baseCOMP", safe_name)

    source_dat = op("/project1/td_mcp_callbacks")
    if source_dat is None or not hasattr(source_dat, "text"):
        source_dat = op(bridge.path + "/td_mcp_callbacks")
    if source_dat is None or not hasattr(source_dat, "text"):
        raise ValueError("Could not find td_mcp_callbacks Text DAT to copy into component.")

    callbacks = op(bridge.path + "/td_mcp_callbacks")
    if callbacks is None:
        callbacks = bridge.create("textDAT", "td_mcp_callbacks")
    callbacks.text = source_dat.text
    _set_par_if_exists(callbacks, "language", "python")

    server = op(bridge.path + "/td_mcp_server")
    if server is None:
        server = bridge.create("webserverDAT", "td_mcp_server")
    _set_par_if_exists(server, "port", int(port or 9980))
    _set_first_existing(server, ("callbacks", "callbacksdat"), callbacks.path)
    _set_par_if_exists(server, "active", bool(start_active))

    status = op(bridge.path + "/status")
    if status is None:
        status = bridge.create("textDAT", "status")
    status.text = (
        "td-mcp bridge component\\n"
        "Port: %s\\n"
        "Callbacks: %s\\n"
        "Set td_mcp_server Active=On in a fresh project.\\n"
        % (port, callbacks.path)
    )

    analysis = op(bridge.path + "/td_mcp_analysis_resolution")
    if analysis is None:
        analysis = bridge.create("resolutionTOP", "td_mcp_analysis_resolution")
    _set_par_if_exists(analysis, "resolutionw", 128)
    _set_par_if_exists(analysis, "resolutionh", 128)
    _set_operator_flags(analysis.path, display=False, render=False, viewer=False)

    _set_node_pos(callbacks, -120, 0)
    _set_node_pos(server, 120, 0)
    _set_node_pos(status, 0, -120)
    _set_node_pos(analysis, 0, -240)

    saved_tox = None
    if tox_path:
        tox_path = os.path.expanduser(str(tox_path))
        if not tox_path.lower().endswith(".tox"):
            tox_path += ".tox"
        folder = os.path.dirname(tox_path)
        if folder and not os.path.exists(folder):
            os.makedirs(folder)
        try:
            bridge.save(tox_path)
            saved_tox = tox_path
        except Exception as exc:
            raise ValueError("Created component but failed to export .tox: %s" % exc)

    return _ok(
        "create_bridge_component",
        component_path=bridge.path,
        callbacks_dat=callbacks.path,
        webserver_dat=server.path,
        port=int(port or 9980),
        start_active=bool(start_active),
        tox_path=saved_tox,
        note=(
            "Use the .tox by dragging it into a fresh TouchDesigner project, "
            "then set td_mcp_server Active=On."
        ),
    )


def _execute_batch(actions, continue_on_error=False):
    if not isinstance(actions, list):
        raise ValueError("actions must be a list of action objects.")

    results = []
    allowed_actions = set(ACTIONS.keys()) - set(["execute_batch"])
    for index, action_item in enumerate(actions):
        item_started = time.perf_counter()
        action = None
        if not isinstance(action_item, dict):
            result = _error(
                "execute_batch",
                "Batch item %s is not an object." % index,
            )
        else:
            action = action_item.get("action")
            args = action_item.get("args") or {}
            if action not in allowed_actions:
                result = _error(
                    "execute_batch",
                    "Action '%s' is not allowed in execute_batch." % action,
                )
            elif not isinstance(args, dict):
                result = _error(
                    "execute_batch",
                    "Action '%s' args must be an object." % action,
                )
            else:
                result = _safe_call(action, ACTIONS[action], **args)

        if isinstance(result, dict) and "elapsed_ms" not in result:
            result["elapsed_ms"] = _elapsed_ms(item_started)
        results.append(
            {
                "index": index,
                "action": action,
                "elapsed_ms": result.get("elapsed_ms") if isinstance(result, dict) else None,
                "result": result,
            }
        )
        if not result.get("ok") and not continue_on_error:
            return _ok(
                "execute_batch",
                ok=False,
                completed=len(results),
                failed_index=index,
                results=results,
            )

    all_ok = all(item["result"].get("ok") for item in results)
    return _ok(
        "execute_batch",
        ok=all_ok,
        completed=len(results),
        failed_index=None if all_ok else next(
            (
                item["index"]
                for item in results
                if not item["result"].get("ok")
            ),
            None,
        ),
        results=results,
    )


def _python_exec_enabled():
    if os.environ.get("TD_MCP_ENABLE_PYTHON_EXEC") == "1":
        return True
    marker = op("/project1/td_mcp_enable_python_exec")
    if marker is not None and hasattr(marker, "text"):
        return marker.text.strip() == "1"
    return False


def _run_python_script(script):
    if not _python_exec_enabled():
        return _error(
            "run_python_script",
            (
                "Python execution is disabled. Set TD_MCP_ENABLE_PYTHON_EXEC=1 "
                "before launching TouchDesigner, or create /project1/"
                "td_mcp_enable_python_exec Text DAT containing 1."
            ),
        )

    stdout = io.StringIO()
    stderr = io.StringIO()
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    local_vars = {"op": op, "project": project, "me": me, "result": None}

    try:
        sys.stdout = stdout
        sys.stderr = stderr
        exec(str(script), globals(), local_vars)
    except Exception as exc:
        return _error(
            "run_python_script",
            "Execution error: %s" % exc,
            {"traceback": traceback.format_exc(limit=10)},
        )
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr

    return _ok(
        "run_python_script",
        stdout=stdout.getvalue(),
        stderr=stderr.getvalue(),
        result=_jsonable(local_vars.get("result")),
    )


def _save_project():
    try:
        project.save()
    except TypeError:
        project.save(project.name)
    return _ok("save_project", saved=True)


ACTIONS = {
    "healthcheck": _healthcheck,
    "create_operator": _create_operator,
    "connect_nodes": _connect_nodes,
    "set_parameter": _set_parameter,
    "set_transform": _set_transform,
    "set_glsl_code": _set_glsl_code,
    "create_shader_chain": _create_shader_chain,
    "create_motion_lfo": _create_motion_lfo,
    "create_noise_motion": _create_noise_motion,
    "export_chop_to_parameter": _export_chop_to_parameter,
    "get_network_snapshot": _get_network_snapshot,
    "get_operator_details": _get_operator_details,
    "get_node_parameters": _get_node_parameters,
    "delete_operator": _delete_operator,
    "set_operator_flags": _set_operator_flags,
    "get_top_info": _get_top_info,
    "capture_top": _capture_top,
    "analyze_top_pixels": _analyze_top_pixels,
    "create_render_scene": _create_render_scene,
    "apply_texture_material": _apply_texture_material,
    "set_material_color": _set_material_color,
    "compose_tops": _compose_tops,
    "create_bridge_component": _create_bridge_component,
    "execute_batch": _execute_batch,
    "run_python_script": _run_python_script,
    "save_project": _save_project,
}


def _write_json_response(response, status_code, payload):
    response["statusCode"] = status_code
    response["statusReason"] = "OK" if status_code == 200 else "Error"
    response["Content-Type"] = "application/json"
    response["data"] = json.dumps(payload)
    return response


def onHTTPRequest(dat, request, response):
    method = request.get("method", "GET")
    if method == "GET":
        return _write_json_response(
            response,
            200,
            {
                "ok": True,
                "service": "td-mcp",
                "version": BRIDGE_VERSION,
                "actions": sorted(ACTIONS.keys()),
            },
        )

    if method != "POST":
        return _write_json_response(
            response,
            405,
            {"ok": False, "error": "Only GET and POST are supported."},
        )

    raw = request.get("data", "")
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")

    try:
        payload = json.loads(raw or "{}")
    except Exception as exc:
        return _write_json_response(
            response,
            400,
            {"ok": False, "error": "Invalid JSON payload.", "detail": str(exc)},
        )

    action = payload.get("action")
    args = payload.get("args") or {}
    if action not in ACTIONS:
        return _write_json_response(
            response,
            400,
            {"ok": False, "error": "Unknown action: %s" % action},
        )

    if not isinstance(args, dict):
        return _write_json_response(
            response,
            400,
            {"ok": False, "error": "Payload args must be a JSON object."},
        )

    result = _safe_call(action, ACTIONS[action], **args)
    return _write_json_response(response, 200, result)


def onWebSocketOpen(dat, client, uri):
    return


def onWebSocketClose(dat, client):
    return


def onWebSocketReceiveText(dat, client, data):
    dat.webSocketSendText(client, data)
    return


def onWebSocketReceiveBinary(dat, client, data):
    dat.webSocketSendBinary(client, data)
    return


def onWebSocketReceivePing(dat, client, data):
    dat.webSocketSendPong(client, data=data)
    return


def onWebSocketReceivePong(dat, client, data):
    return


def onServerStart(dat):
    return


def onServerStop(dat):
    return
