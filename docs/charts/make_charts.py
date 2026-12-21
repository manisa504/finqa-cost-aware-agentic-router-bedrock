"""Static SVG charts for the README and the project site, computed from committed run files (stdlib only).

    python docs/charts/make_charts.py [--out docs/charts]

Every number is read through src/agentroute/dashboard_data.py; nothing is typed in. Colours follow a validated
categorical palette in fixed order (Micro, Lite, Pro, router); grey marks references that are not models.
"""
import argparse
import html
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.agentroute import dashboard_data as dd  # noqa: E402

MICRO, LITE, PRO = 'us.amazon.nova-micro-v1:0', 'us.amazon.nova-lite-v1:0', 'us.amazon.nova-pro-v1:0'
COLOR = {'Nova Micro': '#257de0', 'Nova Lite': '#f47230', 'Nova Pro': '#00b894', 'Router': '#f2a600',
         'reference': '#9c9c9c', 'none': '#d9d9d9'}
INK, INK2, GRID, SURFACE = '#191919', '#666666', '#e8e8e8', '#ffffff'
FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"


def _t(x, y, text, size=13, color=INK, anchor='start', weight=400):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{html.escape(text)}</text>')


def _ticks(vmax, n=4):
    """Round axis: (top, step) with step in {1, 2, 2.5, 5} x 10^k."""
    import math
    raw = vmax / n
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    return step * math.ceil(vmax / step - 1e-9), step


def _hbar(x, y, w, h, color, tip, r=4):
    """Horizontal bar anchored at x, rounded only at the data end."""
    if w <= 0:
        return ''
    r = min(r, w, h / 2)
    d = f'M{x:.1f},{y:.1f} h{w - r:.1f} a{r},{r} 0 0 1 {r},{r} v{h - 2 * r:.1f} a{r},{r} 0 0 1 -{r},{r} h-{w - r:.1f} z'
    return f'<path d="{d}" fill="{color}"><title>{html.escape(tip)}</title></path>'


def _svg(width, height, title, subtitle, body, source):
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
            f'font-family="{FONT}" role="img" aria-label="{html.escape(title)}">'
            f'<rect width="{width}" height="{height}" fill="{SURFACE}"/>'
            + _t(24, 34, title, 18, INK, weight=600) + _t(24, 56, subtitle, 13, INK2))
    return head + ''.join(body) + _t(24, height - 14, source, 11, INK2) + '</svg>\n'


def bar_chart(title, subtitle, rows, fmt, source, max_value=None, label_w=190, width=760, tick_fmt=None):
    """rows: (label, value, colour key, tooltip). One measure, one axis starting at zero."""
    top, row_h, bar_h = 84, 40, 22
    height = top + row_h * len(rows) + 46
    plot_w = width - label_w - 110
    vmax, step = _ticks(max_value or max(v for _, v, _, _ in rows))
    body = []
    for k in range(int(round(vmax / step)) + 1):
        gx = label_w + plot_w * k * step / vmax
        body.append(f'<line x1="{gx:.1f}" y1="{top - 8}" x2="{gx:.1f}" y2="{top + row_h * len(rows) - 10}" '
                    f'stroke="{GRID}" stroke-width="1"/>')
        body.append(_t(gx, top + row_h * len(rows) + 6, (tick_fmt or fmt)(k * step), 11, INK2, 'middle'))
    for i, (label, value, key, tip) in enumerate(rows):
        y = top + i * row_h
        body.append(_t(label_w - 12, y + bar_h / 2 + 5, label, 13, INK, 'end'))
        w = plot_w * value / vmax
        body.append(_hbar(label_w, y, w, bar_h, COLOR[key], tip))
        body.append(_t(label_w + w + 8, y + bar_h / 2 + 5, fmt(value), 13, INK, weight=600))
    return _svg(width, height, title, subtitle, body, source)


