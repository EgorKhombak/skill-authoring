# /// script
# requires-python = ">=3.13"
# dependencies = ["PyYAML==6.0.3"]
# ///
"""Index OpenAPI/Swagger specs, extract operation subsets, expand one operation.

Usage:
    uv run openapi_extract.py SPEC [--grep TEXT] [--limit N]
    uv run openapi_extract.py SPEC --select "GET /pets/{id}" [--select ...]
                                 [--select-id OPERATION_ID ...] [--out FILE]
    uv run openapi_extract.py SPEC --detail (--select ... | --select-id ...)
                                 [--max-depth 12] [--out FILE]

stdout is exactly one JSON document. Exit codes: 0 success, 1 error.
"""

import argparse
import difflib
import json
import sys
import urllib.parse
from pathlib import Path

MAX_STDOUT_BYTES = 102400
HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
V3_SECTIONS = ("schemas", "parameters", "responses", "requestBodies", "headers", "examples")
V2_SECTIONS = ("definitions", "parameters", "responses")
TIMESTAMP_TAG = "tag:yaml.org,2002:timestamp"


class CliError(Exception):
    def __init__(self, code: str, message: str, *, exit_code: int = 1, **details) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.details = details


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def emit_json(value) -> None:
    # sys.stdout is looked up at call time so tests can redirect the stream.
    sys.stdout.write(json.dumps(value, ensure_ascii=False, default=str) + "\n")


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise CliError("usage_error", message)

    def exit(self, status=0, message=None):
        if status:
            raise CliError("usage_error", message or "usage error")
        argparse.ArgumentParser.exit(self, 0, message)  # --help: plain help on stdout, exit 0


# --- Loading ---

def make_yaml_loader():
    import yaml

    base = getattr(yaml, "CSafeLoader", None) or yaml.SafeLoader
    resolvers = {}
    for ch, entries in base.yaml_implicit_resolvers.items():
        kept = [(tag, resolver) for tag, resolver in entries if tag != TIMESTAMP_TAG]
        if kept:
            resolvers[ch] = kept
    return type("NoTimestampLoader", (base,), {"yaml_implicit_resolvers": resolvers})


def ref_segments(ref):
    """Split a local JSON pointer into decoded segments; None when not a usable local ref."""
    if not ref.startswith("#/"):
        return None
    segments = []
    for part in ref[2:].split("/"):
        part = urllib.parse.unquote(part)
        segments.append(part.replace("~1", "/").replace("~0", "~"))
    return segments


def resolve_pointer(spec, segments):
    node = spec
    for segment in segments:
        if not isinstance(node, dict) or segment not in node:
            return None
        node = node[segment]
    return node


def detect_version(spec):
    if not isinstance(spec, dict):
        raise CliError("invalid_spec", "spec root is not a mapping")
    if str(spec.get("swagger")) == "2.0":
        is_v2 = True
    elif str(spec.get("openapi", "")).startswith("3."):
        is_v2 = False
    else:
        raise CliError("unsupported_spec", "spec is neither Swagger 2.0 nor OpenAPI 3.x")
    if not isinstance(spec.get("paths"), dict):
        raise CliError("invalid_spec", "spec has no paths block")
    spec["paths"] = {str(key): value for key, value in spec["paths"].items()}
    return is_v2


def load_spec(path):
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise CliError("usage_error", f"cannot read spec file: {exc.strerror or exc}") from exc
    stripped = text.lstrip()
    if stripped.startswith("{"):
        try:
            spec = json.loads(stripped)
        except ValueError as exc:
            raise CliError("invalid_spec", f"spec is not valid JSON: {exc}") from exc
    else:
        import yaml

        try:
            spec = yaml.load(text, Loader=make_yaml_loader())
        except yaml.YAMLError as exc:
            raise CliError("invalid_spec", "spec is not valid YAML") from exc
    return spec, detect_version(spec)


# --- Index ---

def list_operations(spec):
    operations = []
    for path, item in spec["paths"].items():
        if not isinstance(item, dict):
            continue
        for method, operation in item.items():
            if method.lower() in HTTP_METHODS and isinstance(operation, dict):
                operations.append((path, method.lower(), operation))
    return operations


def index_row(path, method, operation):
    summary = operation.get("summary")
    tags = operation.get("tags")
    return {"method": method.upper(), "path": path, "operationId": operation.get("operationId"),
            "summary": ("" if summary is None else str(summary))[:120],
            "tags": [str(tag) for tag in tags] if isinstance(tags, list) else [],
            "deprecated": bool(operation.get("deprecated", False))}


