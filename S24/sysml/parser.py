import re
from typing import Any, Dict, List, Optional

from S24.sysml.ast import Model, PartNode

def parse_sysml(sysml_text: str) -> Model:
    '''
    Parses the model to a structured python object: Model with rules such as ingore Requirements blocks etc.
    '''

    sysml_text = _normalize_multiline_attributes(sysml_text)
    sysml_text = _normalize_multiline_interfaces(sysml_text)

    model = Model()
    current_stack: List[PartNode] = []
    brace_stack: List[str] = []
    current_port: Optional[Dict[str, Any]] = None
    req_ctx: Optional[Dict[str, Any]] = None
    current_verification: Optional[str] = None

    for raw_line in sysml_text.splitlines():
        # Inside a *Requirements package: only the requirement reader sees these lines, so
        # parts, ports and interfaces are never affected. It counts braces itself and hands
        # back control when the package's closing brace is reached.
        if brace_stack and brace_stack[-1] == "req_pkg":
            _parse_requirement_line(raw_line, req_ctx, model)
            if req_ctx["depth"] == 0:
                brace_stack.pop()
                req_ctx = None
            continue

        line = _strip_comment(raw_line).strip()
        if not line:
            continue

        m = re.match(r"package\s+(?:'([^']+)'|(\w+))\s*\{", line)
        if m:
            pkg_name = m.group(1) or m.group(2)

            if "Requirement" in pkg_name or "Requirements" in pkg_name:
                brace_stack.append("req_pkg")
                req_ctx = {"package": pkg_name, "depth": 1, "stack": [],
                           "doc": None, "constraint": None, "meta": None, "derivation": None}
                continue

            if model.package_name is None:
                model.package_name = pkg_name

            brace_stack.append("package")
            continue

        if line.startswith("private import"):
            continue

        if re.match(r"view\s+", line):
            continue

        if line.startswith("metadata"):
            if current_stack:
                key = f"metadata_{len(current_stack[-1].metadata) + 1}"
                current_stack[-1].metadata[key] = line
            continue

        m = re.match(r"part\s+(?:def\s+)?(\w+)(?:\s*:\s*\w+)?\s*\{", line)
        if m:
            part_name = m.group(1)
            node = PartNode(name=part_name)

            if current_stack:
                current_stack[-1].children[part_name] = node
            else:
                model.parts[part_name] = node

            current_stack.append(node)
            brace_stack.append("part")
            continue

        m = re.match(r"port\s+(\w+)\s*\{", line)
        if m and current_stack:
            port_name = m.group(1)
            current_port = {
                "name": port_name,
                "direction": [],
                "items": []
            }
            current_stack[-1].ports[port_name] = current_port
            brace_stack.append("port")
            continue

        m = re.match(
            r"interface\s+(\w+)\s*:\s*([\w:]+)\s+connect\s+([\w\.:]+)\s+to\s+([\w\.:]+)\s*;",
            line
        )
        if m:
            iface_name = m.group(1)
            iface_type = m.group(2)
            src = m.group(3)
            dst = m.group(4)

            flow = _infer_interface_flow(iface_type)

            model.interfaces.append({
                "name": iface_name,
                "type": iface_type,
                "flow": flow,
                "from": src,
                "to": dst,
            })
            continue

        # `satisfy requirement habitatPowerTest :> LSP1_8::LSP1_8_1;` inside a part.
        m = re.match(r"satisfy\s+requirement\s+(\w+)\s*:>\s*(.+?)\s*;", line)
        if m:
            model.satisfy_links.append({
                "part": current_stack[-1].name if current_stack else None,
                "test": m.group(1),
                "ref": m.group(2),
            })
            continue

        # `verification HabitatPowerTest {` ... `verify LSP1_8::LSP1_8_1 {`: which case verifies
        # which requirement. Nothing else reads these lines.
        m = re.match(r"verification\s+(?:def\s+)?(\w+)", line)
        if m:
            current_verification = m.group(1)
            continue
        m = re.match(r"verify\s+(?:requirement\s+)?(.+?)\s*(?:\{.*|;)$", line)
        if m:
            model.verify_links.append({"case": current_verification, "ref": m.group(1)})
            continue

        if line == "}":
            if brace_stack:
                ctx = brace_stack.pop()

                if ctx == "part":
                    if current_stack:
                        current_stack.pop()

                elif ctx == "port":
                    current_port = None

            continue

        if current_port:
            m = re.match(r"(in|out)\s+item\s+(\w+);", line)
            if m:
                direction, item_name = m.groups()
                current_port["direction"].append(direction)
                current_port["items"].append(item_name)
            continue

        if current_stack:
            m = re.match(r"attribute\s+(\w+)\s*=\s*(.+);", line)
            if m:
                attr_name = m.group(1)
                raw_val = m.group(2).strip()
                current_stack[-1].attributes_raw[attr_name] = raw_val
                continue

    _finalize_requirements(model)
    return model

