def dependency_names(manifest: dict) -> list[str]:
    """``depends`` entries are either plain names or ``{name, datasource}``."""
    names = []
    for item in manifest.get('depends') or []:
        name = item.get('name') if isinstance(item, dict) else item
        if isinstance(name, str):
            names.append(name)
    return names


def rename_dependency(manifest: dict, old: str, new: str) -> bool:
    """Point ``depends`` entries at a renamed sigil; True if anything changed."""
    changed = False
    depends = manifest.get('depends') or []
    for i, item in enumerate(depends):
        if item == old:
            depends[i] = new
        elif isinstance(item, dict) and item.get('name') == old:
            item['name'] = new
        else:
            continue
        changed = True
    return changed


def rename_inherit(definition: dict, old: str, new: str) -> bool:
    """Same for a command's ``inherit`` list; True if anything changed."""
    inherit = definition.get('inherit')
    if not isinstance(inherit, list) or old not in inherit:
        return False
    definition['inherit'] = [new if name == old else name for name in inherit]
    return True
