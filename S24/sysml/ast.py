from dataclasses import dataclass, field
from typing import Dict, Optional, Any, List


@dataclass
class PartNode:
    name: str
    attributes_raw: Dict[str, str] = field(default_factory=dict)
    attributes_val: Dict[str, Any] = field(default_factory=dict)
    children: Dict[str, "PartNode"] = field(default_factory=dict)

    ports: Dict[str, Dict[str, Any]] = field(default_factory=dict)   
    metadata: Dict[str, Any] = field(default_factory=dict)           


@dataclass
class Model:
    package_name: Optional[str] = None
    parts: Dict[str, PartNode] = field(default_factory=dict)

    interfaces: List[Dict[str, str]] = field(default_factory=list)

    # Requirements read from the *Requirements packages (see parser._parse_requirement_line),
    # in file order; each one is a dict (id, name, package, level, parent, children, text, ...).
    requirements: List[Dict[str, Any]] = field(default_factory=list)
    # `satisfy requirement <test> :> <ref>;` lines found inside parts: {"part", "test", "ref"}.
    satisfy_links: List[Dict[str, Any]] = field(default_factory=list)
    # `verify <ref> {` lines found inside `verification <case> { ... }`: {"case", "ref"}.
    verify_links: List[Dict[str, Any]] = field(default_factory=list)
    # #derivation connection { end #original ::> X; end #derive ::> Y; } (RequirementDerivation library)
    derivations: List[Dict[str, Any]] = field(default_factory=list)