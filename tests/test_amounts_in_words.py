"""Montants en toutes lettres sur les devis et les factures."""
from __future__ import annotations

from decimal import Decimal

import pytest

from apps.devis.models import Quote
from apps.factures.models import Invoice
from core.utils import amount_to_words_fr, num2words_fr


@pytest.mark.parametrize(('amount', 'expected'), [
    ('24.48', 'vingt-quatre euros et quarante-huit centimes'),
    ('1.01', 'un euro et un centime'),
    ('0.50', 'zéro euro et cinquante centimes'),
    ('50.00', 'cinquante euros'),
    ('1000000', "un million d'euros"),
    ('1000100', 'un million cent euros'),
    ('19.999', 'vingt euros'),
    ('-3.05', 'moins trois euros et cinq centimes'),
])
def test_amount_is_spelled_in_euros_and_centimes(amount, expected):
    assert amount_to_words_fr(Decimal(amount)) == expected


def test_decimals_are_read_as_one_number():
    assert num2words_fr(Decimal('24.48')) == 'vingt-quatre virgule quarante-huit'
    assert num2words_fr(Decimal('1.01')) == 'un virgule zéro un'


@pytest.mark.parametrize('model', [Quote, Invoice])
def test_documents_show_euros_and_centimes(model):
    document = model(total_ttc=Decimal('24.48'))

    assert document.amount_letter() == 'Vingt-Quatre Euros Et Quarante-Huit Centimes'