#------------------------------------------------------------------------------------
# Requirements
#
# Reads blocks such as
#     requirement <LSP1_8> 'Habitation Module' {
#         doc /* ... */
#         subject lsp1 :> LSP1;
#         requirement <LSP1_8_1> 'Maximum Habitat Continuous Power' {
#             doc /* ... */
#             require constraint { lsp1.HabitationModule.constantPowerRate <= 5 }
#         }
#     }
# A nested requirement is a child of the one around it; its level is its nesting depth.

_REQ_OPEN = re.compile(r"requirement\s+(?:def\s+)?(?:<([^>]+)>\s*)?(?:'([^']+)'|(\w+))\s*(?::>\s*[^{]*)?\{")
_REQ_CONSTRAINT_OPEN = re.compile(r"(?:require|assume)\s+constraint\s*\{(.*)$")
_DERIVATION_OPEN = re.compile(r"#derivation\s+connection\b[^{]*\{")
_DERIVATION_END = re.compile(r"end\s+#(original|derive)\s*::>\s*([^;]+);")
_REQ_SUBJECT = re.compile(r"subject\s+(\w+)\s*:>\s*([\w\.:]+)\s*;")
_REQ_ATTRIBUTE = re.compile(r"attribute\s+(\w+)\s*(?::\s*([\w:]+))?\s*(?:=\s*(.+?))?\s*;")
_CONSTRAINT_CLAUSE = re.compile(r"^(.+?)\s*(>=|<=|==|!=|>|<)\s*(.+)$")
# @Rationale { text = "..."; }  /  metadata VerificationMethod { kind = ...; }
_REQ_METADATA = re.compile(r"(?:@|metadata\s+)([\w:]+)(.*)$")
_META_FIELD = re.compile(r"(\w+)\s*=\s*(\"[^\"]*\"|[^;}]+?)\s*(?:;|$)")
# 5 [kW]  /  1.5e3 [SI::kg]
_VALUE_WITH_UNIT = re.compile(r"^(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*\[\s*([^\]]+?)\s*\]$")


def _parse_requirement_line(raw_line: str, ctx: Dict[str, Any], model: Model) -> None:
    stack: List[Dict[str, Any]] = ctx["stack"]
    current = stack[-1] if stack else None
    stripped = raw_line.strip()

    # Continuation of a multi-line doc /* ... */ comment.
    if ctx["doc"] is not None:
        if "*/" in stripped:
            ctx["doc"].append(stripped.split("*/", 1)[0])
            if current is not None:
                current["text"] = _clean_doc(" ".join(ctx["doc"]))
            ctx["doc"] = None
        else:
            ctx["doc"].append(stripped)
        return

    m = re.match(r"doc\s*/\*(.*)$", stripped)
    if m:
        rest = m.group(1)
        if "*/" in rest:
            if current is not None:
                current["text"] = _clean_doc(rest.split("*/", 1)[0])
        else:
            ctx["doc"] = [rest]
        return

    # A line that is only a // comment: keep it as a note (e.g. "No direct attribute").
    if stripped.startswith("//"):
        if current is not None:
            current["notes"].append(stripped.lstrip("/").strip())
        return

    line = _strip_comment(raw_line).strip()
    if not line:
        return

    # Body of a `require constraint { ... }` block.
    if ctx["constraint"] is not None:
        if "}" in line:
            ctx["constraint"].append(line.split("}", 1)[0])
            _add_constraint(current, " ".join(ctx["constraint"]))
            ctx["constraint"] = None
            ctx["depth"] -= 1
        else:
            ctx["constraint"].append(line)
        return

    # Body of a `#derivation connection { end #original ::> X; end #derive ::> Y; }` block.
    if ctx.get("derivation") is not None:
        for kind, ref in _DERIVATION_END.findall(line):
            entry = ctx["derivation"]
            if kind == "original":
                entry["original"] = ref.strip()
            else:
                entry["derived"].append(ref.strip())
        if "}" in line:
            model.derivations.append(ctx["derivation"])
            ctx["derivation"] = None
            ctx["depth"] -= 1
        return
    if _DERIVATION_OPEN.match(line):
        ctx["derivation"] = {"original": None, "derived": []}
        ctx["depth"] += 1
        rest = line.split("{", 1)[1]
        if rest.strip():
            return _parse_requirement_line(rest, ctx, model)
        return

    # Body of a multi-line metadata block: @StatusInfo { ... }
    if ctx.get("meta") is not None:
        _add_meta_fields(ctx["meta"], line.split("}", 1)[0])
        if "}" in line:
            ctx["meta"] = None
            ctx["depth"] -= 1
        return

    m = _REQ_OPEN.match(line)
    if m:
        ctx["depth"] += 1
        req = {
            "id": (m.group(1) or "").strip() or None,
            "name": m.group(2) or m.group(3),
            "package": ctx["package"],
            "level": len(stack),
            "parent": current["id"] if current else None,
            "children": [],
            "text": "",
            "subject": None,
            "attributes": [],
            "constraints": [],
            "notes": [],
            "_depth": ctx["depth"],
            "_parent_ref": current,
        }
        if current is not None:
            current["children"].append(req["id"] or req["name"])
        model.requirements.append(req)
        stack.append(req)
        return

    m = _REQ_CONSTRAINT_OPEN.match(line)
    if m:
        body = m.group(1)
        if "}" in body:                       # require constraint { a >= 1 }
            _add_constraint(current, body.split("}", 1)[0])
        else:
            ctx["constraint"] = [body]
            ctx["depth"] += 1
        return

    if current is not None:
        m = _REQ_SUBJECT.match(line)
        if m:
            current["subject"] = {"alias": m.group(1), "target": m.group(2)}
            return
        m = _REQ_ATTRIBUTE.match(line)
        if m:
            current["attributes"].append({"name": m.group(1), "type": m.group(2), "value": m.group(3)})
            return
        m = _REQ_METADATA.match(line)
        if m:
            name = m.group(1).split("::")[-1]
            entry = current.setdefault("metadata", {}).setdefault(name, {})
            rest = m.group(2)
            if "{" in rest:
                body = rest.split("{", 1)[1]
                _add_meta_fields(entry, body.split("}", 1)[0])
                if "}" not in body:
                    ctx["meta"] = entry
                    ctx["depth"] += 1
            return

    # Any other line (view ..., expose ...;, closing braces): only track the nesting.
    ctx["depth"] += line.count("{")
    for _ in range(line.count("}")):
        if stack and ctx["depth"] == stack[-1]["_depth"]:
            stack.pop()
        ctx["depth"] -= 1


