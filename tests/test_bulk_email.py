"""Envoi groupé : historique, reprise et absence de doublons."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from django.urls import reverse
from django_q.exceptions import TimeoutException

from apps.leads import tasks
from apps.leads.email_models import BulkEmailRecipient, EmailComposition, EmailTemplate
from apps.leads.models import EmailSubscriber, NewsletterCampaign

pytestmark = pytest.mark.django_db

SEND = 'core.services.email_backends.BrevoEmailService.send_email'
EMAILS = ['a@exemple.test', 'b@exemple.test', 'c@exemple.test']
Status = BulkEmailRecipient.Status


@pytest.fixture
def staff(django_user_model):
    return django_user_model.objects.create_user('equipe', password='x', is_staff=True)


@pytest.fixture
def composition(staff):
    composition = EmailComposition.objects.create(
        to_emails=', '.join(EMAILS), subject='Bonjour', body_html='<p>x</p>',
        is_draft=False, created_by=staff,
    )
    BulkEmailRecipient.objects.bulk_create(
        BulkEmailRecipient(composition=composition, email=email) for email in EMAILS
    )
    return composition


@pytest.fixture
def sent():
    """Adresses contactées ; remplace Brevo, aucun email réel."""
    addresses = []

    def fake(self, to_email, **kwargs):
        addresses.append(to_email)
        return {'success': True}

    with patch(SEND, fake):
        yield addresses


def run(composition):
    return tasks.send_bulk_emails_task(composition.pk, '<p>x</p>', 0)


def statuses(composition):
    return dict(composition.bulk_recipients.values_list('email', 'status'))


def test_each_recipient_gets_one_email_and_history_is_written(composition, sent):
    result = run(composition)

    assert sent == EMAILS
    assert result == {'total': 3, 'success': 3, 'failed': 0, 'pending': 0}
    composition.refresh_from_db()
    assert composition.sent_at is not None


def test_replayed_task_sends_nothing_twice(composition, sent):
    run(composition)
    run(composition)
    assert sent == EMAILS


def test_crash_during_a_send_resumes_with_the_next_recipient(composition):
    calls = []

    def crash_on_second(self, to_email, **kwargs):
        calls.append(to_email)
        if len(calls) == 2:
            raise KeyboardInterrupt  # processus tué pendant l'appel
        return {'success': True}

    with patch(SEND, crash_on_second):
        with pytest.raises(KeyboardInterrupt):
            run(composition)
        run(composition)

    assert calls == EMAILS
    assert statuses(composition)['b@exemple.test'] == Status.SENDING


def test_failure_is_recorded_and_does_not_stop_the_others(composition):
    def fail_first(self, to_email, **kwargs):
        if to_email == EMAILS[0]:
            raise RuntimeError('Brevo indisponible')
        return {'success': to_email != EMAILS[1], 'error': 'refusé'}

    with patch(SEND, fail_first):
        result = run(composition)

    assert result['success'] == 1 and result['failed'] == 2
    assert statuses(composition)[EMAILS[0]] == Status.FAILED


def test_long_sends_continue_in_a_new_task(composition, sent, monkeypatch):
    monkeypatch.setattr(tasks, 'BULK_TIME_BUDGET_SECONDS', 0)
    with patch('django_q.tasks.async_task') as async_task:
        run(composition)
        assert sent == EMAILS[:1]
        composition.refresh_from_db()
        assert composition.sent_at is None

        for _ in range(2):
            kwargs = dict(async_task.call_args.kwargs)
            kwargs.pop('task_name')
            tasks.send_bulk_emails_task(**kwargs)

    assert sent == EMAILS
    assert async_task.call_count == 2
    composition.refresh_from_db()
    assert composition.sent_at is not None


def test_timeout_hands_over_the_remaining_recipients(composition):
    with patch(SEND, side_effect=TimeoutException), patch('django_q.tasks.async_task') as async_task:
        with pytest.raises(TimeoutException):
            run(composition)
    assert async_task.call_count == 1
    assert list(statuses(composition).values()).count(Status.PENDING) == 2


@pytest.mark.parametrize('with_template', [True, False])
def test_form_records_recipients_and_queues_the_task(rf, staff, with_template):
    from django.contrib.messages.storage.fallback import FallbackStorage

    from apps.leads.email_views import BulkEmailView

    template = EmailTemplate.objects.create(name='T', category='prospection', subject='S', body_html='x')
    request = rf.post(reverse('admin_emails:bulk_email'), {
        'emails': 'a@exemple.test\nb@exemple.test, a@exemple.test; pas-une-adresse',
        'subject': 'Bonjour', 'body_html': '<p>x</p>', 'delay': '0',
        'template': template.pk if with_template else '',
    })
    request.user, request.session = staff, {}
    request._messages = FallbackStorage(request)

    with patch('django_q.tasks.async_task') as async_task:
        assert BulkEmailView.as_view()(request).status_code == 302

    composition = EmailComposition.objects.get()
    assert composition.template_used == (template if with_template else None)
    assert set(statuses(composition)) == {'a@exemple.test', 'b@exemple.test'}
    assert async_task.call_args.kwargs['composition_id'] == composition.pk


def test_newsletter_campaign_is_sent_only_once(sent):
    EmailSubscriber.objects.create(email='a@exemple.test')
    campaign = NewsletterCampaign.objects.create(subject='S', body_html='<p>x</p>')

    assert tasks.send_newsletter_campaign_task(campaign.pk)['success'] == 1
    assert 'error' in tasks.send_newsletter_campaign_task(campaign.pk)
    assert sent == ['a@exemple.test']