def stacked_bar(title, subtitle, parts, total_label, source, width=760):
    """parts: (label, n, colour key). One bar, 2px surface gaps, direct labels under each segment."""
    x0, y0, h, plot_w = 24, 92, 40, width - 48
    total = sum(n for _, n, _ in parts)
    body, x = [], x0
    for label, n, key in parts:
        w = plot_w * n / total
        if w > 0:
            body.append(f'<rect x="{x:.1f}" y="{y0}" width="{max(w - 2, 1):.1f}" height="{h}" fill="{COLOR[key]}" rx="2">'
                        f'<title>{html.escape(f"{label}: {n} of {total}")}</title></rect>')
        x += w
    x, nxt, ly = x0, x0, y0 + h + 22
    for label, n, key in parts:
        w = plot_w * n / total
        lx, x = max(x, nxt), x + w
        if n == 0:
            continue
        nxt = lx + max(len(label), 9) * 7.5 + 24
        body.append(f'<rect x="{lx:.1f}" y="{ly - 10}" width="10" height="10" fill="{COLOR[key]}" rx="2"/>')
        body.append(_t(lx + 14, ly, f'{n} ({n / total:.0%})', 13, INK, weight=600))
        body.append(_t(lx + 14, ly + 15, label, 12, INK2))
    body.append(_t(width - 24, y0 - 10, total_label, 12, INK2, 'end'))
    return _svg(width, y0 + h + 22 + 15 + 46, title, subtitle, body, source)


