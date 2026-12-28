"""The label catalogue of a sigil: /api/sigils/{name}/labels. Changing it needs the right to edit the sigil."""

from urllib.parse import unquote

from sigil_ui.auth import policy
from sigil_ui.auth.issue_store import default_label_color
from sigil_ui.auth.models import Principal, SigilMeta
from sigil_ui.errors import conflict, not_found
from sigil_ui.web.handlers.issue_validation import SigilScoped, _colour, _description, _label_text
from sigil_ui.web.http import Request, Response, json_response
from sigil_ui.web.params import json_object


class LabelHandlers(SigilScoped):
    def _param(self, request: Request) -> str:
        return _label_text(unquote(request.params['label']))

    def _table(self, name: str, who: Principal, meta: SigilMeta) -> list[dict]:
        """Every label of the sigil (catalogue entries and labels used on issues), sorted by name.

        ``can_edit``: whether the viewer may write labels (the rule the write routes check).
        """
        can_edit = who.is_signed_in and policy.can_edit(who, meta)
        catalog = self.store.label_catalog(name)
        usage = self.store.label_usage(name)
        rows = []
        for key in sorted(set(catalog) | set(usage)):
            stored, used = catalog.get(key), usage.get(key)
            label = stored['name'] if stored else used['name']
            colour = stored['color'] if stored and stored['color'] else default_label_color(label)
            rows.append({'name': label, 'color': colour,
                         'description': stored['description'] if stored else '',
                         'count_open': used['open'] if used else 0, 'can_edit': can_edit})
        return rows

    def _entry(self, name: str, label: str, who: Principal, meta: SigilMeta) -> dict | None:
        return next((row for row in self._table(name, who, meta) if row['name'].lower() == label.lower()), None)

    def _writable(self, request: Request) -> tuple[str, SigilMeta]:
        name, _meta = self._sigil(request)
        self.access.require_signed_in(request.principal)
        return name, self.access.editable(request.principal, name)

    def list_labels(self, request: Request) -> Response:
        name, meta = self._sigil(request)
        return json_response(self._table(name, request.principal, meta))

    def put_label(self, request: Request) -> Response:
        name, meta = self._writable(request)
        label = self._param(request)
        body = json_object(request)
        stored = self.store.label_catalog(name).get(label.lower())
        color = stored['color'] if stored else None
        description = stored['description'] if stored else ''
        if 'color' in body:
            color = _colour(body['color'])
        if 'description' in body:
            description = _description(body['description'])
        self.store.put_label(name, label, color, description)
        return json_response(self._entry(name, label, request.principal, meta))

    def rename_label(self, request: Request) -> Response:
        name, meta = self._writable(request)
        current = self._entry(name, self._param(request), request.principal, meta)
        if current is None:
            raise not_found('label')
        new = _label_text(json_object(request).get('name'))
        clash = self._entry(name, new, request.principal, meta)
        if clash and clash['name'].lower() != current['name'].lower():
            raise conflict(f'label {clash["name"]!r} already exists')
        self.store.rename_label(name, current['name'], new)
        return json_response(self._entry(name, new, request.principal, meta))

    def delete_label(self, request: Request) -> Response:
        name, meta = self._writable(request)
        current = self._entry(name, self._param(request), request.principal, meta)
        if current is None:
            raise not_found('label')
        self.store.delete_label(name, current['name'])
        return json_response({'ok': True})

    def routes(self) -> list:
        base = '/api/sigils/{name}/labels'
        return [
            ('GET', base, self.list_labels),
            ('PUT', base + '/{label}', self.put_label),
            ('PATCH', base + '/{label}', self.rename_label),
            ('DELETE', base + '/{label}', self.delete_label),
        ]
