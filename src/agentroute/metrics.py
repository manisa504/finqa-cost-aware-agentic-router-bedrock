"""Probability metrics for success predictors: Brier, log loss, ROC AUC, ECE, reliability bins and an SVG plot."""
import math
from html import escape

BINS = 10
_EPS = 1e-15


def brier(p, y):
    return sum((pi - yi) ** 2 for pi, yi in zip(p, y)) / len(p)


def log_loss(p, y):
    total = 0.0
    for pi, yi in zip(p, y):
        pi = min(max(pi, _EPS), 1 - _EPS)
        total -= math.log(pi) if yi else math.log(1 - pi)
    return total / len(p)


def auc(p, y):
    """Mann-Whitney AUC with average ranks for ties; None if only one class is present."""
    pos = sum(1 for yi in y if yi)
    neg = len(y) - pos
    if not pos or not neg:
        return None
    order = sorted(range(len(p)), key=lambda i: p[i])
    ranks = [0.0] * len(p)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and p[order[j + 1]] == p[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    rank_pos = sum(r for r, yi in zip(ranks, y) if yi)
    return (rank_pos - pos * (pos + 1) / 2) / (pos * neg)


def _bin(pi):
    return min(int(pi * BINS), BINS - 1)


def reliability(p, y):
    bins = [{'lo': b / BINS, 'hi': (b + 1) / BINS, 'n': 0, 'mean_p': None, 'observed': None} for b in range(BINS)]
    sums = [[0.0, 0] for _ in range(BINS)]
    for pi, yi in zip(p, y):
        b = _bin(pi)
        bins[b]['n'] += 1
        sums[b][0] += pi
        sums[b][1] += int(bool(yi))
    for b, (sp, sy) in zip(bins, sums):
        if b['n']:
            b['mean_p'] = sp / b['n']
            b['observed'] = sy / b['n']
    return bins


def ece(p, y):
    return sum(b['n'] * abs(b['mean_p'] - b['observed']) for b in reliability(p, y) if b['n']) / len(p)


def reliability_svg(bins, title, size=320):
    """A small reliability diagram: diagonal, observed rate per bin (dot area ~ n). Stdlib only."""
    pad = 40
    span = size - 2 * pad

    def xy(px, py):
        return pad + px * span, size - pad - py * span

    total = sum(b['n'] for b in bins) or 1
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">',
             f'<rect width="{size}" height="{size}" fill="white"/>',
             f'<text x="{size / 2}" y="18" text-anchor="middle" font-family="sans-serif" font-size="12">'
             f'{escape(title)}</text>',
             f'<rect x="{pad}" y="{pad}" width="{span}" height="{span}" fill="none" stroke="#999"/>']
    x0, y0 = xy(0, 0)
    x1, y1 = xy(1, 1)
    parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x1}" y2="{y1}" stroke="#bbb" stroke-dasharray="4 3"/>')
    for t in (0, 0.5, 1):
        tx, ty = xy(t, 0)
        parts.append(f'<text x="{tx}" y="{ty + 14}" text-anchor="middle" font-family="sans-serif" font-size="10">{t}</text>')
        lx, ly = xy(0, t)
        parts.append(f'<text x="{lx - 6}" y="{ly + 3}" text-anchor="end" font-family="sans-serif" font-size="10">{t}</text>')
    parts.append(f'<text x="{size / 2}" y="{size - 8}" text-anchor="middle" font-family="sans-serif" font-size="10">'
                 'predicted P(correct)</text>')
    parts.append(f'<text x="12" y="{size / 2}" font-family="sans-serif" font-size="10" '
                 f'transform="rotate(-90 12 {size / 2})" text-anchor="middle">observed rate</text>')
    for b in bins:
        if b['n']:
            cx, cy = xy(b['mean_p'], b['observed'])
            r = 2 + 10 * math.sqrt(b['n'] / total)
            parts.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="#2a6fdb" fill-opacity="0.7"/>')
    parts.append('</svg>')
    return '\n'.join(parts) + '\n'
