"""Price snapshots. Live runs need a dated, sourced snapshot; FIXTURE prices are offline-only."""
import hashlib
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path


class PricingError(Exception):
    pass


def load_prices(path, live=False):
    raw = Path(path).read_bytes()
    try:
        doc = json.loads(raw)
    except ValueError:
        raise PricingError(f'prices: {Path(path).name} is not valid JSON') from None
    models = doc.get('models') if isinstance(doc, dict) else None
    if not isinstance(models, dict) or not models:
        raise PricingError('prices: no models listed')
    prices = {}
    for model, entry in models.items():
        try:
            pin, pout = Decimal(entry['input_per_million']), Decimal(entry['output_per_million'])
        except (KeyError, TypeError, InvalidOperation):
            raise PricingError(f'prices: invalid entry for {model}') from None
        if not (pin.is_finite() and pout.is_finite()) or pin < 0 or pout < 0:
            raise PricingError(f'prices: invalid entry for {model}')
        prices[model] = (pin, pout)
    label = doc.get('label', '')
    if live:
        if not isinstance(label, str) or label.upper().startswith('FIXTURE'):
            raise PricingError('prices: FIXTURE prices cannot be used for a live run')
        for field in ('source', 'retrieved', 'region'):
            if not doc.get(field):
                raise PricingError(f'prices: a live snapshot needs "{field}"')
    return {'label': label, 'sha256': hashlib.sha256(raw).hexdigest(), 'models': prices,
            'region': doc.get('region'), 'retrieved': doc.get('retrieved'), 'source': doc.get('source')}
