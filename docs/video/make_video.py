"""Build the one-minute AgentRoute explainer video from committed results (Google Chrome, ffmpeg).

    python docs/video/make_video.py            # writes docs/media/agentroute-explainer.mp4 and a poster PNG

Narration uses ElevenLabs text-to-speech when ELEVENLABS_API_KEY is set (a paid call, about 1,000 characters),
otherwise the macOS `say` voice. The key is read from the environment and never printed.

Every number in the narration and on the slides is computed from committed run files through dashboard_data.
"""
import html
import json
import os
import urllib.request
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.agentroute import dashboard_data as dd  # noqa: E402

CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
FFMPEG = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
VOICE, RATE, PAD = 'Samantha', 200, 0.45
EL_VOICE, EL_MODEL = 'XrExE9yKIg1WjnnlVkGX', 'eleven_multilingual_v2'  # ElevenLabs: Matilda
REPO = 'github.com/manisa504/finqa-cost-aware-agentic-router-bedrock'
SITE = 'manisa504.github.io/finqa-cost-aware-agentic-router-bedrock'
OUT = ROOT / 'docs' / 'media'
PRO, LITE = 'us.amazon.nova-pro-v1:0', 'us.amazon.nova-lite-v1:0'


def facts():
    d = dd.load_all(ROOT)
    held = {r['model']: r for r in dd.model_summary(d['tasks']['value']) if r['split'] == 'heldout'}
    g = d['gates']['value']
    c = dd.savings_ceiling(d['tasks']['value'])
    return {'ratio': float(held[PRO]['cost_per_correct']) / float(held[LITE]['cost_per_correct']),
            'heldout': len({r['task_id'] for r in d['tasks']['value'] if r['split'] == 'heldout'}),
            'cheaper': c['cheaper_model_correct'], 'ceiling': c['reduction'], 'captured': g['G1']['reduction'],
            'diff_pp': abs(g['G2']['difference']) * 100}


def scenes(f):
    a = 'docs/architecture/'
    ch = 'docs/charts/'
    return [
        ('AgentRoute', 'A cost-aware agentic router for financial QA on Amazon Bedrock', a + '01-system-overview.png',
         'AgentRoute. A cost-aware agentic router for financial question answering, built end to end on Amazon Bedrock.'),
        ('The problem', f'Nova Pro costs {f["ratio"]:.0f}× more per correct answer than Nova Lite',
         ch + '01-cheapest-correct-model.svg',
         f'Premium models cost about {f["ratio"]:.0f} times more per correct answer. Yet on {f["heldout"]} held-out '
         f'questions, a cheaper Nova model got {f["cheaper"]} right.'),
        ('How it decides', 'Pre-call features → calibrated predictors → policy → model → validator',
         a + '03-routing-decision.png',
         "Before any call, calibrated predictors estimate each model's chance of success. A policy picks the cheapest "
         'model likely to be right, within budget and deadline. A validator checks the answer.'),
        ('Serverless on AWS', 'IAM-authenticated async API · Lambda · Step Functions · DynamoDB budget ledger',
         a + '02-serverless-request-path.png',
         'On AWS it runs serverless: an authenticated API, Lambda, Step Functions, and a DynamoDB budget ledger '
         'that blocks overspending.'),
        ('Built with rigor', 'Leakage-safe data · frozen grader · sealed test set · tested deploy and teardown',
         a + '06-deploy-verify-teardown.png',
         'The data pipeline is leakage-safe, the grader is frozen, and the test set stayed sealed until the router '
         'was frozen.'),
        ('Quality held', f'The router matched Nova Pro accuracy within {f["diff_pp"]:.2f} points',
         ch + '03-accuracy.svg',
         f"Result: the router matched Nova Pro's accuracy, within {f['diff_pp']:.2f} points."),
        ('The key finding', f'{f["ceiling"]:.0%} savings ceiling · {f["captured"]:.1%} captured · '
         'difficulty prediction is the lever', ch + '04-savings-ceiling.svg',
         f'Perfect routing could have cut cost by {f["ceiling"] * 100:.0f} percent. The router captured '
         f'{f["captured"] * 100:.1f}. The lever is better difficulty prediction before the call.'),
        ("What's next", 'Wider price tiers (Nova · Claude · Fable) · stronger pre-call features', None,
         'Next: wider price tiers like Claude and Fable, and stronger pre-call features. Code, diagrams and results '
         'are on GitHub.'),
    ]


