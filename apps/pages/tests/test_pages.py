"""Smoke tests for all public pages.

Ensures every public URL returns HTTP 200 and renders its expected template.
These are the most critical tests — a single broken page costs SEO and conversions.
"""
import pytest
from django.urls import reverse


@pytest.mark.django_db
class TestPublicPages:
    """Every public URL should return 200."""

    PUBLIC_URLS = [
        ('pages:home', 200),
        ('pages:services', 200),
        ('pages:method', 200),
        ('pages:legal', 200),
        ('leads:contact', 200),
    ]

    @pytest.mark.parametrize('url_name,expected_status', PUBLIC_URLS)
    def test_public_page_status(self, client, url_name, expected_status):
        """Each public page must return its expected status code."""
        url = reverse(url_name)
        response = client.get(url)
        assert response.status_code == expected_status, (
            f"{url_name} returned {response.status_code} instead of {expected_status}"
        )

    def test_home_contains_h1(self, client):
        """Homepage must have an <h1> (SEO requirement)."""
        response = client.get(reverse('pages:home'))
        assert b'<h1' in response.content

    def test_home_template(self, client):
        """Homepage uses the positioned wrapper and the historical body template."""
        response = client.get(reverse('pages:home'))
        names = [t.name for t in response.templates]
        assert 'pages/home_positioned.html' in names
        assert 'pages/home.html' in names

    def test_home_contains_trust_logos_section(self, client):
        response = client.get(reverse('pages:home'))
        content = response.content
        assert b'Ils nous font confiance' in content
        assert b'Nettoyage Express' in content
        assert b'EEBC' in content

    def test_home_displays_admin_managed_trusted_logo(self, client):
        from apps.pages.models import TrustedLogo

        TrustedLogo.objects.create(
            name="Partenaire test",
            legacy_static_path="img/trusted/eebc-logo.png",
            order=30,
            is_active=True,
        )

        response = client.get(reverse('pages:home'))
        assert b'Partenaire test' in response.content

    def test_home_hides_inactive_trusted_logo(self, client):
        from apps.pages.models import TrustedLogo

        TrustedLogo.objects.create(
            name="Logo inactif",
            legacy_static_path="img/trusted/eebc-logo.png",
            is_active=False,
        )

        response = client.get(reverse('pages:home'))
        assert b'Logo inactif' not in response.content

    def test_trusted_logo_links_to_client_site_when_set(self, client):
        from apps.pages.models import TrustedLogo

        TrustedLogo.objects.create(
            name="Client avec site",
            legacy_static_path="img/trusted/eebc-logo.png",
            website_url="https://client.example.com/",
        )

        content = client.get(reverse('pages:home')).content
        assert b'href="https://client.example.com/" target="_blank" rel="noopener"' in content

    def test_services_template(self, client):
        response = client.get(reverse('pages:services'))
        assert 'pages/services_positioned.html' in [t.name for t in response.templates]

    def test_method_template(self, client):
        response = client.get(reverse('pages:method'))
        assert 'pages/method_positioned.html' in [t.name for t in response.templates]


@pytest.mark.django_db
class TestSEOEndpoints:
    """Verify SEO-critical endpoints."""

    def test_robots_txt(self, client):
        response = client.get('/robots.txt')
        assert response.status_code == 200
        assert response['Content-Type'] == 'text/plain'
        assert b'Sitemap' in response.content

    def test_sitemap_xml(self, client):
        response = client.get('/sitemap.xml')
        assert response.status_code == 200
        assert 'xml' in response['Content-Type']

    def test_healthz(self, client):
        response = client.get('/healthz/')
        assert response.status_code == 200


@pytest.mark.django_db
class TestMetaTags:
    """Verify SEO meta tags on key pages."""

    def test_home_has_title(self, client):
        response = client.get(reverse('pages:home'))
        assert b'<title>' in response.content

    def test_home_has_meta_description(self, client):
        response = client.get(reverse('pages:home'))
        assert b'meta name="description"' in response.content

    def test_home_has_canonical(self, client):
        response = client.get(reverse('pages:home'))
        assert b'rel="canonical"' in response.content

    def test_home_has_og_tags(self, client):
        response = client.get(reverse('pages:home'))
        content = response.content
        assert b'og:title' in content
        assert b'og:description' in content
        assert b'og:image' in content

    def test_contact_has_title(self, client):
        response = client.get(reverse('leads:contact'))
        assert b'<title>' in response.content