def _add_meta_fields(entry: Dict[str, Any], text: str) -> None:
    for key, value in _META_FIELD.findall(text):
        entry[key] = value.strip().strip('"')


def _clean_doc(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _number(text: str) -> Any:
    text = text.strip()
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return None


def _add_constraint(req: Optional[Dict[str, Any]], expression: str) -> None:
    """Split `a >= 1 and b == c` into clauses and resolve each variable through the
    requirement's subject (inherited from a parent requirement when it has none)."""
    if req is None:
        return
    expression = _clean_doc(expression)
    if not expression:
        return

    subjects: Dict[str, str] = {}
    node = req
    while node is not None:
        if node["subject"] and node["subject"]["alias"] not in subjects:
            subjects[node["subject"]["alias"]] = node["subject"]["target"]
        node = node["_parent_ref"]

    for clause in re.split(r"\s+and\s+", expression):
        entry: Dict[str, Any] = {"expression": clause}
        m = _CONSTRAINT_CLAUSE.match(clause)
        if m:
            lhs, op, rhs = m.group(1).strip(), m.group(2), m.group(3).strip()
            head, _, tail = lhs.partition(".")
            path = f"{subjects[head]}.{tail}" if head in subjects and tail else (subjects.get(head) or lhs)
            segments = path.split(".")
            entry.update({
                "variable": lhs,
                "path": path,
                "target": ".".join(segments[:-1]) or None,
                "attribute": segments[-1],
                "operator": op,
            })
            value = _number(rhs)
            with_unit = _VALUE_WITH_UNIT.match(rhs)
            if value is None and with_unit:
                value = _number(with_unit.group(1))
                # Quoted unit symbols of the SI library (e.g. ['°']) are stored without quotes.
                entry["unit"] = with_unit.group(2).strip("'")
            if value is not None:
                entry["value"] = value
            else:
                entry["rhs"] = rhs
        req["constraints"].append(entry)


def _finalize_requirements(model: Model) -> None:
    """Drop the parser's private keys, derive the module(s) each requirement constrains
    and attach the `satisfy` links found in the parts."""
    by_key: Dict[str, Dict[str, Any]] = {}
    for req in model.requirements:
        req.pop("_depth", None)
        req.pop("_parent_ref", None)
        modules = []
        for c in req["constraints"]:
            segments = (c.get("target") or "").split(".")
            # LSP1.HabitationModule -> HabitationModule; LSP1 alone -> the whole system.
            module = segments[1] if len(segments) > 1 else (segments[0] or None)
            if module and module not in modules:
                modules.append(module)
        req["modules"] = modules
        req["satisfied_by"] = []
        req["verified_by"] = []
        req["derived_from"] = []
        req["derives"] = []
        for key in (req["id"], req["name"]):
            if key:
                by_key.setdefault(key, req)

    for link in model.satisfy_links:
        # LSP1_8::LSP1_8_1 -> LSP1_8_1 ; 'Mission Duration' -> Mission Duration
        ref = link["ref"].split("::")[-1].strip().strip("'")
        req = by_key.get(ref)
        link["requirement"] = req["id"] if req else None
        if req is not None:
            req["satisfied_by"].append({"part": link["part"], "test": link["test"]})

    # Requirement derivation: a subsystem requirement derived from a mission requirement.
    for derivation in model.derivations:
        original = by_key.get((derivation["original"] or "").split("::")[-1].strip().strip("'"))
        if original is None:
            continue
        for ref in derivation["derived"]:
            derived = by_key.get(ref.split("::")[-1].strip().strip("'"))
            if derived is None or derived is original:
                continue
            if original["id"] not in derived["derived_from"]:
                derived["derived_from"].append(original["id"])
            if derived["id"] not in original["derives"]:
                original["derives"].append(derived["id"])

    for link in model.verify_links:
        ref = link["ref"].split("::")[-1].strip().strip("'")
        req = by_key.get(ref)
        link["requirement"] = req["id"] if req else None
        if req is not None and link["case"] not in req["verified_by"]:
            req["verified_by"].append(link["case"])


#------------------------------------------------------------------------------------
# Helpers
def _normalize_multiline_attributes(text: str) -> str:
    lines = text.splitlines()
    new_lines = []
    buffer = ""

    for line in lines:
        stripped = line.strip()

        if buffer:
            buffer += " " + stripped
            if ";" in stripped:
                new_lines.append(buffer)
                buffer = ""
        else:
            if stripped.startswith("attribute") and not stripped.endswith(";"):
                buffer = stripped
            else:
                new_lines.append(line)

    if buffer:
        new_lines.append(buffer)

    return "\n".join(new_lines)


def _normalize_multiline_interfaces(text: str) -> str:
    lines = text.splitlines()
    new_lines = []
    buffer = ""

    for line in lines:
        stripped = _strip_comment(line).strip()

        if buffer:
            buffer += " " + stripped
            if ";" in stripped:
                new_lines.append(buffer)
                buffer = ""
            continue

        if stripped.startswith("interface ") and "{" not in stripped and ";" not in stripped:
            buffer = stripped
            continue

        new_lines.append(line)

    if buffer:
        new_lines.append(buffer)

    return "\n".join(new_lines)


def _strip_comment(line: str) -> str:
    """
    Remove // comments from a line.
    """
    return line.split("//", 1)[0].rstrip()


def _infer_interface_flow(interface_type: str) -> Optional[str]:
    """Infer a resource name from a SysML interface definition name.

    Existing models use names such as ``LOXMovement`` and ``PowerMovement``.
    Generic scenarios follow the same convention with names such as
    ``WaterMovement`` or ``CargoFlow``. Keeping the resource in the interface
    type avoids an ISRU-only lookup table in the parser.
    """
    token = str(interface_type or "").split("::")[-1].strip()
    if not token:
        return None

    for suffix in ("Movement", "Transfer", "Interface", "Flow"):
        if token.lower().endswith(suffix.lower()) and len(token) > len(suffix):
            token = token[:-len(suffix)]
            break

    known = {
        "power": "Power",
        "lox": "LOX",
        "regolith": "Regolith",
        "com": "Com",
        "communication": "Com",
        "communications": "Com",
    }
    return known.get(token.lower(), token[:1].upper() + token[1:])


def _print_model_un(model: Model):
    '''
    Debugging-printing def of the model when parsed from SysML to python. PRINT UN-EVALUATED MODELS
    '''
    def print_part(part, level=0):
        prefix = "  " * level

        print(f"{prefix}📦 Part: {part.name}")

        # attributes
        if part.attributes_raw:
            print(f"{prefix}  🔹 Attributes:")
            for k, v in part.attributes_raw.items():
                print(f"{prefix}    - {k} = {v}")

        # ports
        if getattr(part, "ports", None) and part.ports:
            print(f"{prefix}  🔌 Ports:")
            for pname, pinfo in part.ports.items():
                print(f"{prefix}    - {pname} (dir={pinfo['direction']})")

        # metadata
        if getattr(part, "metadata", None) and part.metadata:
            print(f"{prefix}  🏷 Metadata:")
            for k, v in part.metadata.items():
                print(f"{prefix}    - {k}: {v}")

        # children
        for child in part.children.values():
            print_part(child, level + 1)

    print("\n================= PARSED MODEL (EXPRESSIONS NOT EVALUATED)=================")
    print(f"Package: {model.package_name}\n")

    for part in model.parts.values():
        print_part(part)

    # interfaces
    if getattr(model, "interfaces", None) and model.interfaces:
        print("\n🔗 Interfaces (Connections):")
        for iface in model.interfaces:
            print(f"  - {iface['name']}: {iface['from']} → {iface['to']}")

    print("================================================\n")