def build_index(spec, grep, limit):
    rows = [index_row(path, method, op) for path, method, op in list_operations(spec)]
    if grep:
        needle = grep.lower()
        rows = [row for row in rows
                if needle in " ".join([row["path"], row["operationId"] or "", row["summary"],
                                       " ".join(row["tags"])]).lower()]
    page = rows[:limit]
    return {"ok": True, "total": len(rows), "returned": len(page),
            "truncated": len(page) < len(rows), "operations": page}


# --- References ---

def collect_refs(spec, is_v2, sources, warnings):
    """Iteratively follow $refs from source nodes, copying targets to their original places."""
    sections = V2_SECTIONS if is_v2 else V3_SECTIONS
    tree = {}
    whole = set()
    scan_stack = list(sources)
    queue = []
    queued = set()

    def queue_ref(ref):
        segments = ref_segments(ref)
        if segments is None:
            warnings.append(f"external ref is not followed: {ref}")
            return
        allowed = segments[0] in sections if is_v2 else (
            len(segments) > 1 and segments[0] == "components" and segments[1] in sections)
        if not allowed:
            warnings.append(f"unsupported ref target: {ref}")
            return
        if tuple(segments) not in queued:
            queued.add(tuple(segments))
            queue.append((segments, ref))

    def place(segments, value):
        node = tree
        for segment in segments[:-1]:
            child = node.get(segment)
            if not isinstance(child, dict):
                child = {}
                node[segment] = child
            node = child
        node[segments[-1]] = value

    while scan_stack or queue:
        while scan_stack:
            node = scan_stack.pop()
            if isinstance(node, dict):
                ref = node.get("$ref")
                if isinstance(ref, str):
                    queue_ref(ref)
                scan_stack.extend(node.values())
            elif isinstance(node, list):
                scan_stack.extend(node)
        while queue:
            segments, ref = queue.pop()
            key = tuple(segments)
            if key in whole or any(key[:size] in whole for size in range(1, len(key))):
                continue  # a more complete copy of this subtree is already collected
            whole = {done for done in whole if not (len(done) > len(key) and done[:len(key)] == key)}
            value = resolve_pointer(spec, segments)
            if value is None:
                warnings.append(f"unresolved ref: {ref}")
                continue
            place(segments, value)
            whole.add(key)
            scan_stack.append(value)  # transitive refs
    return tree


def merge_deep(dst, src):
    for key, value in src.items():
        if isinstance(value, dict) and isinstance(dst.get(key), dict):
            merge_deep(dst[key], value)
        else:
            dst[key] = value


# --- Extract ---

def parse_selector(value):
    parts = value.split(None, 1)
    if len(parts) != 2:
        raise CliError("usage_error", f'--select expects "METHOD /path", got: {value}')
    return parts[0].upper(), parts[1]


def select_operations(operations, selects, select_ids, warnings):
    matches = []
    for value in selects:
        method, path = parse_selector(value)
        hits = [entry for entry in operations
                if entry[1].upper() == method and entry[0] == path]
        if not hits:
            names = [f"{m.upper()} {p}" for p, m, _ in operations]
            raise CliError("operation_not_found", f"no operation matches: {method} {path}", requested=f"{method} {path}",
                           candidates=difflib.get_close_matches(f"{method} {path}", names, n=5))
        matches.extend(hits)
    by_id = {}
    for entry in operations:
        operation_id = entry[2].get("operationId")
        if isinstance(operation_id, str):
            by_id.setdefault(operation_id, []).append(entry)
    for operation_id in select_ids:
        hits = by_id.get(operation_id, [])
        if not hits:
            raise CliError("operation_not_found", f"no operation with operationId: {operation_id}", requested=operation_id,
                           candidates=difflib.get_close_matches(operation_id, sorted(by_id), n=5))
        if len(hits) > 1:
            raise CliError("ambiguous_operation_id", f"operationId is used by several operations: {operation_id}",
                           operation_id=operation_id,
                           operations=[{"method": m.upper(), "path": p} for p, m, _ in hits])
        matches.extend(hits)
    entries, seen = [], set()
    for entry in matches:
        key = (entry[0], entry[1])
        if key in seen:
            warnings.append(f"duplicate selection: {entry[1].upper()} {entry[0]}")
            continue
        seen.add(key)
        entries.append(entry)
    return entries


