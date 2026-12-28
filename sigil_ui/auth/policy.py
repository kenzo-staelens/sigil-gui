"""Who may do what with a sigil. Pure functions, no storage."""

import hmac

from .models import Principal, SigilMeta


def writes_in(who: Principal, team_id: int) -> bool:
    """A member of the team who is not a read-only viewer there (viewers beat site admins inside their team)."""
    return team_id in who.team_ids and who.team_roles.get(team_id) != 'viewer'


def can_manage(who: Principal, meta: SigilMeta) -> bool:
    """Change sharing, delete, rename ownership."""
    if meta.owner_team is None:
        return who.is_admin or (who.is_signed_in and who.name == meta.owner)
    role = who.team_roles.get(meta.owner_team)  # team-owned: a viewer manages nothing, even as site admin
    if role == 'viewer':
        return False
    if who.is_admin:
        return True
    if not who.is_signed_in:
        return False
    return role in ('owner', 'admin') or (role is not None and who.name == meta.owner)  # creator while still a member


def _reads_via_team(who: Principal, meta: SigilMeta) -> bool:
    """Any team membership that lets the actor view: team-owned by a team they are in, or legacy team-level shared."""
    return meta.owner_team in who.team_ids or (meta.visibility == 'team' and bool(meta.team_ids & who.team_ids))


def can_edit(who: Principal, meta: SigilMeta) -> bool:
    if can_manage(who, meta):
        return True
    if meta.owner_team is not None:  # any team member but a viewer may edit a team-owned sigil
        return writes_in(who, meta.owner_team)
    return meta.visibility == 'team' and any(writes_in(who, t) for t in meta.team_ids)


def _has_link(who: Principal, meta: SigilMeta) -> bool:
    return bool(meta.link_token) and any(hmac.compare_digest(t, meta.link_token) for t in who.link_tokens)


def can_view(who: Principal, meta: SigilMeta) -> bool:
    return (
        can_edit(who, meta)
        or _reads_via_team(who, meta)
        or meta.visibility == 'public'
        or _has_link(who, meta)
    )


def is_listed(who: Principal, meta: SigilMeta) -> bool:
    """Shown in lists, graph and the registry index. Link-only access is never listed."""
    if meta.hidden:
        return can_manage(who, meta)
    return can_view(who, meta) and not _link_only(who, meta)


def _link_only(who: Principal, meta: SigilMeta) -> bool:
    return not (can_manage(who, meta) or _reads_via_team(who, meta) or meta.visibility == 'public')


def can_manage_team(who: Principal, roles: dict[str, str]) -> bool:
    """Change a team's members. ``roles`` maps member name -> team role."""
    role = roles.get(who.name or '')
    return role in ('owner', 'admin') if role else who.is_admin  # a member's team role wins over site admin


def is_team_owner(who: Principal, roles: dict[str, str]) -> bool:
    """Promote/demote team admins, transfer ownership, delete the team."""
    role = roles.get(who.name or '')
    return role == 'owner' if role else who.is_admin


# Collections. ``owner`` is the collection's owner dict: {'type': 'user', 'id': name} or {'type': 'team', 'id': team_id}.
# ``roles`` maps team member name -> team role (only used for team collections).

def can_view_collection(who: Principal, owner: dict) -> bool:
    if owner['type'] == 'user':
        return who.is_admin or who.name == owner['id']
    return who.is_admin or owner['id'] in who.team_ids


def can_manage_collection(who: Principal, owner: dict, roles: dict[str, str]) -> bool:
    """Create, rename, move, describe and delete."""
    if owner['type'] == 'user':
        return who.is_admin or who.name == owner['id']
    return can_manage_team(who, roles)


def can_use_collection(who: Principal, owner: dict, roles: dict[str, str], sigil: SigilMeta | None = None) -> bool:
    """Put a sigil into the collection. ``sigil`` None asks the collection-level question only (for listings)."""
    if owner['type'] == 'user':
        return can_manage_collection(who, owner, roles) and (sigil is None or can_manage(who, sigil))
    if can_manage_team(who, roles):
        return True
    return (who.name or '') in roles and who.team_roles.get(owner['id']) != 'viewer' and (sigil is None or can_manage(who, sigil))


def can_unassign_sigil(who: Principal, owner: dict, roles: dict[str, str], sigil: SigilMeta) -> bool:
    """Take a sigil out of a collection: whoever manages the sigil, or whoever manages the collection."""
    return can_manage(who, sigil) or can_manage_collection(who, owner, roles)
