from dataclasses import dataclass, field

ROLES = ('user', 'admin')
VISIBILITIES = ('private', 'team', 'public')  # private < team < public (anyone, no sign-in)
TEAM_ROLES = ('owner', 'admin', 'member', 'viewer')  # exactly one owner per team; viewer reads the team's sigils, never writes


@dataclass(frozen=True)
class User:
    name: str
    role: str = 'user'
    disabled: bool = False


@dataclass(frozen=True)
class SigilMeta:
    """Ownership and sharing of one sigil. Sigils without a row get ``SigilMeta.unmanaged``."""

    name: str
    owner: str | None = None
    visibility: str = 'private'
    team_ids: frozenset[int] = frozenset()  # with visibility 'team': the one team whose members can edit
    hidden: bool = False  # not listed for anyone but owner/admin; still reachable by name if otherwise viewable
    link_token: str | None = None  # anyone holding the link may view (read only)
    owner_team: int | None = None  # team-owned: owner_team is the team, team_ids is empty, visibility private or public; owner stays the creator

    @classmethod
    def unmanaged(cls, name: str) -> 'SigilMeta':
        return cls(name)  # private: only admins until someone shares it


@dataclass(frozen=True)
class Principal:
    """Who is asking. ``role`` is 'admin', 'user' or 'anonymous'."""

    name: str | None = None
    role: str = 'anonymous'
    team_ids: frozenset[int] = frozenset()
    link_tokens: frozenset[str] = frozenset()
    session: str | None = None  # ref of the session cookie that signed the request in (None: basic auth, token, anonymous)
    team_roles: dict[int, str] = field(default_factory=dict)  # team id -> team role; keys match team_ids

    @property
    def is_admin(self) -> bool:
        return self.role == 'admin'

    @property
    def is_signed_in(self) -> bool:
        return self.name is not None


LOCAL = Principal('local', 'admin')  # authentication switched off: single trusted user