def histogram(title, subtitle, values, bin_ms, marks, source, width=760):
    top, plot_h, left = 100, 200, 56
    plot_w = width - left - 30
    bins = Counter(int(v // bin_ms) for v in values)
    hi = max(bins) + 1
    cmax, step = _ticks(max(bins.values()))
    bw = plot_w / hi
    body = []
    for k in range(int(round(cmax / step)) + 1):
        gy = top + plot_h - plot_h * k * step / cmax
        body.append(f'<line x1="{left}" y1="{gy:.1f}" x2="{left + plot_w}" y2="{gy:.1f}" stroke="{GRID}"/>')
        body.append(_t(left - 8, gy + 4, f'{k * step:.0f}', 11, INK2, 'end'))
    for b in range(hi):
        n = bins.get(b, 0)
        if n:
            hgt = plot_h * n / cmax
            body.append(f'<rect x="{left + b * bw + 1:.1f}" y="{top + plot_h - hgt:.1f}" width="{bw - 2:.1f}" '
                        f'height="{hgt:.1f}" fill="{COLOR["Nova Pro"]}" rx="2"><title>{b * bin_ms}-{(b + 1) * bin_ms} ms: '
                        f'{n} requests</title></rect>')
    for s in range(0, hi * bin_ms + 1, 1000):
        body.append(_t(left + plot_w * s / (hi * bin_ms), top + plot_h + 18, f'{s / 1000:.0f} s', 11, INK2, 'middle'))
    for label, v in marks:
        mx = left + plot_w * v / (hi * bin_ms)
        body.append(f'<line x1="{mx:.1f}" y1="{top - 14}" x2="{mx:.1f}" y2="{top + plot_h}" stroke="{INK}" '
                    'stroke-width="1.5" stroke-dasharray="4 3"/>')
        body.append(_t(mx, top - 20, label, 12, INK, 'middle', weight=600))
    body.append(_t(left, top + plot_h + 36, 'end-to-end latency per live request (250 ms bins); y = requests', 11, INK2))
    return _svg(width, top + plot_h + 70, title, subtitle, body, source)


def build(root=ROOT):
    d = dd.load_all(root)
    tasks, gates, live = d['tasks']['value'], d['gates']['value'], d['live']['value']
    held = {r['model']: r for r in dd.model_summary(tasks) if r['split'] == 'heldout'}
    replay = gates['secondary']['replay_policy']
    ceiling = dd.savings_ceiling(tasks)
    src = 'Source: committed run files (runs/06), held-out set; estimated cost at list price.'
    charts = {}

    by = defaultdict(dict)
    for r in tasks:
        if r['split'] == 'heldout':
            by[r['task_id']][r['model']] = r
    who = Counter('micro' if v[MICRO]['correct'] else 'lite' if v[LITE]['correct'] else 'pro' if v[PRO]['correct']
                  else 'none' for v in by.values())
    charts['01-cheapest-correct-model'] = stacked_bar(
        'Most questions do not need the premium model',
        'Cheapest Nova model that answered each held-out question correctly',
        [('Nova Micro', who['micro'], 'Nova Micro'), ('Nova Lite', who['lite'], 'Nova Lite'),
         ('only Nova Pro', who['pro'], 'Nova Pro'), ('no model', who['none'], 'none')],
        f'{len(by)} held-out questions', 'Source: committed run files (runs/06-heldout-matrix), graded by grader 02.2.')

    per_k = lambda v: float(v) * 1000  # noqa: E731 - USD per 1,000 correct answers
    tip = lambda name, v: f'{name}: ${v:.3f} per 1,000 correct answers'  # noqa: E731
    rows = [(n, per_k(held[m]['cost_per_correct']), n, tip(n, per_k(held[m]['cost_per_correct'])))
            for n, m in (('Nova Micro', MICRO), ('Nova Lite', LITE), ('Nova Pro', PRO))]
    rows.append(('Router (frozen)', per_k(replay['cost_per_correct']), 'Router',
                 tip('Router', per_k(replay['cost_per_correct']))))
    best = per_k(held[PRO]['cost_per_correct']) * (1 - ceiling['reduction'])
    rows.append(('Hindsight best routing', best, 'reference', tip('Hindsight best', best)))
    charts['02-cost-per-correct'] = bar_chart(
        'Cost per correct answer', 'Estimated USD per 1,000 correct answers, held-out set (lower is better)',
        rows, lambda v: f'${v:.2f}', src)

    acc = [(n, held[m]['accuracy'], n, f'{n}: {held[m]["accuracy"]:.1%}')
           for n, m in (('Nova Micro', MICRO), ('Nova Lite', LITE), ('Nova Pro', PRO))]
    acc.append(('Router (frozen)', replay['accuracy'], 'Router', f'Router: {replay["accuracy"]:.1%}'))
    charts['03-accuracy'] = bar_chart('Accuracy', 'Share of held-out questions answered correctly (higher is better)',
                                      acc, lambda v: f'{v:.0%}', 'Source: committed run files (runs/06), held-out set; '
                                      'router accuracy replayed on identical responses.', max_value=1.0)

    charts['04-savings-ceiling'] = bar_chart(
        'Savings: ceiling versus captured', 'Reduction in cost per correct answer versus always using Nova Pro',
        [('Hindsight ceiling', ceiling['reduction'], 'reference', f'Ceiling: {ceiling["reduction"]:.1%}'),
         ('Captured by the router', gates['G1']['reduction'], 'Router', f'Captured: {gates["G1"]["reduction"]:.1%}')],
        lambda v: f'{v:.1%}', 'Source: runs/06; the ceiling routes each question to its cheapest correct model in '
        'hindsight (descriptive only).', max_value=1.0, tick_fmt=lambda v: f'{v:.0%}')

    fm = live['final_models']
    charts['05-live-routing'] = stacked_bar(
        'Where the live router sent requests', 'Final model per live held-out request (measured)',
        [('Nova Micro', fm.get(MICRO, 0), 'Nova Micro'), ('Nova Lite', fm.get(LITE, 0), 'Nova Lite'),
         ('Nova Pro', fm.get(PRO, 0), 'Nova Pro')], f'{live["n"]} live requests',
        'Source: runs/06-heldout-live (measured).')

    lat = [r['latency_ms_measured'] for r in live['rows'] if r['latency_ms_measured']]
    charts['06-live-latency'] = histogram(
        'Live latency has two groups', f'{live["latency_over_2s"]} of {live["n"]} requests took over '
        f'{live["slow_ms"] / 1000:.0f} s; the slow group sits {live["slow_gap_ms"] / 1000:.1f} s above the rest',
        lat, 250, [(f'p50 {live["latency_p50_ms"]:.0f} ms', live['latency_p50_ms']),
                   (f'p95 {live["latency_p95_ms"]:.0f} ms', live['latency_p95_ms'])],
        'Source: runs/06-heldout-live (measured end to end).')
    return charts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', type=Path, default=Path(__file__).resolve().parent)
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, svg in build().items():
        (args.out / f'{name}.svg').write_text(svg, encoding='utf-8')
    print('wrote', len(build()), 'charts to', args.out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
