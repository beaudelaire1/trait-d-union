"""Resource cards only advertise files that can actually be downloaded."""
from __future__ import annotations

import pytest
from django.urls import reverse


@pytest.fixture
def resources_dir(tmp_path, settings):
    settings.BASE_DIR = tmp_path
    folder = tmp_path / 'media' / 'resources'
    folder.mkdir(parents=True)
    return folder


@pytest.mark.django_db
def test_no_card_nor_download_link_when_files_are_missing(client, resources_dir):
    content = client.get(reverse('resources:list')).content.decode()

    assert 'Checklist projet web' not in content
    assert 'Modèle de cahier des charges' not in content
    assert reverse('resources:download', args=['checklist']) not in content
    assert reverse('simulateur:hub') in content


@pytest.mark.django_db
def test_card_appears_once_its_file_exists(client, resources_dir):
    (resources_dir / 'checklist-projet-web-premium.pdf').write_bytes(b'%PDF-1.4 test')

    content = client.get(reverse('resources:list')).content.decode()

    assert 'Checklist projet web' in content
    assert reverse('resources:download', args=['checklist']) in content
    assert 'Modèle de cahier des charges' not in content


@pytest.mark.django_db
def test_download_serves_existing_file_and_404s_otherwise(client, resources_dir):
    (resources_dir / 'checklist-projet-web-premium.pdf').write_bytes(b'%PDF-1.4 test')

    ok = client.get(reverse('resources:download', args=['checklist']))
    assert ok.status_code == 200
    assert ok['Content-Type'] == 'application/pdf'
    assert b''.join(ok.streaming_content) == b'%PDF-1.4 test'
    ok.close()

    assert client.get(reverse('resources:download', args=['cahier-des-charges'])).status_code == 404
    assert client.get(reverse('resources:download', args=['inconnu'])).status_code == 404
