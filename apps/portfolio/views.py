"""View definitions for the portfolio app."""
from __future__ import annotations

from django.db.models import QuerySet
from django.views.generic import ListView, DetailView

from core.staff_access import is_verified_staff

from .models import Project, ProjectType

# Libellés des filtres publics ; les valeurs viennent du modèle.
LIBELLES_FILTRES = {
    ProjectType.SITE: 'Sites vitrine',
    ProjectType.COMMERCE: 'E-commerce',
    ProjectType.OUTILS: 'Plateformes/ERP',
}


class ProjectListView(ListView):
    """List of projects with optional filtering by type."""

    model = Project
    template_name: str = 'portfolio/project_list.html'
    context_object_name: str = 'projects'

    def get_queryset(self) -> QuerySet[Project]:
        queryset = Project.objects.filter(is_published=True).defer('objective', 'solution', 'strategy', 'result')
        type_actif = self.get_type_actif()
        if type_actif:
            queryset = queryset.filter(project_type=type_actif)
        return queryset

    def get_type_actif(self) -> str:
        """Type demandé dans l'adresse, ou '' s'il n'existe pas dans le modèle."""
        project_type = self.request.GET.get('type')
        return project_type if project_type in ProjectType.values else ''

    def get_filtres(self) -> list[dict[str, str]]:
        """Catégories ayant un projet publié ; aucune s'il n'y a rien à trier."""
        presents = set(
            Project.objects.filter(is_published=True)
            .order_by().values_list('project_type', flat=True).distinct()
        )
        if len(presents) < 2:
            return []
        return [
            {'type': valeur, 'libelle': LIBELLES_FILTRES.get(valeur, libelle)}
            for valeur, libelle in ProjectType.choices
            if valeur in presents
        ]

    def get_template_names(self) -> list[str]:
        # Only return partial for HTMX filter requests (when there's a target)
        # Full page navigation should return the complete template
        if self.request.headers.get('HX-Request') and self.request.headers.get('HX-Target') == 'project-list':
            return ['portfolio/_project_list_partial.html']
        return [self.template_name]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['filtres'] = self.get_filtres()
        context['type_actif'] = self.get_type_actif()
        context['breadcrumbs_list'] = [
            {'name': 'Accueil', 'url': '/'},
            {'name': 'Portfolio', 'url': '/portfolio/'},
        ]
        return context


class ProjectDetailView(DetailView):
    """Detail page of a single project."""

    model = Project
    template_name: str = 'portfolio/project_detail.html'

    def get_queryset(self) -> QuerySet[Project]:
        queryset = super().get_queryset().prefetch_related('strategy_phases', 'images')
        # Un brouillon n'est visible qu'en aperçu, par le staff vérifié par OTP.
        if not is_verified_staff(self.request.user):
            queryset = queryset.filter(is_published=True)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        project = self.object
        context['breadcrumbs_list'] = [
            {'name': 'Accueil', 'url': '/'},
            {'name': 'Portfolio', 'url': '/portfolio/'},
            {'name': project.title, 'url': project.get_absolute_url()},
        ]
        return context