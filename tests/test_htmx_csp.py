"""HTMX ne doit pas injecter de <style> : la CSP le bloque à chaque page."""

import json
import re

import pytest


@pytest.mark.django_db
def test_htmx_n_injecte_pas_de_style(client):
    page = client.get("/contact/").content.decode()

    assert "htmx.org@" in page
    config = re.search(r"<meta name=\"htmx-config\" content='([^']+)'>", page)
    assert config is not None
    assert json.loads(config.group(1))["includeIndicatorStyles"] is False
