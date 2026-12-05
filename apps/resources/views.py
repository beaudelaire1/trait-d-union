"""View definitions for downloadable resources."""
from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.views.generic import TemplateView, View

# 🛡️ SECURITY: only these whitelisted files are ever served.
ALLOWED_FILES = {
    'checklist': 'checklist-projet-web-premium.pdf',
    'cahier-des-charges': 'modele-cahier-des-charges.pdf',
}


def resource_path(key: str) -> Path | None:
    """Return the file behind a whitelisted resource, or None if it is absent.

    The resolved path must stay inside the resources directory, which rules out
    path traversal even if the whitelist were edited carelessly.
    """
    name = ALLOWED_FILES.get(key)
    if not name:
        return None
    resources_dir = (settings.BASE_DIR / 'media' / 'resources').resolve()
    path = (resources_dir / name).resolve()
    if not path.is_relative_to(resources_dir) or not path.is_file():
        return None
    return path


class ResourcesView(TemplateView):
    template_name: str = 'resources/index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['breadcrumbs_list'] = [
            {'name': 'Accueil', 'url': '/'},
            {'name': 'Ressources', 'url': '/resources/'},
        ]
        # A resource card is only shown when its file can actually be served:
        # a download button that ends on a 404 is worse than no button.
        context['available_resources'] = {
            key for key in ALLOWED_FILES if resource_path(key) is not None
        }
        return context


class DownloadView(View):
    """Serve the PDF files listed in ALLOWED_FILES."""

    ALLOWED_FILES = ALLOWED_FILES

    def get(self, request: HttpRequest, filename: str) -> HttpResponse:
        path = resource_path(filename)
        if path is None:
            raise Http404
        response = FileResponse(open(path, 'rb'), as_attachment=True, filename=path.name)
        response['Content-Type'] = 'application/pdf'
        return response