SLIDE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{{margin:0;width:1920px;height:1080px;overflow:hidden;background:#F7F8FA;
font-family:system-ui,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#191919}}
.top{{position:absolute;left:96px;top:72px;right:96px}}
.kicker{{font-size:26px;letter-spacing:.12em;text-transform:uppercase;color:#E7157B;font-weight:600}}
h1{{font-size:{h1}px;margin:12px 0 10px;font-weight:700;color:#232F3E;line-height:1.05}}
.sub{{font-size:34px;color:#545B64;line-height:1.3;max-width:1650px}}
.fig{{position:absolute;left:96px;right:96px;top:{fig_top}px;bottom:170px;display:flex;align-items:center;
justify-content:center;background:#fff;border-radius:16px;box-shadow:0 2px 14px rgba(35,47,62,.10)}}
.fig img{{width:96%;height:92%;object-fit:contain}}
.end{{position:absolute;left:96px;right:96px;top:330px;bottom:170px;display:flex;flex-direction:column;
justify-content:center;gap:28px;font-size:44px;color:#232F3E}}
.end b{{color:#E7157B;font-size:30px;letter-spacing:.08em;text-transform:uppercase;display:block;margin-bottom:6px}}
.cap{{position:absolute;left:0;right:0;bottom:0;height:120px;background:#232F3E;color:#fff;display:flex;
align-items:center;padding:0 96px;font-size:30px;line-height:1.3}}
.bar{{position:absolute;left:0;bottom:120px;height:8px;width:{progress}%;background:#F2A600}}
.brand{{position:absolute;right:96px;top:80px;font-size:24px;color:#879196}}
</style></head><body>
<div class="top"><div class="kicker">{kicker}</div><h1>{title}</h1><div class="sub">{sub}</div></div>
<div class="brand">AgentRoute · Manisha Shah</div>
{fig}
<div class="bar"></div><div class="cap">{cap}</div>
</body></html>"""


def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def speak(text, stem):
    """Write narration audio for text; return the file path."""
    key = os.environ.get('ELEVENLABS_API_KEY', '').strip()
    if not key:
        out = stem.with_suffix('.aiff')
        run(['say', '-v', VOICE, '-r', str(RATE), '-o', str(out), text])
        return out
    req = urllib.request.Request(
        f'https://api.elevenlabs.io/v1/text-to-speech/{EL_VOICE}?output_format=mp3_44100_128',
        data=json.dumps({'text': text, 'model_id': EL_MODEL,
                         'voice_settings': {'stability': 0.5, 'similarity_boost': 0.75}}).encode(),
        headers={'xi-api-key': key, 'Content-Type': 'application/json', 'Accept': 'audio/mpeg'})
    out = stem.with_suffix('.mp3')
    with urllib.request.urlopen(req, timeout=120) as r:
        out.write_bytes(r.read())
    return out


def duration(path):
    out = subprocess.run([FFMPEG.replace('ffmpeg', 'ffprobe'), '-v', 'error', '-show_entries', 'format=duration',
                          '-of', 'csv=p=0', str(path)], check=True, capture_output=True, text=True).stdout
    return float(out.strip())


def main():
    f = facts()
    sc = scenes(f)
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        parts = []
        for i, (kicker, sub, fig, narration) in enumerate(sc):
            first = i == 0
            title = 'AgentRoute' if first else kicker
            page = SLIDE.format(
                h1=110 if first else 64, fig_top=340 if first else 300, progress=100 * (i + 1) / len(sc),
                kicker='Portfolio project · Amazon Bedrock' if first else f'{i + 1:02d} / {len(sc):02d}',
                title=html.escape(title), sub=html.escape(sub),
                fig=(f'<div class="fig"><img src="file://{ROOT / fig}"></div>' if fig else
                     f'<div class="end"><div><b>Code and results</b>{REPO}</div><div><b>Project site</b>{SITE}</div></div>'),
                cap=html.escape(narration))
            (tmp / f's{i}.html').write_text(page, encoding='utf-8')
            png = tmp / f's{i}.png'
            run([CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--allow-file-access-from-files',
                 '--force-device-scale-factor=1', '--window-size=1920,1080', f'--screenshot={png}',
                 f'file://{tmp / f"s{i}.html"}'])
            aiff = speak(narration, tmp / f's{i}')
            dur = duration(aiff) + PAD
            clip = tmp / f'c{i}.mp4'
            run([FFMPEG, '-y', '-loop', '1', '-i', str(png), '-i', str(aiff), '-t', f'{dur:.2f}',
                 '-vf', f'fade=t=in:st=0:d=0.25,fade=t=out:st={dur - 0.25:.2f}:d=0.25,format=yuv420p',
                 '-af', f'apad,afade=t=out:st={dur - 0.2:.2f}:d=0.2', '-r', '30', '-c:v', 'libx264', '-tune',
                 'stillimage', '-crf', '28', '-c:a', 'aac', '-b:a', '96k', '-ar', '44100', '-ac', '1', str(clip)])
            parts.append(clip)
            if first:
                shutil.copy(png, OUT / 'explainer-poster.png')
        (tmp / 'list.txt').write_text(''.join(f"file '{p}'\n" for p in parts))
        out = OUT / 'agentroute-explainer.mp4'
        run([FFMPEG, '-y', '-f', 'concat', '-safe', '0', '-i', str(tmp / 'list.txt'), '-c', 'copy',
             '-movflags', '+faststart', str(out)])
    print(f'wrote {out.relative_to(ROOT)} ({duration(out):.1f} s, {out.stat().st_size / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