def security_scheme_names(spec, entries):
    names = set()
    requirements = [spec.get("security")] + [op.get("security") for _, _, op in entries]
    for block in requirements:
        if isinstance(block, list):
            for requirement in block:
                if isinstance(requirement, dict):
                    names.update(requirement)
    return names


def build_mini_spec(spec, is_v2, entries, warnings):
    out = {}
    top_keys = (("swagger", "info", "host", "basePath", "schemes", "consumes", "produces", "security")
                if is_v2 else ("openapi", "info", "servers", "security"))
    for key in top_keys:
        if key in spec:
            out[key] = spec[key]
    paths_out = {}
    sources = []
    for path, method, operation in entries:
        item = spec["paths"].get(path)
        item = item if isinstance(item, dict) else {}
        item_out = paths_out.setdefault(path, {})
        if isinstance(item.get("parameters"), list):
            item_out["parameters"] = item["parameters"]
            sources.append(item["parameters"])
        item_out[method] = operation
        sources.append(operation)
    out["paths"] = paths_out
    if is_v2:
        definitions, container, key = spec.get("securityDefinitions"), out, "securityDefinitions"
    else:
        container, key = out.setdefault("components", {}), "securitySchemes"
        definitions = (spec.get("components") or {}).get("securitySchemes")
    if isinstance(definitions, dict):
        used = {name: definitions[name] for name in security_scheme_names(spec, entries) if name in definitions}
        if used:
            container[key] = used
    merge_deep(out, collect_refs(spec, is_v2, sources, warnings))
    return out


# --- Detail ---

def expand_node(node, spec, is_v2, depth, stack, max_depth):
    if isinstance(node, list):
        return [expand_node(child, spec, is_v2, depth, stack, max_depth) for child in node]
    if not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/"):
        segments = ref_segments(ref)
        key = tuple(segments)
        if key in stack:
            return {"$circular": ref}
        if depth >= max_depth:
            return {"$truncated": ref}
        target = resolve_pointer(spec, segments)
        if target is None:
            return dict(node)  # dangling ref stays as written
        expanded = expand_node(target, spec, is_v2, depth + 1, stack + (key,), max_depth)
        siblings = {k: expand_node(v, spec, is_v2, depth, stack, max_depth)
                    for k, v in node.items() if k != "$ref"}
        if isinstance(expanded, dict):
            expanded = {**expanded, **siblings}  # 3.1 style $ref siblings override
        return expanded
    out = {}
    for name, value in node.items():
        if name == "discriminator" and isinstance(value, dict) and isinstance(value.get("mapping"), dict):
            out[name] = {**value, "mapping": {label: expand_mapping_target(target, spec, is_v2, depth, stack, max_depth)
                                              for label, target in value["mapping"].items()}}
        else:
            out[name] = expand_node(value, spec, is_v2, depth, stack, max_depth)
    return out


def expand_mapping_target(target, spec, is_v2, depth, stack, max_depth):
    if not isinstance(target, str):
        return target
    ref = target if target.startswith("#") else f"#/{'definitions' if is_v2 else 'components/schemas'}/{target}"
    expanded = expand_node({"$ref": ref}, spec, is_v2, depth, stack, max_depth)
    return target if isinstance(expanded, dict) and "$ref" in expanded else expanded


def merge_parameters(expander, path_parameters, operation_parameters):
    merged, positions = [], {}
    for parameter in (path_parameters or []) + (operation_parameters or []):
        if not isinstance(parameter, dict):
            continue
        expanded = expander(parameter)
        key = (expanded.get("in"), expanded.get("name"))
        if key in positions:
            merged[positions[key]] = expanded  # operation level overrides by (in, name)
        else:
            positions[key] = len(merged)
            merged.append(expanded)
    return merged


def swagger2_request_body(spec, operation, parameters):
    body = next((p for p in parameters if p.get("in") == "body"), None)
    if body is None:
        return None, parameters
    rest = [p for p in parameters if p.get("in") != "body"]
    content_types = operation.get("consumes") or spec.get("consumes") or ["application/json"]
    request_body = {"content": {ct: {"schema": body.get("schema")} for ct in content_types
                                if isinstance(ct, str)}}
    if body.get("required"):
        request_body["required"] = True
    return request_body, rest


