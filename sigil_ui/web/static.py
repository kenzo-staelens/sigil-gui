import mimetypes
from pathlib import Path

from sigil_ui.errors import not_found

from .http import Response


def serve_static(static_dir: Path, url_path: str) -> Response:
    relative = url_path.lstrip('/') or 'index.html'
    target = (static_dir / relative).resolve()
    if not target.is_relative_to(static_dir.resolve()) or not target.is_file():
        raise not_found(url_path)
    content_type = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
    return Response(
        200,
        target.read_bytes(),
        content_type,
        {'Cache-Control': 'no-cache'},  # always revalidate; the UI has no build step
    )