def build_detail(spec, is_v2, entry, max_depth):
    path, method, operation = entry
    item = spec["paths"].get(path)
    path_parameters = item.get("parameters") if isinstance(item, dict) else None
    expander = lambda node: expand_node(node, spec, is_v2, 0, (), max_depth)
    parameters = merge_parameters(expander, path_parameters, operation.get("parameters"))
    request_body = operation.get("requestBody")
    if is_v2 and request_body is None:
        request_body, parameters = swagger2_request_body(spec, operation, parameters)
    security = operation.get("security")
    if security is None:
        security = spec.get("security") or []
    return {"ok": True, "method": method.upper(), "path": path, "operationId": operation.get("operationId"),
            "summary": operation.get("summary"), "description": operation.get("description"),
            "deprecated": bool(operation.get("deprecated", False)),
            "parameters": parameters,  # already expanded by merge_parameters
            "requestBody": expander(request_body) if request_body is not None else None,
            "responses": expander(operation.get("responses") or {}), "security": expander(security),
            "extensions": {name: value for name, value in operation.items() if name.startswith("x-")}}


# --- CLI ---

def emit_result(result, out_path, operation_count):
    text = json.dumps(result, ensure_ascii=False, default=str)
    size = len(text.encode("utf-8"))
    if out_path:
        target = Path(out_path).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
        return {"ok": True, "file": str(target), "bytes": size, "operations": operation_count}
    if size > MAX_STDOUT_BYTES:
        raise CliError("output_too_large",
                       f"result is {size} bytes, above the {MAX_STDOUT_BYTES} stdout limit; "
                       "rerun with --out FILE (a file in the session work directory) to receive a receipt instead")
    return result


def build_parser():
    parser = JsonArgumentParser(description="Index, select and expand parts of an OpenAPI/Swagger spec.")
    parser.add_argument("spec", help="spec file, JSON or YAML (the extension is not checked)")
    parser.add_argument("--grep", help="case-insensitive substring over path, operationId, summary and tags")
    parser.add_argument("--limit", type=int, default=200, help="maximum operations in the index (default 200)")
    parser.add_argument("--select", action="append", metavar="METHOD /path",
                        help='select an operation, e.g. "GET /pets/{id}"; repeatable')
    parser.add_argument("--select-id", action="append", metavar="OPERATION_ID",
                        help="select an operation by exact operationId; repeatable")
    parser.add_argument("--detail", action="store_true",
                        help="fully expand exactly one selected operation instead of a mini-spec")
    parser.add_argument("--max-depth", type=int, default=12,
                        help="maximum recursive ref expansions for --detail (default 12)")
    parser.add_argument("--out", help="write the full result to this file and print a receipt instead")
    return parser


def main(argv):
    args = build_parser().parse_args(argv)
    if args.limit < 1:
        raise CliError("usage_error", "--limit must be at least 1")
    if args.max_depth < 1:
        raise CliError("usage_error", "--max-depth must be at least 1")
    spec, is_v2 = load_spec(args.spec)
    if args.detail and not (args.select or args.select_id):
        raise CliError("usage_error", "--detail requires --select or --select-id")
    if not (args.select or args.select_id):
        index = build_index(spec, args.grep, args.limit)
        return emit_result(index, args.out, index.get("total", 0))
    warnings = []
    entries = select_operations(list_operations(spec), args.select or [], args.select_id or [], warnings)
    if args.detail:
        if len(entries) != 1:
            raise CliError("detail_needs_one_operation",
                           f"--detail needs exactly one operation, {len(entries)} were selected",
                           exit_code=1,
                           operations=[{"method": m.upper(), "path": p} for p, m, _ in entries])
        return emit_result(build_detail(spec, is_v2, entries[0], args.max_depth), args.out, 1)
    mini_spec = build_mini_spec(spec, is_v2, entries, warnings)
    return emit_result({"ok": True, "operations": len(entries), "spec": mini_spec,
                        "warnings": warnings}, args.out, len(entries))


def run_cli(main_fn, argv=None) -> int:
    try:
        emit_json(main_fn(list(sys.argv[1:] if argv is None else argv)))
        return 0
    except CliError as exc:
        emit_json({"ok": False, "error": {"code": exc.code, "message": exc.message, **exc.details}})
        return exc.exit_code
    except Exception:  # never leak the text: it can echo spec content or local paths
        emit_json({"ok": False, "error": {"code": "internal_error", "message": "Unexpected error"}})
        return 1


if __name__ == "__main__":
    configure_stdio()
    raise SystemExit(run_cli(main))
