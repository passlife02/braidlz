"""Build the self-contained, offline braidlz visual workbench.

The workbench is one HTML document: styles, logic, and real traces are inlined.
It opens directly from disk and never calls a network endpoint at runtime.
"""

from __future__ import annotations

import json
import zlib

from . import __version__
from .codec import compress
from .corpus import SAMPLES, make_corpus

WORKBENCH_BLOCK_SIZE = 2048
WORKBENCH_EFFORT = "balanced"


def _build_payload() -> dict:
    corpus = make_corpus()
    samples = []
    for meta in SAMPLES:
        data = corpus[meta["id"]]
        result = compress(
            data,
            block_size=WORKBENCH_BLOCK_SIZE,
            effort=WORKBENCH_EFFORT,
            trace=True,
        )
        entry = {
            "id": meta["id"],
            "label": meta["label"],
            "kicker": meta["kicker"],
            "description": meta["description"],
            "encoding": meta["encoding"],
            "text": data.decode("utf-8") if meta["encoding"] == "text" else data.hex(),
        }
        entry.update(result.to_dict(include_traces=True))
        samples.append(entry)
    return {
        "version": __version__,
        "block_size": WORKBENCH_BLOCK_SIZE,
        "effort": WORKBENCH_EFFORT,
        "samples": samples,
        "reference": {
            "zlib9": sum(len(zlib.compress(data, 9)) for data in corpus.values()),
        },
    }


def build_workbench() -> str:
    """Return a complete offline HTML document containing real compression traces."""

    payload = _build_payload()
    data_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    # Inline JSON must not be able to close its script element or break JS lines.
    data_json = (
        data_json.replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    return _TEMPLATE.replace("__BRAIDLZ_DATA__", data_json).replace(
        "__BRAIDLZ_VERSION__", __version__
    )


_TEMPLATE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<meta name="theme-color" content="#0c0d0f">
<meta name="description" content="BRAID/LZ 压织实验室：把无损压缩的每个符号、码字与余数位拆开给你看。单文件、离线、真实引擎追踪。">
<title>BRAID/LZ · 压织实验室</title>
<style>
*,*::before,*::after{box-sizing:border-box}
:root{
  --bg:#0c0d0f;--surface:#15171a;--surface-2:#1a1d21;--surface-3:#22262b;
  --text:#f3f1ea;--dim:#92989d;--faint:#646b71;
  --border:rgba(243,241,234,.13);--border-strong:rgba(243,241,234,.24);
  --accent:#d9ff66;
  --lit:#5bd7e3;--run:#ffad66;--match:#b99cff;--store:#b3b9bf;
  --huff:#5bd7e3;--rle:#ffad66;--lz:#c3adff;--raw:#92989d;
  --mono:"Cascadia Mono","Cascadia Code",Consolas,"SFMono-Regular",Menlo,monospace;
  --sans:"Segoe UI Variable Display","Segoe UI","Microsoft YaHei UI","Microsoft YaHei","PingFang SC",system-ui,sans-serif;
  --serif:"Noto Serif SC","Source Han Serif SC","Songti SC","STSong","SimSun",serif;
}
html{scroll-behavior:smooth}
body{
  margin:0;min-width:320px;color:var(--text);font-family:var(--sans);
  background:
    radial-gradient(1050px 620px at 82% -9%,rgba(217,255,102,.085),transparent 62%),
    radial-gradient(880px 600px at -8% 32%,rgba(91,215,227,.065),transparent 68%),
    var(--bg);
  -webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility;
  overflow-x:hidden;
}
body::before{
  content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;opacity:.42;
  background-image:linear-gradient(rgba(255,255,255,.026) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.026) 1px,transparent 1px);
  background-size:72px 72px;
  -webkit-mask-image:linear-gradient(to bottom,rgba(0,0,0,.9),transparent 62%);
  mask-image:linear-gradient(to bottom,rgba(0,0,0,.9),transparent 62%);
}
[hidden]{display:none!important}
button,select{font:inherit}
button{color:inherit}
button:focus-visible,a:focus-visible,select:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
a{color:inherit}
::selection{background:var(--accent);color:#101211}
.shell{width:min(1480px,100%);margin:0 auto;padding:0 40px}

/* Header */
.topbar{display:flex;align-items:center;justify-content:space-between;gap:24px;height:78px;border-bottom:1px solid rgba(243,241,234,.09)}
.brand{display:inline-flex;align-items:center;gap:12px;text-decoration:none;flex:none}
.brand-mark{width:32px;height:32px;display:grid;place-items:center;border-radius:9px;background:var(--accent);color:#10120e;box-shadow:0 0 26px rgba(217,255,102,.16)}
.brand-mark svg{width:22px;height:22px}
.brand-word{display:flex;flex-direction:column;gap:2px;line-height:1}
.brand-word b{font:700 14px/1 var(--mono);letter-spacing:.12em}
.brand-word span{font-size:10px;color:var(--dim);letter-spacing:.18em}
.nav{display:flex;align-items:center;gap:28px;margin-left:auto}
.nav a{text-decoration:none;font-size:12px;color:#b8bcbe;letter-spacing:.03em;transition:color .16s ease}
.nav a:hover{color:var(--accent)}
.nav .nav-status{display:inline-flex;align-items:center;gap:7px;color:var(--dim);font:10px var(--mono);letter-spacing:.08em;padding-left:25px;border-left:1px solid var(--border)}
.nav .nav-status i{width:5px;height:5px;border-radius:50%;background:var(--accent);box-shadow:0 0 0 3px rgba(217,255,102,.12)}
.nav .nav-github{display:inline-flex;align-items:center;gap:8px;color:var(--text);border:1px solid var(--border);border-radius:9px;padding:9px 13px;transition:border-color .16s ease,background .16s ease}
.nav .nav-github:hover{border-color:var(--border-strong);background:rgba(255,255,255,.04);color:var(--text)}
.nav .nav-github span{color:var(--accent);font-family:var(--mono);font-size:12px}

/* Hero */
.hero{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(380px,.85fr);gap:clamp(32px,5vw,82px);align-items:center;padding:52px 0 44px}
.eyebrow{display:flex;align-items:center;gap:12px;font:10px var(--mono);letter-spacing:.17em;color:var(--dim);text-transform:uppercase}
.eyebrow::before{content:"";width:28px;height:1px;background:var(--accent)}
.hero h1{margin:25px 0 0;font-size:clamp(3.5rem,7.1vw,6.45rem);font-weight:800;line-height:.99;letter-spacing:-.055em;white-space:nowrap}
.hero h1 em{font-style:normal;color:var(--accent);position:relative;display:inline-block}
.hero h1 em::after{content:"";position:absolute;left:3%;right:-1%;bottom:-.035em;height:.07em;border-radius:999px;background:linear-gradient(90deg,var(--accent),rgba(217,255,102,.08));opacity:.72}
.lede{margin:28px 0 0;max-width:33em;color:#b8bdc0;font-size:16px;line-height:1.86;letter-spacing:.01em}
.lede strong{color:var(--text);font-weight:600}

.hero-art{min-width:0}
.art-frame{position:relative;isolation:isolate;overflow:hidden;min-height:330px;border:1px solid var(--border);border-radius:24px;background:linear-gradient(145deg,rgba(29,32,36,.9),rgba(14,16,18,.94));box-shadow:0 34px 80px rgba(0,0,0,.34),inset 0 1px 0 rgba(255,255,255,.055)}
.art-frame::after{content:"";position:absolute;inset:0;border-radius:inherit;pointer-events:none;background:linear-gradient(115deg,rgba(255,255,255,.05),transparent 30%);mix-blend-mode:screen;z-index:-1}
.art-label{position:absolute;z-index:2;top:18px;left:20px;right:20px;display:flex;justify-content:space-between;gap:12px;font:9px var(--mono);letter-spacing:.15em;color:#899096;text-transform:uppercase}
.loom-art{position:absolute;inset:0;width:100%;height:100%;display:block}
.loom-art .flow{stroke-dasharray:2 10;animation:bitflow 15s linear infinite}
.loom-art .flow.slow{animation-duration:23s;animation-direction:reverse}
@keyframes bitflow{to{stroke-dashoffset:-144px}}
.art-stamp{position:absolute;z-index:2;left:21px;bottom:21px;right:21px;display:flex;align-items:flex-end;justify-content:space-between;gap:20px;pointer-events:none}
.art-stamp-main{display:flex;flex-direction:column;gap:2px;text-shadow:0 2px 18px #0c0d0f}
.art-stamp-main span{font:9px var(--mono);color:#afb5b8;letter-spacing:.12em}
.art-stamp-main strong{font:500 clamp(38px,4.1vw,57px)/1.1 var(--sans);letter-spacing:-.055em;font-variant-numeric:tabular-nums}
.art-stamp-main small{font:10px var(--mono);color:#aeb4b8;letter-spacing:.02em}
.art-stamp-main small b{color:var(--accent);font-weight:500}
.art-legend{display:flex;flex-direction:column;gap:8px;padding:12px 14px;border:1px solid rgba(255,255,255,.11);border-radius:12px;background:rgba(12,13,15,.68);-webkit-backdrop-filter:blur(9px);backdrop-filter:blur(9px);flex:none}
.art-legend span{display:flex;align-items:center;gap:7px;font:9px var(--mono);letter-spacing:.05em;color:#bbc0c2;white-space:nowrap}
.art-legend i{width:13px;height:2px;border-radius:2px;display:inline-block}

/* Metric tape */
.tape{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border-top:1px solid var(--border);border-bottom:1px solid var(--border);margin-top:4px}
.metric{position:relative;padding:20px 26px 21px}
.metric:first-child{padding-left:0}
.metric:not(:last-child)::after{content:"";position:absolute;right:0;top:23px;bottom:23px;width:1px;background:var(--border)}
.metric .m-label{display:block;color:var(--dim);font:10px var(--mono);letter-spacing:.11em;text-transform:uppercase;margin-bottom:9px}
.metric .m-value{font-size:35px;line-height:1.05;font-weight:650;letter-spacing:-.04em;font-variant-numeric:tabular-nums;white-space:nowrap}
.metric .m-unit{display:inline-block;margin-left:5px;color:var(--dim);font:11px var(--mono);letter-spacing:.02em}
.metric .m-value.accent{color:var(--accent)}
.metric .m-note{display:block;margin-top:8px;font-size:11px;color:var(--faint);letter-spacing:.01em}

/* Sections */
.section{padding-top:64px;scroll-margin-top:16px}
.section-head{display:flex;align-items:flex-end;justify-content:space-between;gap:30px;margin-bottom:24px}
.sec-title{display:flex;align-items:baseline;gap:11px;min-width:max-content}
.sec-no{font:11px var(--mono);color:var(--accent);letter-spacing:.04em}
.sec-title h2{margin:0;font-size:30px;line-height:1.1;letter-spacing:-.035em;font-weight:680}
.sec-title .en{margin-left:2px;color:var(--faint);font:10px var(--mono);letter-spacing:.14em}
.sec-aside{margin:0;max-width:490px;text-align:right;color:var(--dim);font-size:12.5px;line-height:1.75}

.specimen-tabs{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin-bottom:17px}
.spec-tab{position:relative;display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:11px;min-width:0;text-align:left;padding:12px 13px;border:1px solid var(--border);border-radius:13px;background:rgba(21,23,26,.68);cursor:pointer;transition:border-color .18s ease,background .18s ease,transform .18s ease}
.spec-tab:hover{border-color:var(--border-strong);background:rgba(255,255,255,.035);transform:translateY(-1px)}
.spec-tab[aria-selected="true"]{border-color:rgba(217,255,102,.56);background:linear-gradient(135deg,rgba(217,255,102,.13),rgba(217,255,102,.025) 70%);box-shadow:inset 0 1px 0 rgba(217,255,102,.12)}
.spec-tab .t-no{font:10px var(--mono);color:var(--faint);letter-spacing:.02em}
.spec-tab[aria-selected="true"] .t-no{color:var(--accent)}
.spec-tab .t-copy{display:flex;flex-direction:column;gap:5px;min-width:0}
.spec-tab .t-copy strong{font-size:13px;font-weight:620;letter-spacing:.01em;white-space:nowrap}
.spec-tab .t-copy small{font:8.5px var(--mono);color:var(--dim);letter-spacing:.045em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.spec-tab .t-save{font:10px var(--mono);color:var(--accent);white-space:nowrap;font-variant-numeric:tabular-nums}
.spec-tab .t-save.expand{color:var(--run)}

.brief{display:flex;align-items:flex-end;justify-content:space-between;gap:30px;padding:2px 3px 19px}
.brief-main{min-width:0}
.brief-kicker{display:flex;align-items:center;gap:8px;font:9px var(--mono);letter-spacing:.12em;color:var(--dim);margin-bottom:7px}
.brief-kicker i{width:5px;height:5px;border-radius:50%;background:var(--accent)}
.brief-title{margin:0;display:flex;align-items:baseline;gap:11px;font-size:20px;line-height:1.25;letter-spacing:-.02em;font-weight:650}
.brief-title small{font:10px var(--mono);color:var(--faint);letter-spacing:.04em;font-weight:400}
.brief-desc{margin:7px 0 0;max-width:760px;color:#aeb3b6;font-size:12.5px;line-height:1.75}
.brief-stats{display:flex;gap:25px;flex:none;padding-bottom:2px}
.brief-stat{display:flex;flex-direction:column;gap:5px}
.brief-stat span{font:9px var(--mono);color:var(--faint);letter-spacing:.08em;text-transform:uppercase}
.brief-stat b{font:500 13px var(--mono);font-variant-numeric:tabular-nums;white-space:nowrap}

/* Panels and lab layouts */
.lab-top{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(420px,.85fr);gap:16px;align-items:stretch}
.lab-bottom{display:grid;grid-template-columns:minmax(0,1.06fr) minmax(0,.94fr);gap:16px;align-items:stretch;margin-top:16px}
.panel{position:relative;min-width:0;border:1px solid var(--border);border-radius:18px;background:linear-gradient(155deg,rgba(27,30,34,.94),rgba(19,21,24,.96));box-shadow:0 20px 48px rgba(0,0,0,.17),inset 0 1px 0 rgba(255,255,255,.035);overflow:hidden}
.panel-head{display:flex;align-items:center;justify-content:space-between;gap:14px;min-height:55px;padding:13px 20px;border-bottom:1px solid var(--border);background:rgba(255,255,255,.014)}
.panel-title{display:flex;align-items:center;gap:9px;min-width:0;font-size:12.5px;font-weight:650;letter-spacing:.02em;white-space:nowrap}
.panel-title::before{content:"";width:5px;height:5px;border-radius:50%;background:var(--accent);box-shadow:0 0 0 3px rgba(217,255,102,.09)}
.panel-title small{font:9px var(--mono);color:var(--dim);letter-spacing:.09em;font-weight:400}
.panel-note{font-size:10.5px;color:var(--dim);white-space:nowrap}
.micro-mono{font:10px var(--mono);letter-spacing:.035em;font-variant-numeric:tabular-nums}

/* Trace panel */
.trace-panel{display:flex;flex-direction:column;min-height:540px}
.block-tools{display:flex;align-items:center;gap:8px;flex:none}
.block-counter{font:10px var(--mono);color:#b4b9bc;letter-spacing:.045em;margin-right:2px;white-space:nowrap}
.block-counter b{color:var(--accent);font-weight:500}
.icon-btn{display:inline-grid;place-items:center;width:29px;height:29px;padding:0;border:1px solid var(--border);border-radius:8px;background:rgba(255,255,255,.025);color:#d4d6d4;font:14px/1 var(--mono);cursor:pointer;transition:border-color .16s ease,background .16s ease,color .16s ease}
.icon-btn:hover:not(:disabled){border-color:var(--border-strong);background:rgba(255,255,255,.07);color:var(--accent)}
.icon-btn:disabled{opacity:.27;cursor:not-allowed}
.trace-legend{display:flex;align-items:center;gap:17px;min-height:37px;padding:8px 21px;border-bottom:1px solid rgba(243,241,234,.075);background:rgba(8,9,11,.16);font:9.5px var(--mono);color:#9ea4a8;letter-spacing:.035em;white-space:nowrap;overflow:hidden}
.trace-legend span{display:inline-flex;align-items:center;gap:6px}
.trace-legend i{display:inline-block;width:6px;height:6px;border-radius:2px}
.trace-legend .lit i{background:var(--lit)}.trace-legend .run i{background:var(--run)}.trace-legend .match i{background:var(--match)}.trace-legend .store i{background:var(--store)}
.trace-legend .legend-hint{margin-left:auto;color:var(--faint);letter-spacing:.02em}
.tw{flex:1;min-height:0;overflow:auto}
.trace-scroll{flex:0 0 auto;height:303px;overflow:auto;padding:21px 24px 24px;background:linear-gradient(180deg,rgba(8,9,11,.19),rgba(8,9,11,.06));scroll-behavior:auto}
.trace-text{margin:0;font:12.5px/1.92 var(--mono);letter-spacing:.015em;color:#b8bec2;white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;tab-size:4}
.trace-text.serif{font-family:var(--serif);font-size:16px;line-height:2.02;letter-spacing:.035em;color:#c9cccb}
.tok{cursor:pointer;border-radius:3px;padding:1px 0;transition:background .15s ease,color .15s ease,box-shadow .15s ease}
.tok.lit{color:#a5e8ee;background:rgba(91,215,227,.055)}
.tok.run{color:#ffc28d;background:rgba(255,173,102,.14);box-shadow:inset 0 -1px 0 rgba(255,173,102,.3)}
.tok.match{color:#d2bfff;background:rgba(185,156,255,.105);box-shadow:inset 0 -1px 0 rgba(185,156,255,.23)}
.tok.store{color:#b9bec1;background:rgba(255,255,255,.028)}
.tok:hover{filter:brightness(1.17)}
.tok.active{box-shadow:0 0 0 1px #0e1011,0 0 0 3px var(--kind);color:#101214;font-weight:600}
.tok.lit.active{background:var(--lit)}
.tok.run.active{background:var(--run)}
.tok.match.active{background:var(--match)}
.tok.store.active{background:rgba(217,255,102,.15);color:var(--text);box-shadow:inset 2px 0 0 var(--accent)}

.rail-wrap{border-top:1px solid var(--border);background:rgba(8,9,11,.14);padding:11px 0 7px}
.rail-head{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:0 21px 8px;font:9px var(--mono);letter-spacing:.09em;color:var(--dim);text-transform:uppercase}
.rail-head b{color:#bcc1c4;font-weight:500}
.rail-head .rail-count{color:var(--faint);letter-spacing:.02em;text-transform:none}
.token-rail{display:flex;gap:6px;overflow-x:auto;padding:1px 20px 8px;scroll-behavior:auto}
.tok-card{--kind:var(--store);position:relative;flex:0 0 auto;display:flex;flex-direction:column;align-items:flex-start;gap:5px;min-width:62px;max-width:154px;padding:8px 10px 7px;border:1px solid rgba(243,241,234,.115);border-radius:9px;background:rgba(255,255,255,.024);text-align:left;cursor:pointer;transition:border-color .16s ease,background .16s ease,transform .16s ease,box-shadow .16s ease}
.tok-card:hover{border-color:var(--border-strong);background:rgba(255,255,255,.052);transform:translateY(-1px)}
.tok-card.lit{--kind:var(--lit)}.tok-card.run{--kind:var(--run)}.tok-card.match{--kind:var(--match)}.tok-card.store{--kind:var(--store)}
.tok-card .tk-top{font:8.5px var(--mono);line-height:1.1;letter-spacing:.045em;color:var(--kind);opacity:.86;white-space:nowrap}
.tok-card .tk-main{font:600 11.5px/1.15 var(--mono);color:#d4d7d6;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.tok-card.lit .tk-main{color:#c4f2f5}.tok-card.run .tk-main{color:#ffd1ab}.tok-card.match .tk-main{color:#e1d4ff}.tok-card.active{border-color:var(--kind);background:color-mix(in srgb,var(--kind) 13%,#17191c);box-shadow:0 0 0 1px var(--kind),0 8px 18px rgba(0,0,0,.24)}
.tok-card.active .tk-top{opacity:1}
.tok-card.active .tk-main{color:#fff}

/* Detail panel */
.detail-panel{display:flex;flex-direction:column;min-height:540px}
.detail-body{display:flex;flex-direction:column;gap:15px;flex:1;padding:20px 22px 18px;--kind:var(--lit)}
.detail-panel[data-kind="run"] .detail-body{--kind:var(--run)}
.detail-panel[data-kind="match"] .detail-body{--kind:var(--match)}
.detail-panel[data-kind="store"] .detail-body{--kind:var(--store)}
.detail-kicker{display:flex;align-items:center;gap:8px;font:9.5px var(--mono);letter-spacing:.12em;color:var(--kind)}
.detail-kicker::before{content:"";width:19px;height:1px;background:var(--kind)}
.detail-kicker .detail-count{margin-left:auto;color:var(--faint);letter-spacing:.02em}
.detail-title{margin:8px 0 8px;font-size:27px;line-height:1.18;font-weight:680;letter-spacing:-.028em}
.detail-copy{margin:0;min-height:49px;color:#afb4b8;font-size:12.5px;line-height:1.76}
.detail-rule{height:1px;background:linear-gradient(90deg,var(--border),transparent)}
.bits-head{display:flex;justify-content:space-between;align-items:baseline;gap:12px;font:9.5px var(--mono);letter-spacing:.075em;color:var(--dim);text-transform:uppercase}
.bits-head b{color:var(--kind);font-weight:500;letter-spacing:.02em;text-transform:none}
.bit-fields{display:flex;flex-direction:column;gap:7px;min-height:82px}
.bit-field{padding:8px 11px 9px;border:1px solid color-mix(in srgb,var(--kind) 24%,var(--border));border-radius:9px;background:rgba(5,6,8,.22)}
.bf-head{display:flex;align-items:baseline;justify-content:space-between;gap:10px;margin-bottom:5px}
.bf-label{font-size:10px;color:var(--kind);letter-spacing:.02em;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bf-width{font:9px var(--mono);color:var(--dim);white-space:nowrap}
.bf-bits{display:block;font:600 14px/1.2 var(--mono);letter-spacing:.115em;color:var(--kind);white-space:nowrap;overflow-x:auto;overflow-y:hidden;padding-bottom:1px}
.bf-bits .bz{opacity:.35}
.store-field{display:flex;align-items:center;gap:12px;min-height:82px;padding:12px 13px;border:1px dashed rgba(243,241,234,.19);border-radius:10px;background:repeating-linear-gradient(135deg,rgba(255,255,255,.018) 0,rgba(255,255,255,.018) 4px,transparent 4px,transparent 10px)}
.store-byte-rail{display:flex;gap:3px;flex:none}
.store-byte-rail i{display:block;width:6px;height:24px;border-radius:2px;background:var(--store);opacity:.58}
.store-field p{margin:0;font-size:10.5px;line-height:1.65;color:#9ea4a8}
.store-field p b{display:block;color:#e5e4de;font-size:11.5px;font-weight:600;margin-bottom:2px}
.detail-meta{display:flex;flex-wrap:wrap;justify-content:space-between;gap:5px 12px;font:9.5px var(--mono);color:var(--faint);letter-spacing:.015em}
.transport{display:flex;align-items:center;flex-wrap:wrap;gap:7px;margin-top:auto;padding-top:3px}
.tbtn{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:37px;padding:0 11px;border:1px solid var(--border);border-radius:9px;background:rgba(255,255,255,.02);color:#d9dcda;font-size:11.5px;white-space:nowrap;cursor:pointer;transition:border-color .16s ease,background .16s ease,color .16s ease}
.tbtn:hover{border-color:var(--border-strong);background:rgba(255,255,255,.065);color:var(--accent)}
.tbtn.primary{min-width:90px;padding:0 15px;border-color:#f0eee7;background:#f0eee7;color:#121415;font-weight:700;letter-spacing:.025em}
.tbtn.primary:hover{border-color:var(--accent);background:var(--accent);color:#11140d}
.tbtn:disabled{opacity:.3;cursor:not-allowed;transform:none}
.speed{display:inline-flex;gap:2px;margin-left:auto;padding:3px;border:1px solid var(--border);border-radius:9px;background:rgba(6,7,8,.22)}
.speed button{min-width:31px;padding:5px 6px;border:0;border-radius:6px;background:transparent;color:var(--dim);font:9.5px var(--mono);cursor:pointer}
.speed button:hover{color:var(--text)}
.speed button[aria-pressed="true"]{background:rgba(255,255,255,.1);color:var(--text)}

/* Candidate contest */
.cand-panel{display:flex;flex-direction:column}
.winner-chip{display:inline-flex;align-items:center;gap:6px;padding:4px 8px;border:1px solid rgba(217,255,102,.24);border-radius:6px;background:rgba(217,255,102,.07);color:var(--accent);font:9px var(--mono);letter-spacing:.06em;white-space:nowrap}
.winner-chip i{width:4px;height:4px;border-radius:50%;background:currentColor}
.cand-body{display:flex;flex-direction:column;gap:1px;flex:1;padding:12px 20px 10px}
.cand{--kind:var(--raw);position:relative;display:grid;grid-template-columns:47px minmax(0,1fr) auto;align-items:center;gap:10px;padding:10px 10px 10px 12px;border-radius:10px}
.cand.STORE{--kind:var(--raw)}.cand.HUFF{--kind:var(--huff)}.cand.RLE{--kind:var(--rle)}.cand.LZ{--kind:var(--lz)}
.cand + .cand{margin-top:3px}
.cand.winner{background:linear-gradient(90deg,color-mix(in srgb,var(--kind) 11%,transparent),transparent 72%);box-shadow:inset 2px 0 0 var(--kind)}
.cand-key{font:700 11px var(--mono);color:var(--kind);letter-spacing:.03em}
.cand-main{min-width:0}
.cand-name{display:flex;align-items:baseline;gap:7px;font-size:12px;font-weight:620;letter-spacing:.01em;white-space:nowrap}
.cand-name small{font-size:10px;color:var(--dim);font-weight:400;overflow:hidden;text-overflow:ellipsis}
.cand-bar{height:5px;margin-top:8px;border-radius:999px;background:rgba(255,255,255,.065);overflow:hidden}
.cand-fill{display:block;height:100%;width:0;border-radius:inherit;background:linear-gradient(90deg,color-mix(in srgb,var(--kind) 55%,transparent),var(--kind));opacity:.58;transition:width .48s cubic-bezier(.2,.8,.2,1)}
.cand.winner .cand-fill{opacity:1}
.cand-score{text-align:right;white-space:nowrap;font:500 12.5px var(--mono);font-variant-numeric:tabular-nums}
.cand-score small{display:block;margin-top:5px;color:var(--faint);font:9px var(--mono);letter-spacing:.015em}
.cand.winner .cand-score small{color:var(--accent)}
.cand-foot{display:flex;justify-content:space-between;gap:12px;padding:11px 20px 13px;border-top:1px solid var(--border);color:var(--dim);font:9.5px var(--mono);letter-spacing:.015em}
.cand-foot b{color:#c7cbcd;font-weight:500}

/* Codebook */
.codebook-panel{display:flex;flex-direction:column}
.codebook-body{display:flex;flex-direction:column;flex:1;min-height:0;padding:7px 20px 14px}
.codebook-table{width:100%;border-collapse:collapse;table-layout:fixed}
.codebook-table th{padding:8px 7px;border-bottom:1px solid var(--border);color:var(--dim);font:9px var(--mono);font-weight:400;letter-spacing:.075em;text-transform:uppercase;text-align:left}
.codebook-table th:nth-child(1){width:44%}.codebook-table th:nth-child(2){width:15%;text-align:right}.codebook-table th:nth-child(3){width:30%;padding-left:11px}.codebook-table th:nth-child(4){width:11%;text-align:right}
.codebook-table td{padding:6px 7px;border-bottom:1px solid rgba(243,241,234,.06);font-size:11.5px;vertical-align:middle}
.codebook-table tr:last-child td{border-bottom:0}
.codebook-table tr td{transition:background .18s ease}
.codebook-table tr.hit td{background:rgba(217,255,102,.07)}
.codebook-table tr.hit td:first-child{border-radius:7px 0 0 7px}
.codebook-table tr.hit td:last-child{border-radius:0 7px 7px 0}
.codebook-table tr.hit .code-glyph{background:rgba(217,255,102,.15);color:var(--accent);box-shadow:inset 0 0 0 1px rgba(217,255,102,.24)}
.sym-cell{display:flex;align-items:center;gap:8px;min-width:0}
.code-glyph{display:inline-flex;align-items:center;justify-content:center;flex:none;min-width:31px;max-width:68px;height:24px;padding:0 6px;border-radius:6px;background:rgba(255,255,255,.055);color:#e2e5e1;font:600 10px var(--mono);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.code-name{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#b3b8bc;font-size:10.5px}
.codebook-table .freq{text-align:right;color:#c6cacb;font:10.5px var(--mono);font-variant-numeric:tabular-nums}
.codebook-table .code{text-align:left;color:var(--accent);font:10.5px var(--mono);letter-spacing:.065em;white-space:nowrap;padding-left:11px}
.codebook-table .length{text-align:right;color:var(--dim);font:10px var(--mono);font-variant-numeric:tabular-nums}
.codebook-foot{margin-top:auto;padding:10px 0 0;color:var(--faint);font:9.5px var(--mono);letter-spacing:.015em;line-height:1.6}
.codebook-empty{display:flex;flex-direction:column;align-items:flex-start;gap:15px;padding:27px 5px 26px;max-width:440px}
.store-rail{display:flex;align-items:flex-end;gap:4px;height:35px}
.store-rail i{display:block;width:7px;border-radius:2px;background:var(--store);opacity:.5}
.codebook-empty h3{margin:0;font-size:19px;font-weight:640;letter-spacing:-.02em}
.codebook-empty p{margin:-6px 0 0;color:#a6acb0;font-size:12px;line-height:1.8}
.codebook-empty .empty-foot{font:9.5px var(--mono);color:var(--faint);letter-spacing:.02em}

/* Ledger: follows the sortable data-table interaction recipe. */
.ledger-section{margin-top:16px}
.ledger-panel{
  --ui-text:var(--text);--ui-dim:var(--dim);--ui-bg:var(--bg);--ui-surface:#16191c;--ui-border:rgba(243,241,234,.12);--ui-brand:var(--accent);
  --ui-success:var(--accent);--ui-warn:var(--run);--ui-danger:var(--huff);--ui-info:var(--lit);--ui-neutral:var(--store);
  display:flex;flex-direction:column;max-height:min(465px,calc(100vh - 44px));margin-top:0;
}
.ledger-panel .panel-head{padding-top:12px;padding-bottom:12px}
.ledger-tools{display:flex;align-items:center;gap:15px;min-width:0}
.ledger-tools .panel-note{color:var(--ui-dim)}
.mobile-sort{display:none;align-items:center;gap:7px;color:var(--ui-dim);font:10px var(--mono)}
.mobile-sort select{height:31px;max-width:144px;padding:0 25px 0 9px;border:1px solid var(--ui-border);border-radius:8px;background:#202429;color:var(--ui-text);font:10px var(--mono)}
.mobile-sort button{height:31px;padding:0 9px;border:1px solid var(--ui-border);border-radius:8px;background:rgba(255,255,255,.035);color:var(--ui-text);font:10px var(--mono);cursor:pointer}
.ledger-panel .tw{background:var(--ui-surface)}
.ledger-table{width:100%;border-collapse:separate;border-spacing:0}
.ledger-table th,.ledger-table td{padding:9px 13px;text-align:left;font-size:12.5px;white-space:nowrap;line-height:1.25}
.ledger-table thead th{font-size:11px;font-weight:500;color:var(--ui-dim);background:var(--ui-surface);border-bottom:1px solid var(--ui-border);position:sticky;top:0;z-index:3;padding-top:10px;padding-bottom:10px}
.ledger-table tbody td{border-bottom:1px solid color-mix(in srgb,var(--ui-border) 55%,transparent);background:var(--ui-surface);font-variant-numeric:tabular-nums}
.ledger-table tbody tr:last-child td{border-bottom:0}
.ledger-table th:first-child,.ledger-table td:first-child{position:sticky;left:0;z-index:2;box-shadow:1px 0 0 var(--ui-border)}
.ledger-table th:first-child{z-index:4}
.ledger-table tbody tr{cursor:pointer;transition:background .16s ease}
.ledger-table tbody tr:hover td,.ledger-table tbody tr:hover td:first-child{background:color-mix(in srgb,var(--ui-brand) 8%,var(--ui-surface))}
.ledger-table tbody tr.current td{background:color-mix(in srgb,var(--ui-brand) 5%,var(--ui-surface))}
.ledger-table tbody tr.current:hover td{background:color-mix(in srgb,var(--ui-brand) 9%,var(--ui-surface))}
.ledger-table tbody tr.current td:first-child{box-shadow:inset 3px 0 0 var(--ui-brand),1px 0 0 var(--ui-border);color:var(--ui-brand);font-weight:650}
.ledger-table .srt{display:inline-flex;align-items:center;gap:5px;padding:1px 2px;margin:-1px -2px;border:0;border-radius:6px;background:none;font:inherit;color:inherit;cursor:pointer;transition:transform .1s ease}
.ledger-table .srt:hover{color:var(--ui-text)}
.ledger-table .srt.pressing{transform:scale(.94)}
.ledger-table th[aria-sort="ascending"] .srt,.ledger-table th[aria-sort="descending"] .srt{color:var(--ui-text);font-weight:600}
.ledger-table .arw{width:0;height:0;border-left:3.5px solid transparent;border-right:3.5px solid transparent;border-bottom:5px solid currentColor;opacity:.4;transition:transform .2s ease,opacity .2s ease}
.ledger-table th[aria-sort="ascending"] .arw{opacity:1}
.ledger-table th[aria-sort="descending"] .arw{transform:rotate(180deg);opacity:1}
.ledger-table td.num,.ledger-table th.num{text-align:right;font-variant-numeric:tabular-nums}
.ledger-table .saved-pos{color:var(--ui-brand)}
.ledger-table .saved-neg{color:var(--ui-warn)}
.ledger-table .block-id{display:inline-flex;align-items:baseline;gap:5px;font:11px var(--mono);letter-spacing:.02em}
.ledger-table .block-id small{color:var(--ui-dim);font:9px var(--mono);font-weight:400}
.badge{display:inline-flex;align-items:center;gap:5px;font-size:11px;line-height:1;padding:4px 8px 4px 7px;border-radius:999px;background:var(--ui-surface);border:1px solid transparent;font-family:var(--mono);font-weight:500}
.badge::before{content:"";width:5px;height:5px;border-radius:50%;background:currentColor}
.badge.lz{color:var(--ui-success);background:color-mix(in srgb,var(--ui-success) 13%,var(--ui-surface))}
.badge.huff{color:var(--ui-info);background:color-mix(in srgb,var(--ui-info) 13%,var(--ui-surface))}
.badge.rle{color:var(--ui-warn);background:color-mix(in srgb,var(--ui-warn) 13%,var(--ui-surface))}
.badge.store{color:var(--ui-text);background:color-mix(in srgb,var(--ui-neutral) 16%,var(--ui-surface))}
.ledger-cards{display:none}
.ledger-foot{display:flex;justify-content:space-between;gap:20px;padding:11px 20px 13px;border-top:1px solid var(--border);color:var(--faint);font:9.5px var(--mono);letter-spacing:.02em;line-height:1.6}
.ledger-foot b{color:#b8bdc0;font-weight:500}

/* Chevron/scrollbars: thin, arrowless, only WebKit pseudos on Chromium. */
.tw::-webkit-scrollbar,.trace-scroll::-webkit-scrollbar,.token-rail::-webkit-scrollbar,.specimen-tabs::-webkit-scrollbar{width:10px;height:10px}
.tw::-webkit-scrollbar-button,.trace-scroll::-webkit-scrollbar-button,.token-rail::-webkit-scrollbar-button,.specimen-tabs::-webkit-scrollbar-button{display:none;width:0;height:0}
.tw::-webkit-scrollbar-track,.trace-scroll::-webkit-scrollbar-track,.token-rail::-webkit-scrollbar-track,.specimen-tabs::-webkit-scrollbar-track{background:transparent;margin:5px}
.tw::-webkit-scrollbar-thumb,.trace-scroll::-webkit-scrollbar-thumb,.token-rail::-webkit-scrollbar-thumb,.specimen-tabs::-webkit-scrollbar-thumb{background:color-mix(in srgb,var(--ui-text,#f3f1ea) 30%,transparent);border:3px solid transparent;border-right-width:4px;background-clip:padding-box;border-radius:999px}
.tw::-webkit-scrollbar-thumb:hover,.trace-scroll::-webkit-scrollbar-thumb:hover,.token-rail::-webkit-scrollbar-thumb:hover,.specimen-tabs::-webkit-scrollbar-thumb:hover{background:color-mix(in srgb,var(--ui-text,#f3f1ea) 50%,transparent);background-clip:padding-box}
.tw::-webkit-scrollbar-corner,.trace-scroll::-webkit-scrollbar-corner,.token-rail::-webkit-scrollbar-corner,.specimen-tabs::-webkit-scrollbar-corner{background:transparent}
@supports not selector(::-webkit-scrollbar){
  .tw,.trace-scroll,.token-rail,.specimen-tabs{scrollbar-width:thin;scrollbar-color:var(--dim) transparent}
}

/* Notes and footer */
.notes-grid{display:grid;grid-template-columns:1.13fr .95fr .92fr;border-top:1px solid var(--border);border-bottom:1px solid var(--border)}
.note{padding:24px 28px 27px;min-width:0}
.note:first-child{padding-left:0}
.note:not(:last-child){border-right:1px solid var(--border)}
.note-no{display:block;font:10px var(--mono);color:var(--accent);letter-spacing:.08em;margin-bottom:13px}
.note h3{margin:0 0 11px;font-size:18px;line-height:1.5;font-weight:640;letter-spacing:-.018em}
.note p{margin:0;color:#a7adb0;font-size:12.5px;line-height:1.86}
.note code{font:11px var(--mono);color:#d8dcd9;background:rgba(255,255,255,.055);border-radius:4px;padding:1px 4px}
.method-list{display:flex;flex-direction:column;gap:9px;margin:2px 0 0;padding:0;list-style:none}
.method-list li{display:grid;grid-template-columns:45px minmax(0,1fr);gap:8px;align-items:baseline;color:#a7adb0;font-size:11.5px;line-height:1.72}
.method-list code{font:10px var(--mono);color:var(--kind);background:transparent;padding:0;font-weight:600;letter-spacing:.02em}
.method-list .m-store{--kind:var(--raw)}.method-list .m-huff{--kind:var(--huff)}.method-list .m-rle{--kind:var(--rle)}.method-list .m-lz{--kind:var(--lz)}
.measure-note{display:grid;grid-template-columns:minmax(0,.92fr) minmax(0,1.12fr);gap:45px;align-items:center;margin-top:20px;padding:25px 28px;border:1px solid rgba(255,173,102,.23);border-radius:17px;background:linear-gradient(135deg,rgba(255,173,102,.073),rgba(255,255,255,.018));}
.measure-note .kicker{display:block;margin-bottom:9px;font:9px var(--mono);letter-spacing:.11em;color:#ffb77e;text-transform:uppercase}
.measure-note h3{margin:0;font-size:27px;line-height:1.25;letter-spacing:-.035em;font-weight:680}
.measure-note p{margin:0;color:#b4b9bc;font-size:12.5px;line-height:1.9}
.measure-note strong{color:#f3f1ea;font-weight:600}
.credits{display:flex;justify-content:space-between;gap:26px;padding:23px 0 0;color:var(--faint);font:10px/1.8 var(--mono);letter-spacing:.015em}
.credits p{margin:0;max-width:760px}
.credits a{color:#aeb4b7;text-decoration:none;border-bottom:1px solid rgba(174,180,183,.27);transition:color .16s ease,border-color .16s ease}
.credits a:hover{color:var(--accent);border-color:var(--accent)}
.credits .build{text-align:right;white-space:nowrap}
.footer{display:flex;justify-content:space-between;align-items:center;gap:24px;margin-top:46px;padding:24px 0 38px;border-top:1px solid var(--border);color:var(--dim);font-size:11px;line-height:1.7}
.footer .f-brand{display:flex;align-items:center;gap:9px;color:#c5c9c8;font:10px var(--mono);letter-spacing:.08em}
.footer .f-brand i{display:block;width:5px;height:5px;border-radius:50%;background:var(--accent)}
.footer .f-motto{text-align:right;color:var(--faint)}

/* Responsive */
@media (max-width:1080px){
  .shell{padding:0 28px}
  .hero{grid-template-columns:minmax(0,1.1fr) minmax(340px,.9fr);gap:34px}
  .art-stamp-main strong{font-size:43px}
  .lab-top,.lab-bottom{grid-template-columns:minmax(0,1fr)}
  .detail-panel{min-height:0}
  .trace-panel{min-height:0}
  .specimen-tabs{display:flex;overflow-x:auto;padding-bottom:4px;margin-left:-2px;margin-right:-2px}
  .spec-tab{flex:1 0 190px}
  .notes-grid{grid-template-columns:1fr 1fr}
  .note:nth-child(2){border-right:0}
  .note:nth-child(3){grid-column:1 / -1;border-top:1px solid var(--border);padding-left:0}
  .notes-grid .note:first-child{padding-right:26px}
  .notes-grid .note:nth-child(2){padding-right:0}
}
@media (max-width:860px){
  .nav .nav-status,.nav a:not(.nav-github){display:none}
  .hero{grid-template-columns:1fr;padding-top:39px;padding-bottom:32px}
  .hero h1{font-size:clamp(3.65rem,12vw,6.1rem)}
  .lede{max-width:36em}
  .hero-art{max-width:640px}
  .art-frame{min-height:280px}
  .section{padding-top:48px}
  .section-head{align-items:flex-start;flex-direction:column;gap:9px}
  .sec-aside{text-align:left;max-width:620px}
  .brief{align-items:flex-start;flex-direction:column;gap:15px}
  .brief-stats{gap:26px}
  .mobile-sort{display:flex}
  .ledger-panel .panel-note{display:none}
  .ledger-table{display:none}
  .ledger-cards{display:flex;flex-direction:column;gap:8px;padding:12px 14px 15px}
  .ledger-card{display:flex;flex-direction:column;gap:9px;width:100%;padding:12px 13px;border:1px solid var(--ui-border);border-radius:11px;background:rgba(255,255,255,.022);text-align:left;cursor:pointer;transition:border-color .16s ease,background .16s ease}
  .ledger-card:hover{border-color:rgba(243,241,234,.26);background:rgba(255,255,255,.04)}
  .ledger-card.current{border-color:color-mix(in srgb,var(--ui-brand) 45%,transparent);background:color-mix(in srgb,var(--ui-brand) 6%,transparent);box-shadow:inset 3px 0 0 var(--ui-brand)}
  .lc-top{display:flex;align-items:center;gap:9px}
  .lc-no{font:600 11px var(--mono);letter-spacing:.03em;color:var(--ui-brand)}
  .lc-ratio{margin-left:auto;font:10px var(--mono);color:var(--ui-dim);font-variant-numeric:tabular-nums}
  .lc-flow{display:flex;align-items:baseline;flex-wrap:wrap;gap:5px 10px;font-size:11px;color:var(--ui-dim)}
  .lc-flow b{font:500 13px var(--mono);color:var(--ui-text);font-variant-numeric:tabular-nums;margin-right:3px}
  .lc-flow .arrow{color:var(--faint);font-family:var(--mono);font-size:11px}
  .lc-flow .lc-saved{margin-left:auto;color:var(--ui-brand);font:10px var(--mono);white-space:nowrap}
  .lc-flow .lc-saved.neg{color:var(--ui-warn)}
  .lc-sub{display:flex;justify-content:space-between;gap:12px;color:var(--faint);font:9.5px var(--mono);letter-spacing:.01em}
  .measure-note{grid-template-columns:1fr;gap:16px}
  .credits{flex-direction:column;gap:11px}
  .credits .build{text-align:left}
  .footer{align-items:flex-start;flex-direction:column;gap:9px}
  .footer .f-motto{text-align:left}
}
@media (max-width:560px){
  .shell{padding:0 20px}
  .topbar{height:67px}
  .brand-word span{display:none}
  .brand-mark{width:29px;height:29px}
  .nav{gap:16px}
  .nav .nav-github{padding:8px 11px;font-size:11px}
  .hero{padding-top:32px;gap:27px;padding-bottom:28px}
  .eyebrow{font-size:9px;letter-spacing:.11em;gap:9px}
  .hero h1{font-size:clamp(3.2rem,14.4vw,4.45rem);letter-spacing:-.06em;margin-top:19px}
  .lede{font-size:14px;line-height:1.8;margin-top:21px}
  .art-frame{min-height:265px;border-radius:19px}
  .art-label{top:15px;left:16px;right:16px;font-size:8px}
  .art-stamp{left:16px;right:16px;bottom:16px;gap:11px}
  .art-stamp-main strong{font-size:39px}
  .art-stamp-main small{font-size:8.5px}
  .art-legend{padding:9px 10px;gap:6px}
  .art-legend span{font-size:8px;gap:5px}
  .tape{grid-template-columns:1fr 1fr}
  .metric{padding:17px 0 17px 18px}
  .metric:nth-child(odd){padding-left:0}
  .metric:nth-child(odd)::after{content:"";position:absolute;right:0;top:18px;bottom:18px;width:1px;background:var(--border)}
  .metric:nth-child(even){padding-left:18px}
  .metric:nth-child(n+3){border-top:1px solid var(--border)}
  .metric:nth-child(3)::after{right:0}
  .metric:nth-child(4)::after{display:none}
  .metric .m-value{font-size:29px}
  .metric .m-label{font-size:9px;letter-spacing:.07em;margin-bottom:7px}
  .metric .m-note{font-size:9.5px;margin-top:6px}
  .section{padding-top:39px}
  .sec-title h2{font-size:26px}
  .sec-title .en{font-size:8.5px}
  .sec-aside{font-size:11.5px;line-height:1.72}
  .specimen-tabs{gap:7px;margin-bottom:13px}
  .spec-tab{flex-basis:176px;padding:11px 11px;gap:8px}
  .spec-tab .t-copy strong{font-size:12px}
  .spec-tab .t-copy small{font-size:7.5px}
  .brief{padding-bottom:14px;gap:13px}
  .brief-title{font-size:18px}
  .brief-desc{font-size:11.5px;line-height:1.72}
  .brief-stats{gap:21px}
  .brief-stat b{font-size:11px}
  .panel{border-radius:15px}
  .panel-head{padding:12px 15px;min-height:52px;gap:8px}
  .panel-title{font-size:11.5px;gap:7px}
  .panel-title small{font-size:8px;letter-spacing:.05em}
  .block-tools{gap:6px}
  .block-counter{font-size:8.5px;letter-spacing:.01em;max-width:113px;overflow:hidden;text-overflow:ellipsis}
  .icon-btn{width:27px;height:28px}
  .trace-legend{gap:11px;padding:8px 15px;font-size:8px;min-height:34px}
  .trace-legend .legend-hint{display:none}
  .trace-scroll{height:275px;padding:16px 16px 19px}
  .trace-text{font-size:11.5px;line-height:1.9}
  .trace-text.serif{font-size:14.5px;line-height:2}
  .rail-head{padding-left:15px;padding-right:15px;font-size:8px}
  .token-rail{padding-left:15px;padding-right:15px}
  .tok-card{min-width:57px;padding:7px 9px}
  .detail-body{padding:17px 16px 15px;gap:13px}
  .detail-title{font-size:25px}
  .detail-copy{min-height:0;font-size:11.5px}
  .transport{gap:6px}
  .tbtn{padding:0 9px;font-size:10.5px;min-height:36px}
  .tbtn.primary{min-width:79px;padding:0 12px}
  .speed{margin-left:0}
  .winner-chip{font-size:8px;padding:4px 6px}
  .cand-body{padding:9px 13px 8px}
  .cand{grid-template-columns:41px minmax(0,1fr) auto;gap:7px;padding:9px 7px 9px 9px}
  .cand-name{font-size:11.5px;gap:5px}
  .cand-name small{font-size:9px}
  .cand-score{font-size:11px}
  .cand-foot{padding:10px 15px 12px;font-size:8.5px;gap:8px}
  .codebook-body{padding:5px 13px 13px}
  .codebook-table th{font-size:8px;padding-left:5px;padding-right:5px}
  .codebook-table th:nth-child(1){width:43%}.codebook-table th:nth-child(2){width:14%}.codebook-table th:nth-child(3){width:32%;padding-left:7px}.codebook-table th:nth-child(4){width:11%}
  .codebook-table td{padding:6px 5px}
  .codebook-table .code{padding-left:7px;font-size:9.5px;letter-spacing:.03em}
  .codebook-table .freq{font-size:9.5px}
  .codebook-table .length{font-size:9px}
  .sym-cell{gap:6px}
  .code-name{font-size:9.5px}
  .code-glyph{min-width:27px;height:22px;font-size:9px;padding:0 4px}
  .ledger-panel .panel-head{align-items:flex-start;flex-direction:column;gap:10px;padding-bottom:11px}
  .ledger-tools{width:100%;align-items:flex-start;flex-direction:column;gap:8px}
  .mobile-sort{width:100%}
  .mobile-sort select{max-width:none;flex:1;min-width:0}
  .ledger-cards{padding:11px 12px 13px}
  .ledger-foot{flex-direction:column;gap:4px;padding:10px 14px 12px;font-size:8.5px}
  .notes-grid{grid-template-columns:1fr}
  .note,.note:first-child,.notes-grid .note:first-child,.notes-grid .note:nth-child(2){padding:20px 0 22px;border-right:0;border-top:1px solid var(--border)}
  .note:first-child{border-top:0}
  .note:nth-child(3){grid-column:auto;padding-left:0}
  .note h3{font-size:17px}
  .note p{font-size:11.5px}
  .measure-note{padding:20px 17px;border-radius:14px;gap:13px}
  .measure-note h3{font-size:23px}
  .measure-note p{font-size:11.5px}
  .credits{padding-top:19px;font-size:9px}
  .footer{margin-top:31px;padding-bottom:29px;font-size:10px}
}
@media (max-width:360px){
  .hero h1{font-size:3.18rem}
  .speed button{min-width:27px;padding-left:4px;padding-right:4px}
  .tbtn{padding:0 8px}
}
@media (prefers-reduced-motion:reduce){
  html{scroll-behavior:auto}
  *,*::before,*::after{scroll-behavior:auto!important;animation:none!important;transition:none!important}
}
</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <a class="brand" href="#top" aria-label="BRAID/LZ 压织实验室首页">
      <span class="brand-mark" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M3 7c4.5-4 6 4 9 0s4.5 4 9 0"/><path d="M3 12c4.5-4 6 4 9 0s4.5 4 9 0"/><path d="M3 17c4.5-4 6 4 9 0s4.5 4 9 0"/></svg>
      </span>
      <span class="brand-word"><b>BRAID/LZ</b><span>压织实验室</span></span>
    </a>
    <nav class="nav" aria-label="页面导航">
      <a href="#lab">织机台</a>
      <a href="#ledger">分块账本</a>
      <a href="#notes">方法注脚</a>
      <span class="nav-status"><i></i>OFFLINE · 零请求</span>
      <a class="nav-github" href="https://github.com/passlife02/braidlz" target="_blank" rel="noopener noreferrer">GitHub <span>↗</span></a>
    </nav>
  </header>

  <main id="top">
    <section class="hero" aria-labelledby="hero-title">
      <div class="hero-copy">
        <div class="eyebrow">Lossless compression, made legible</div>
        <h1 id="hero-title">把压缩，<br><em>拆开</em>给你看。</h1>
        <p class="lede">不是一句“已经压到 66%”。是<strong>每一个字节去了哪里</strong>，每一枚码字为何更短，以及一台织机怎样在每个块上，诚实地承认自己的代价。</p>
      </div>
      <aside class="hero-art" aria-label="压缩织机示意图">
        <div class="art-frame">
          <div class="art-label"><span>FIG. 01 — THE LOOM</span><span>INPUT → ENCODE → VERIFY</span></div>
          <svg class="loom-art" viewBox="0 0 600 350" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
            <defs>
              <pattern id="artGrid" width="30" height="30" patternUnits="userSpaceOnUse"><path d="M30 0H0V30" fill="none" stroke="rgba(255,255,255,.06)" stroke-width="1"/></pattern>
              <radialGradient id="artGlow"><stop offset="0" stop-color="#d9ff66" stop-opacity=".17"/><stop offset="1" stop-color="#d9ff66" stop-opacity="0"/></radialGradient>
              <linearGradient id="artFade" x1="0" x2="1"><stop offset="0" stop-color="#5bd7e3" stop-opacity="0"/><stop offset=".2" stop-color="#5bd7e3"/><stop offset=".8" stop-color="#b99cff"/><stop offset="1" stop-color="#b99cff" stop-opacity="0"/></linearGradient>
            </defs>
            <rect width="600" height="350" fill="url(#artGrid)"/>
            <circle cx="420" cy="128" r="235" fill="url(#artGlow)"/>
            <g fill="none" stroke-linecap="round">
              <path d="M-30 157 C 55 36, 119 42, 193 145 S 310 268, 405 148 S 498 78, 640 119" stroke="#5bd7e3" stroke-width="2" opacity=".82"/>
              <path d="M-30 149 C 55 28, 119 34, 193 137 S 310 260, 405 140 S 498 70, 640 111" stroke="#5bd7e3" stroke-width="1" opacity=".23"/>
              <path d="M-30 185 C 50 92, 136 54, 218 154 S 327 271, 423 153 S 525 55, 640 145" stroke="#b99cff" stroke-width="2.2" opacity=".8"/>
              <path d="M-30 178 C 50 85, 136 47, 218 147 S 327 264, 423 146 S 525 48, 640 138" stroke="#b99cff" stroke-width="1" opacity=".22"/>
              <path d="M-30 209 C 68 127, 145 77, 238 164 S 349 262, 453 147 S 544 91, 640 94" stroke="#ffad66" stroke-width="1.9" opacity=".78"/>
              <path d="M-30 203 C 68 121, 145 71, 238 158 S 349 256, 453 141 S 544 85, 640 88" stroke="#ffad66" stroke-width="1" opacity=".22"/>
              <path d="M-30 119 C 86 65, 136 112, 220 136 S 369 219, 471 124 S 554 40, 640 65" stroke="#5bd7e3" stroke-width="1.15" opacity=".32"/>
              <path d="M-30 119 C 86 65, 136 112, 220 136 S 369 219, 471 124 S 554 40, 640 65" stroke="#f3f1ea" stroke-width="2.8" class="flow" opacity=".72"/>
              <path d="M-30 185 C 50 92, 136 54, 218 154 S 327 271, 423 153 S 525 55, 640 145" stroke="#d9ff66" stroke-width="2.7" class="flow slow" opacity=".68"/>
            </g>
            <g fill="#f3f1ea">
              <circle cx="193" cy="145" r="3.4"/><circle cx="405" cy="148" r="3.4"/><circle cx="218" cy="154" r="3.4"/><circle cx="423" cy="153" r="3.4"/>
            </g>
            <g fill="none" stroke="rgba(243,241,234,.24)" stroke-width="1"><path d="M16 16h12M16 16v12M584 16h-12M584 16v12M16 334h12M16 334v-12M584 334h-12M584 334v-12"/></g>
          </svg>
          <div class="art-stamp">
            <div class="art-stamp-main">
              <span>OUTPUT / INPUT · 5 SPECIMENS</span>
              <strong id="heroRatio">—</strong>
              <small><b id="heroBlocks">—</b> blocks · 4 looms · 0 network</small>
            </div>
            <div class="art-legend" aria-hidden="true">
              <span><i style="background:var(--lit)"></i>LITERAL · 新字节</span>
              <span><i style="background:var(--run)"></i>RUN · 重复</span>
              <span><i style="background:var(--match)"></i>MATCH · 回指</span>
            </div>
          </div>
        </div>
      </aside>
    </section>

    <section class="tape" aria-label="五份内置样本的压缩总览">
      <div class="metric"><span class="m-label">原始字节 / INPUT</span><span class="m-value" id="metricIn">—</span><span class="m-unit">B</span><small class="m-note">五种纹理，各 2 KiB 分块</small></div>
      <div class="metric"><span class="m-label">压缩输出 / OUTPUT</span><span class="m-value" id="metricOut">—</span><span class="m-unit">B</span><small class="m-note">含格式头、码表与 CRC32</small></div>
      <div class="metric"><span class="m-label">省下字节 / SAVED</span><span class="m-value" id="metricSaved">—</span><span class="m-unit">B</span><small class="m-note">逐块实测，不是估算</small></div>
      <div class="metric"><span class="m-label">保留率 / RATIO</span><span class="m-value accent" id="metricRatio">—</span><small class="m-note">输出 ÷ 输入 · 越低越好</small></div>
    </section>

    <section class="section" id="lab" aria-labelledby="lab-title">
      <div class="section-head">
        <div class="sec-title"><span class="sec-no">01</span><h2 id="lab-title">织机台</h2><span class="en">THE LOOM</span></div>
        <p class="sec-aside">选一种纹理，再挑一块。左边是原文怎样被重新分段，右边是当前符号究竟写成了哪些位。所有数字都来自真实引擎追踪，不是手绘示意。</p>
      </div>

      <div class="specimen-tabs" id="specimenTabs" role="tablist" aria-label="选择纹理样本"></div>
      <div class="brief">
        <div class="brief-main">
          <div class="brief-kicker"><i></i><span id="specKicker">—</span></div>
          <h3 class="brief-title"><span id="specLabel">—</span><small id="specMeta">—</small></h3>
          <p class="brief-desc" id="specDesc">—</p>
        </div>
        <div class="brief-stats" aria-label="当前样本摘要">
          <div class="brief-stat"><span>原文</span><b id="briefIn">—</b></div>
          <div class="brief-stat"><span>输出</span><b id="briefOut">—</b></div>
          <div class="brief-stat"><span>裁决</span><b id="briefMethods">—</b></div>
        </div>
      </div>

      <div class="lab-top">
        <section class="panel trace-panel" aria-labelledby="trace-title">
          <header class="panel-head">
            <div class="panel-title" id="trace-title">原文织带 <small>SOURCE RIBBON</small></div>
            <div class="block-tools">
              <span class="block-counter" id="blockCounter">—</span>
              <button class="icon-btn" id="prevBlock" type="button" aria-label="上一块" title="上一块">←</button>
              <button class="icon-btn" id="nextBlock" type="button" aria-label="下一块" title="下一块">→</button>
            </div>
          </header>
          <div class="trace-legend" aria-label="符号类型图例">
            <span class="lit"><i></i>字面量</span><span class="run"><i></i>游程 ×N</span><span class="match"><i></i>回指 ←距离</span><span class="store"><i></i>原样封存</span>
            <span class="legend-hint">每个彩色片段都是一个可点选的符号</span>
          </div>
          <div class="trace-scroll" id="traceScroll" tabindex="0" aria-label="当前块的原文织带，可点击彩色符号">
            <pre class="trace-text" id="traceText"></pre>
          </div>
          <div class="rail-wrap">
            <div class="rail-head"><span><b>符号织带</b> / TOKEN RAIL</span><span class="rail-count" id="railCount">—</span></div>
            <div class="token-rail" id="tokenRail" aria-label="当前块的符号序列"></div>
          </div>
        </section>

        <section class="panel detail-panel" id="detailPanel" data-kind="lit" aria-labelledby="detail-title">
          <header class="panel-head">
            <div class="panel-title" id="detail-title">位流解剖 <small>BIT ANATOMY</small></div>
            <span class="panel-note micro-mono" id="detailMethod">—</span>
          </header>
          <div class="detail-body">
            <div class="detail-kicker"><span id="detailKind">LITERAL</span><span class="detail-count" id="tokenCounter">—</span></div>
            <h3 class="detail-title" id="detailName">—</h3>
            <p class="detail-copy" id="detailCopy">—</p>
            <div class="detail-rule"></div>
            <div class="bits-head"><span>码字与余数 / WIRE BITS</span><b id="detailTotalBits">—</b></div>
            <div class="bit-fields" id="bitFields"></div>
            <div class="detail-meta"><span id="detailRange">—</span><span id="detailOffset">—</span></div>
            <div class="transport" aria-label="符号播放控制">
              <button class="tbtn" id="prevToken" type="button" title="上一个符号">← 上一步</button>
              <button class="tbtn primary" id="playBtn" type="button" title="播放符号拆解">▶ 播放</button>
              <button class="tbtn" id="nextToken" type="button" title="下一个符号">下一步 →</button>
              <div class="speed" role="group" aria-label="播放速度">
                <button type="button" data-speed="0.5" aria-pressed="false">.5×</button>
                <button type="button" data-speed="1" aria-pressed="true">1×</button>
                <button type="button" data-speed="2" aria-pressed="false">2×</button>
              </div>
            </div>
          </div>
        </section>
      </div>

      <div class="lab-bottom">
        <section class="panel cand-panel" aria-labelledby="cand-title">
          <header class="panel-head">
            <div class="panel-title" id="cand-title">候选竞赛 <small>FOUR LOOMS, ONE WINNER</small></div>
            <span class="winner-chip" id="winnerChip"><i></i>—</span>
          </header>
          <div class="cand-body" id="candBody"></div>
          <div class="cand-foot"><span id="candFormula">—</span><span>含校验 · 最小者进正文</span></div>
        </section>

        <section class="panel codebook-panel" aria-labelledby="codebook-title">
          <header class="panel-head">
            <div class="panel-title" id="codebook-title">码本 <small>THE SHORT-CODES</small></div>
            <span class="panel-note micro-mono" id="codebookMeta">—</span>
          </header>
          <div class="codebook-body" id="codebookBody"></div>
        </section>
      </div>

      <div id="ledger" class="ledger-section">
        <section class="panel ledger-panel" aria-labelledby="ledger-title">
          <header class="panel-head">
            <div class="panel-title" id="ledger-title">分块账本 <small>BLOCK LEDGER</small></div>
            <div class="ledger-tools">
              <span class="panel-note" id="ledgerNote">点表头排序 · 点一行切换当前块</span>
              <label class="mobile-sort">排序
                <select id="mobileSort" aria-label="账本排序字段">
                  <option value="index">块号</option><option value="method">方法</option><option value="input_size">原文</option><option value="output_size">输出</option><option value="payload_size">负载</option><option value="header_size">块头</option><option value="saved">节省</option><option value="ratio">保留率</option>
                </select>
                <button id="mobileDir" type="button" aria-label="切换升降序">↑ 升序</button>
              </label>
            </div>
          </header>
          <div class="tw" id="ledgerScroll">
            <table class="ledger-table" id="ledgerTable">
              <thead>
                <tr>
                  <th scope="col" data-key="index" aria-sort="ascending"><button class="srt" type="button" data-key="index">块号<span class="arw"></span></button></th>
                  <th scope="col" data-key="method" aria-sort="none"><button class="srt" type="button" data-key="method">方法<span class="arw"></span></button></th>
                  <th scope="col" class="num" data-key="input_size" aria-sort="none"><button class="srt" type="button" data-key="input_size">原文字节<span class="arw"></span></button></th>
                  <th scope="col" class="num" data-key="output_size" aria-sort="none"><button class="srt" type="button" data-key="output_size">输出字节<span class="arw"></span></button></th>
                  <th scope="col" class="num" data-key="payload_size" aria-sort="none"><button class="srt" type="button" data-key="payload_size">负载字节<span class="arw"></span></button></th>
                  <th scope="col" class="num" data-key="header_size" aria-sort="none"><button class="srt" type="button" data-key="header_size">块头字节<span class="arw"></span></button></th>
                  <th scope="col" class="num" data-key="saved" aria-sort="none"><button class="srt" type="button" data-key="saved">节省字节<span class="arw"></span></button></th>
                  <th scope="col" class="num" data-key="ratio" aria-sort="none"><button class="srt" type="button" data-key="ratio">保留率<span class="arw"></span></button></th>
                </tr>
              </thead>
              <tbody id="ledgerBody"></tbody>
            </table>
            <div class="ledger-cards" id="ledgerCards" aria-label="分块卡片列表"></div>
          </div>
          <div class="ledger-foot"><span><b>单块输出</b> = 方法头 + 原始长度 + 负载长度 + CRC32 + 负载</span><span id="ledgerTotal">—</span></div>
        </section>
      </div>
    </section>

    <section class="section" id="notes" aria-labelledby="notes-title">
      <div class="section-head">
        <div class="sec-title"><span class="sec-no">02</span><h2 id="notes-title">方法注脚</h2><span class="en">FIELD NOTES</span></div>
        <p class="sec-aside">这一页想让你看见的不是“魔法”，而是选择：四种方案各自算完，谁在账本上更小，谁才进入正文。</p>
      </div>
      <div class="notes-grid">
        <article class="note">
          <span class="note-no">01 / TRANSPARENT BY DESIGN</span>
          <h3>不是“更狠的压缩器”，<br>而是一台透明的织机。</h3>
          <p>纯 Python 标准库写成，没有伪装成黑盒的 C 扩展。每个块都真实执行候选手法，连码表和块头一起称重。追踪信息直接来自编码器，所以这里看到的 1 和 0，就是实际写进位流的那一些。</p>
        </article>
        <article class="note">
          <span class="note-no">02 / FOUR LOOMS</span>
          <h3>四台织机，各司其职</h3>
          <ul class="method-list">
            <li class="m-store"><code>STORE</code><span>不计算，原样封存。面对噪声，承认压不动也是本事。</span></li>
            <li class="m-huff"><code>HUFF</code><span>为每个字节分配变长前缀码，常见符号走短路。</span></li>
            <li class="m-rle"><code>RLE</code><span>把长串相同字节写成一个“长度 + 字节”的结。</span></li>
            <li class="m-lz"><code>LZ</code><span>回指历史复制短语，再用规范 Huffman 编码符号与余数。</span></li>
          </ul>
        </article>
        <article class="note">
          <span class="note-no">03 / FUSION, NOT STACKING</span>
          <h3>交叉融合，<br>不等于把算法叠在一起。</h3>
          <p>LZ77 的“回指”与规范 Huffman 的“短码”在同一条位流里接力；RLE 只在它赢下的块里出现。码本、距离余数、位数填充都要计入成本。每个块独立选择，所以同一篇文章里，也可能有不同的裁决。</p>
        </article>
      </div>
      <div class="measure-note">
        <div><span class="kicker">Honest numbers / 自选样本实测</span><h3>和 zlib 比，还差 <span id="gapPct">15.9%</span>。</h3></div>
        <p>这五份样本合计 <strong id="cmpOurs">12,754 B</strong>，同一环境下 zlib level 9 为 <strong id="cmpZlib">11,006 B</strong>，braidlz 多 <strong id="cmpGap">1,748 B</strong>。它们不是为了刷榜挑的语料，这里也没有速度冠军。这是一个可读、可测、可替换的 <strong>0.1 版本</strong>：先让你看清，再谈更快。</p>
      </div>
      <div class="credits">
        <p>实现与文字为本项目原创。设计方向受这些开放项目启发，未复制其代码：<a href="https://github.com/google/zopfli" target="_blank" rel="noopener noreferrer">google/zopfli</a>（高压缩慢解析）、<a href="https://github.com/ebiggers/libdeflate" target="_blank" rel="noopener noreferrer">ebiggers/libdeflate</a>（现代最优解析的工程折衷）、<a href="https://github.com/190n/huffman-visualization" target="_blank" rel="noopener noreferrer">190n/huffman-visualization</a>（让 Huffman 树可见）。压缩格式与实现均为独立编写。</p>
        <div class="build">BUILT IN THE OPEN<br>Python stdlib · MIT · v__BRAIDLZ_VERSION__</div>
      </div>
    </section>
  </main>

  <footer class="footer">
    <div class="f-brand"><i></i>BRAID/LZ <span style="color:var(--faint);font-weight:400">/ 压织实验室</span></div>
    <div class="f-motto">数据只换表达，不换事实。· <a href="https://github.com/passlife02/braidlz" target="_blank" rel="noopener noreferrer" style="color:#b5babd;text-decoration:none;border-bottom:1px solid rgba(243,241,234,.2)">passlife02/braidlz</a></div>
  </footer>
</div>

<script id="braidlz-data" type="application/json">__BRAIDLZ_DATA__</script>
<script>
(() => {
  "use strict";

  const DATA = JSON.parse(document.getElementById("braidlz-data").textContent);
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const encoder = new TextEncoder();
  const reducedMotion = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : {matches: false};
  const fmt = new Intl.NumberFormat("zh-CN");
  const pad = (value, width = 2) => String(value).padStart(width, "0");
  const pct = (value, digits = 2) => (value * 100).toFixed(digits) + "%";
  const signed = (value) => (value > 0 ? "+" : "") + fmt.format(value);

  const KINDS = {
    lit: {label: "LITERAL", title: "字面量", copy: "一个没有交给回指的字节。码本把常见符号写短，把罕见符号写长；它必须原样活在这枚前缀码里。"},
    run: {label: "RUN", title: "游程重复", copy: "同一字节连续出现，只需要写下“哪个字节、重复几次”。长度符号走码本，余数和字节直接跟在后面。"},
    match: {label: "BACK-REFERENCE", title: "回指复制", copy: "回到已经解码过的位置，抄来一段相同的字节。长度符号、距离符号与各自的余数，代替了整段原文。"},
    store: {label: "VERBATIM", title: "原样封存", copy: "这块不做压缩：字节原样进入负载。多花的块头，是它明确写下“这一块不值得压”的代价。"}
  };
  const METHODS = {
    STORE: {zh: "原样封存", desc: "一个字也不改", cls: "store"},
    HUFF: {zh: "规范霍夫曼", desc: "常见符号拿短码", cls: "huff"},
    RLE: {zh: "游程编码", desc: "长重复结成一个长度符号", cls: "rle"},
    LZ: {zh: "LZ77 + Huffman", desc: "回指复制，再熵编码符号", cls: "lz"}
  };
  const LEDGER_COLUMNS = ["index", "method", "input_size", "output_size", "payload_size", "header_size", "saved", "ratio"];

  // Turn decoded text into display units carrying their true UTF-8 byte positions.
  // Noise stays as compact hex pairs, two display characters per original byte.
  for (const sample of DATA.samples) {
    const units = [];
    if (sample.encoding === "text") {
      let offset = 0;
      for (const ch of sample.text) {
        const next = offset + encoder.encode(ch).length;
        units.push({ch, start: offset, end: next});
        offset = next;
      }
    } else {
      for (let i = 0; i < sample.text.length; i += 2) {
        units.push({ch: sample.text.slice(i, i + 2), start: i / 2, end: i / 2 + 1});
      }
    }
    sample.units = units;
    const counts = {};
    for (const block of sample.blocks) counts[block.method] = (counts[block.method] || 0) + 1;
    sample.methodCounts = counts;
  }

  const state = {
    sample: 0,
    block: 0,
    token: -1,
    playing: false,
    speed: 1,
    sortKey: "index",
    sortDir: 1
  };
  let timer = null;
  let view = null;
  const dom = {
    tabs: $("#specimenTabs"),
    traceScroll: $("#traceScroll"), traceText: $("#traceText"), tracePanel: $(".trace-panel"),
    rail: $("#tokenRail"), railCount: $("#railCount"),
    blockCounter: $("#blockCounter"), prevBlock: $("#prevBlock"), nextBlock: $("#nextBlock"),
    detailPanel: $("#detailPanel"), detailMethod: $("#detailMethod"), detailKind: $("#detailKind"),
    tokenCounter: $("#tokenCounter"), detailName: $("#detailName"), detailCopy: $("#detailCopy"),
    detailTotalBits: $("#detailTotalBits"), bitFields: $("#bitFields"), detailRange: $("#detailRange"),
    detailOffset: $("#detailOffset"), prevToken: $("#prevToken"), nextToken: $("#nextToken"), playBtn: $("#playBtn"),
    winnerChip: $("#winnerChip"), candBody: $("#candBody"), candFormula: $("#candFormula"),
    codebookBody: $("#codebookBody"), codebookMeta: $("#codebookMeta"),
    ledgerBody: $("#ledgerBody"), ledgerCards: $("#ledgerCards"), ledgerNote: $("#ledgerNote"),
    ledgerTotal: $("#ledgerTotal"), ledgerTable: $("#ledgerTable"), ledgerScroll: $("#ledgerScroll"),
    mobileSort: $("#mobileSort"), mobileDir: $("#mobileDir")
  };

  const currentSample = () => DATA.samples[state.sample];
  const currentBlock = () => currentSample().blocks[state.block];
  const currentTrace = () => currentSample().traces[state.block];
  const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
  const glyphForByte = (byte) => {
    if (byte === 32) return "␠";
    if (byte === 10) return "↵";
    if (byte === 13) return "␍";
    if (byte === 9) return "⇥";
    if (byte >= 33 && byte <= 126) return String.fromCharCode(byte);
    return byte.toString(16).toUpperCase().padStart(2, "0");
  };
  const tokenName = (token) => {
    if (token.kind === "lit") return `字面量 ${glyphForByte(token.byte)}`;
    if (token.kind === "run") return `游程 ${glyphForByte(token.byte)} × ${token.length}`;
    if (token.kind === "match") return `回指：距离 ${token.distance}，复制 ${token.length} 字节`;
    return `原样封存 ${fmt.format(token.byte_length)} 字节`;
  };

  function initHero() {
    let input = 0, output = 0, blocks = 0;
    for (const sample of DATA.samples) {
      input += sample.original_size;
      output += sample.compressed_size;
      blocks += sample.blocks.length;
    }
    $("#metricIn").textContent = fmt.format(input);
    $("#metricOut").textContent = fmt.format(output);
    $("#metricSaved").textContent = fmt.format(input - output);
    $("#metricRatio").textContent = pct(output / input);
    $("#heroRatio").textContent = pct(output / input);
    $("#heroBlocks").textContent = blocks;
    const zlibSize = DATA.reference.zlib9;
    const gap = output - zlibSize;
    $("#gapPct").textContent = (gap / zlibSize * 100).toFixed(1) + "%";
    $("#cmpOurs").textContent = fmt.format(output) + " B";
    $("#cmpZlib").textContent = fmt.format(zlibSize) + " B";
    $("#cmpGap").textContent = fmt.format(gap) + " B";
  }

  function buildTabs() {
    const fragment = document.createDocumentFragment();
    DATA.samples.forEach((sample, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "spec-tab";
      button.id = "spec-tab-" + sample.id;
      button.setAttribute("role", "tab");
      button.setAttribute("aria-controls", "lab");
      button.dataset.sample = index;
      const savedPct = (1 - sample.ratio) * 100;
      const saving = savedPct >= 0;
      button.innerHTML =
        '<span class="t-no">' + pad(index + 1) + '</span>' +
        '<span class="t-copy"><strong></strong><small></small></span>' +
        '<span class="t-save' + (saving ? '' : ' expand') + '"></span>';
      $(".t-copy strong", button).textContent = sample.label;
      $(".t-copy small", button).textContent = sample.kicker;
      $(".t-save", button).textContent = saving ? "省 " + savedPct.toFixed(1) + "%" : "胀 " + Math.abs(savedPct).toFixed(1) + "%";
      button.title = sample.label + "：" + sample.description;
      fragment.appendChild(button);
    });
    dom.tabs.appendChild(fragment);
    dom.tabs.addEventListener("click", (event) => {
      const button = event.target.closest(".spec-tab");
      if (button) selectSample(Number(button.dataset.sample));
    });
    dom.tabs.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      const buttons = $$(".spec-tab", dom.tabs);
      let next = buttons.indexOf(document.activeElement);
      if (event.key === "ArrowLeft") next = (next - 1 + buttons.length) % buttons.length;
      else if (event.key === "ArrowRight") next = (next + 1) % buttons.length;
      else if (event.key === "Home") next = 0;
      else next = buttons.length - 1;
      event.preventDefault();
      selectSample(next);
      buttons[next].focus();
    });
  }

  function updateTabs() {
    $$(".spec-tab", dom.tabs).forEach((button, index) => {
      const active = index === state.sample;
      button.setAttribute("aria-selected", active ? "true" : "false");
      button.tabIndex = active ? 0 : -1;
    });
  }

  function updateBrief() {
    const sample = currentSample();
    $("#specKicker").textContent = sample.kicker;
    $("#specLabel").textContent = sample.label;
    $("#specMeta").textContent = "· " + sample.original_size.toLocaleString("en-US") + " B → " + sample.compressed_size.toLocaleString("en-US") + " B · " + sample.blocks.length + " 块";
    $("#specDesc").textContent = sample.description;
    $("#briefIn").textContent = fmt.format(sample.original_size) + " B";
    $("#briefOut").textContent = fmt.format(sample.compressed_size) + " B";
    $("#briefMethods").textContent = Object.entries(sample.methodCounts).map(([name, count]) => name + " ×" + count).join(" · ");
  }

  function renderSampleTabsState() {
    updateTabs();
    updateBrief();
  }

  function selectSample(index) {
    if (index === state.sample) return;
    pausePlayback();
    state.sample = index;
    state.block = 0;
    state.token = -1;
    updateTabs();
    updateBrief();
    dom.traceScroll.scrollTop = 0;
    dom.rail.scrollLeft = 0;
    renderBlock(true);
    renderLedger(false);
  }

  function renderBlock(resetToken) {
    const sample = currentSample();
    const block = currentBlock();
    const trace = currentTrace();
    const tokens = trace.tokens;
    const blockStart = block.offset;
    const blockEnd = block.offset + block.input_size;
    const blockUnits = sample.units.filter((unit) => unit.start >= blockStart && unit.start < blockEnd);
    const fragment = document.createDocumentFragment();
    const railFragment = document.createDocumentFragment();
    view = {tokens, spans: new Map(), cards: new Map(), codeRows: new Map(), visible: [], block, trace, sample};
    let unitIndex = 0;
    let firstVisible = null;

    dom.traceText.className = "trace-text" + (sample.id === "prose" ? " serif" : "");
    dom.traceText.textContent = "";
    dom.rail.textContent = "";
    dom.traceScroll.scrollTop = 0;
    dom.rail.scrollLeft = 0;

    tokens.forEach((token, index) => {
      let shown = "";
      while (unitIndex < blockUnits.length && blockUnits[unitIndex].start < blockStart + token.end) {
        shown += blockUnits[unitIndex].ch;
        unitIndex += 1;
      }
      if (shown) {
        const span = document.createElement("span");
        span.className = "tok " + token.kind;
        span.dataset.token = String(index);
        span.textContent = shown;
        span.title = "符号 #" + (index + 1) + " · " + tokenName(token);
        fragment.appendChild(span);
        view.spans.set(index, span);
        view.visible.push(index);
        if (firstVisible === null) firstVisible = index;
      }

      const card = document.createElement("button");
      card.type = "button";
      card.className = "tok-card " + token.kind;
      card.dataset.token = String(index);
      card.setAttribute("aria-pressed", "false");
      let top = "", main = "";
      if (token.kind === "lit") { top = "LIT"; main = "‘" + glyphForByte(token.byte) + "’"; }
      else if (token.kind === "run") { top = "RUN ×" + token.length; main = glyphForByte(token.byte); }
      else if (token.kind === "match") { top = "← " + fmt.format(token.distance); main = "复制 " + token.length + " B"; }
      else { top = "STORE"; main = fmt.format(token.byte_length) + " B"; }
      const topNode = document.createElement("span");
      topNode.className = "tk-top";
      topNode.textContent = top;
      const mainNode = document.createElement("span");
      mainNode.className = "tk-main";
      mainNode.textContent = main;
      card.append(topNode, mainNode);
      card.setAttribute("aria-label", "第 " + (index + 1) + " 个符号：" + tokenName(token));
      card.title = tokenName(token);
      railFragment.appendChild(card);
      view.cards.set(index, card);
    });
    dom.traceText.appendChild(fragment);
    dom.rail.appendChild(railFragment);
    if (firstVisible === null) firstVisible = 0;
    view.firstVisible = firstVisible;

    dom.blockCounter.innerHTML = "BLOCK <b>" + pad(block.index + 1) + "</b> / " + pad(sample.blocks.length) + " · " + fmt.format(blockStart) + "–" + fmt.format(blockEnd) + " B";
    dom.prevBlock.disabled = state.block === 0;
    dom.nextBlock.disabled = state.block === sample.blocks.length - 1;
    dom.railCount.textContent = fmt.format(tokens.length) + " 个符号 / " + fmt.format(block.input_size) + " B";
    dom.detailMethod.textContent = block.method + " · EFFORT " + DATA.effort.toUpperCase();
    dom.tracePanel.dataset.sample = sample.id;
    dom.ledgerNote.textContent = "点表头排序 · 点一行切换当前块";

    state.token = -1;
    applyToken(firstVisible, {reveal: true});
    renderCandidates();
    renderCodebook();
    updateCodebookHit(view.tokens[state.token]);
    updateLedgerCurrent();
    updatePlayButton();
  }

  function switchBlock(index) {
    const max = currentSample().blocks.length - 1;
    const next = clamp(index, 0, max);
    if (next === state.block) return;
    pausePlayback();
    state.block = next;
    renderBlock(true);
    updateLedgerCurrent();
  }

  function switchBlockFromLedger(index) {
    if (index === state.block) return;
    switchBlock(index);
    $(".lab-top").scrollIntoView({behavior: reducedMotion.matches ? "auto" : "smooth", block: "start"});
  }

  function revealToken(index) {
    const behavior = reducedMotion.matches ? "auto" : "smooth";
    const card = view.cards.get(index);
    if (card) {
      const target = card.offsetLeft - dom.rail.clientWidth / 2 + card.offsetWidth / 2;
      dom.rail.scrollTo({left: Math.max(0, target), behavior});
    }
    const span = view.spans.get(index);
    if (span) {
      const target = span.offsetTop - dom.traceScroll.clientHeight / 2 + span.offsetHeight / 2;
      dom.traceScroll.scrollTo({top: Math.max(0, target), behavior});
    }
  }

  function symbolId(token) {
    if (!token || token.kind === "store") return null;
    if (typeof token.symbol === "number") return token.symbol;
    const field = (token.fields || []).find((item) => item.role === "symbol");
    return field ? field.value : null;
  }

  function applyToken(index, options = {}) {
    if (!view || !view.tokens.length) return;
    const tokens = view.tokens;
    index = ((index % tokens.length) + tokens.length) % tokens.length;
    if (state.token >= 0) {
      const oldSpan = view.spans.get(state.token);
      if (oldSpan) oldSpan.classList.remove("active");
      const oldCard = view.cards.get(state.token);
      if (oldCard) { oldCard.classList.remove("active"); oldCard.setAttribute("aria-pressed", "false"); }
    }
    state.token = index;
    const token = tokens[index];
    const span = view.spans.get(index);
    if (span) span.classList.add("active");
    const card = view.cards.get(index);
    if (card) { card.classList.add("active"); card.setAttribute("aria-pressed", "true"); }
    renderDetail();
    updateCodebookHit(token);
    if (options.reveal) revealToken(index);
  }

  function renderDetail() {
    if (!view) return;
    const token = view.tokens[state.token];
    const block = view.block;
    const info = KINDS[token.kind];
    dom.detailPanel.dataset.kind = token.kind;
    dom.detailKind.textContent = info.label;
    dom.tokenCounter.textContent = "TOKEN " + pad(state.token + 1) + " / " + pad(view.tokens.length);
    dom.detailName.textContent = info.title;
    dom.detailCopy.textContent = info.copy;
    dom.detailTotalBits.textContent = "共 " + fmt.format(token.total_bits) + " bit";
    dom.bitFields.textContent = "";

    if (!token.fields || !token.fields.length) {
      const field = document.createElement("div");
      field.className = "store-field";
      const rail = document.createElement("div");
      rail.className = "store-byte-rail";
      rail.setAttribute("aria-hidden", "true");
      [16, 24, 18, 30, 21, 27, 15, 23, 19, 28, 24, 17].forEach((height) => {
        const bar = document.createElement("i");
        bar.style.height = height + "px";
        rail.appendChild(bar);
      });
      const copy = document.createElement("p");
      const strong = document.createElement("b");
      strong.textContent = "没有码字 · 没有余数";
      copy.append(strong, " " + fmt.format(token.byte_length) + " 个字节沿原路直出。位流一栏不适用于 STORE。");
      field.append(rail, copy);
      dom.bitFields.appendChild(field);
    } else {
      for (const field of token.fields) {
        const node = document.createElement("div");
        node.className = "bit-field";
        const head = document.createElement("div");
        head.className = "bf-head";
        const label = document.createElement("span");
        label.className = "bf-label";
        label.textContent = field.label;
        const width = document.createElement("span");
        width.className = "bf-width";
        width.textContent = field.width + " bit";
        head.append(label, width);
        const bits = document.createElement("span");
        bits.className = "bf-bits";
        bits.setAttribute("aria-label", "位串 " + field.bits);
        for (const digit of field.bits) {
          const bit = document.createElement("span");
          if (digit === "0") bit.className = "bz";
          bit.textContent = digit;
          bits.appendChild(bit);
        }
        node.append(head, bits);
        dom.bitFields.appendChild(node);
      }
    }

    if (token.kind === "store") {
      dom.detailRange.textContent = "原位置 0–" + fmt.format(block.input_size) + " B · 整块直出";
      dom.detailOffset.textContent = "无位流偏移";
    } else {
      dom.detailRange.textContent = "原位置 " + fmt.format(token.start) + "–" + fmt.format(token.end) + " B";
      dom.detailOffset.textContent = "块内位流 " + fmt.format(token.bit_start) + "–" + fmt.format(token.bit_end) + " bit";
    }
    updatePlayButton();
  }

  function renderCandidates() {
    const block = view.block;
    const sizes = block.candidate_sizes;
    const max = Math.max(...Object.values(sizes), 1);
    dom.candBody.textContent = "";
    dom.winnerChip.innerHTML = "<i></i>WINNER · " + block.method;
    for (const method of ["STORE", "HUFF", "RLE", "LZ"]) {
      const size = sizes[method];
      const info = METHODS[method];
      const row = document.createElement("div");
      row.className = "cand " + method + (method === block.method ? " winner" : "");
      const key = document.createElement("span"); key.className = "cand-key"; key.textContent = method;
      const main = document.createElement("div"); main.className = "cand-main";
      const name = document.createElement("div"); name.className = "cand-name";
      const strong = document.createElement("span"); strong.textContent = info.zh;
      const desc = document.createElement("small"); desc.textContent = info.desc;
      name.append(strong, desc);
      const bar = document.createElement("div"); bar.className = "cand-bar";
      const fill = document.createElement("span"); fill.className = "cand-fill";
      fill.style.width = Math.max(3, size / max * 100).toFixed(2) + "%";
      bar.appendChild(fill);
      main.append(name, bar);
      const score = document.createElement("div"); score.className = "cand-score";
      score.append(document.createTextNode(fmt.format(size) + " B"));
      const delta = document.createElement("small");
      if (method === block.method) delta.textContent = "✓ 进入正文";
      else delta.textContent = "+" + fmt.format(size - block.output_size) + " B 差额";
      score.appendChild(delta);
      row.append(key, main, score);
      dom.candBody.appendChild(row);
    }
    dom.candFormula.textContent = "块头 " + block.header_size + " B + 负载 " + fmt.format(block.payload_size) + " B = " + fmt.format(block.output_size) + " B";
  }

  function renderCodebook() {
    const trace = view.trace;
    const symbols = trace.symbols || [];
    dom.codebookBody.textContent = "";
    view.codeRows = new Map();
    if (!symbols.length) {
      dom.codebookMeta.textContent = "NOT NEEDED / STORE";
      const empty = document.createElement("div");
      empty.className = "codebook-empty";
      const rail = document.createElement("div");
      rail.className = "store-rail";
      rail.setAttribute("aria-hidden", "true");
      [10, 21, 15, 28, 17, 30, 23, 12, 25, 18, 32, 14, 22, 27, 11, 19, 29, 16, 24, 13].forEach((height) => {
        const bar = document.createElement("i");
        bar.style.height = height + "px";
        rail.appendChild(bar);
      });
      const h3 = document.createElement("h3"); h3.textContent = "STORE 不建码本。";
      const p = document.createElement("p"); p.textContent = "原样封存的这一块，没有符号被重新编码。字节直接进入负载，块头只负责说明它的长度与边界；在噪声面前，省下建表的钱就是赚到。";
      const foot = document.createElement("div"); foot.className = "empty-foot";
      foot.textContent = fmt.format(view.block.input_size) + " 原始字节 · 0 个码字 · 0 B 码表";
      empty.append(rail, h3, p, foot);
      dom.codebookBody.appendChild(empty);
      return;
    }
    dom.codebookMeta.textContent = "TOP " + symbols.length + " / " + trace.symbol_count + " SYMBOLS · 码表 " + trace.table_size + " B";
    const table = document.createElement("table");
    table.className = "codebook-table";
    const thead = document.createElement("thead");
    thead.innerHTML = '<tr><th scope="col">符号 / SYMBOL</th><th scope="col">出现</th><th scope="col">码字 / CODE</th><th scope="col">位</th></tr>';
    const tbody = document.createElement("tbody");
    for (const symbol of symbols) {
      const row = document.createElement("tr");
      row.dataset.symbol = String(symbol.symbol);
      const symCell = document.createElement("td");
      const wrap = document.createElement("div"); wrap.className = "sym-cell";
      const glyph = document.createElement("span"); glyph.className = "code-glyph"; glyph.textContent = symbol.glyph;
      const name = document.createElement("span"); name.className = "code-name"; name.textContent = symbol.name;
      wrap.append(glyph, name); symCell.appendChild(wrap);
      const freq = document.createElement("td"); freq.className = "freq"; freq.textContent = fmt.format(symbol.frequency);
      const code = document.createElement("td"); code.className = "code"; code.textContent = symbol.code;
      const length = document.createElement("td"); length.className = "length"; length.textContent = symbol.length;
      row.append(symCell, freq, code, length);
      tbody.appendChild(row);
      view.codeRows.set(symbol.symbol, row);
    }
    table.append(thead, tbody);
    const foot = document.createElement("div");
    foot.className = "codebook-foot";
    foot.textContent = "按出现频次取前 " + symbols.length + " 名 · 码字为规范前缀码，最短 " + Math.min(...symbols.map((s) => s.length)) + " bit，最长 " + Math.max(...symbols.map((s) => s.length)) + " bit";
    dom.codebookBody.append(table, foot);
  }

  function updateCodebookHit(token) {
    if (!view || !view.codeRows) return;
    const id = symbolId(token);
    for (const [symbol, row] of view.codeRows) row.classList.toggle("hit", symbol === id);
  }

  function updatePlayButton() {
    const tokens = view ? view.tokens.length : 0;
    dom.playBtn.disabled = tokens <= 1 && !state.playing;
    dom.playBtn.textContent = state.playing ? "Ⅱ 暂停" : "▶ 播放";
    dom.playBtn.setAttribute("aria-label", state.playing ? "暂停播放符号拆解" : "播放符号拆解");
    dom.prevToken.disabled = tokens <= 1;
    dom.nextToken.disabled = tokens <= 1;
    dom.playBtn.title = tokens <= 1 ? "这个块只有一个符号，无需播放" : "自动逐个走完当前块";
  }

  function pausePlayback() {
    state.playing = false;
    if (timer !== null) { clearTimeout(timer); timer = null; }
    updatePlayButton();
  }

  function scheduleStep() {
    if (!state.playing) return;
    if (timer !== null) clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      if (!state.playing || !view) return;
      if (state.token >= view.tokens.length - 1) { pausePlayback(); return; }
      applyToken(state.token + 1, {reveal: true});
      scheduleStep();
    }, 1100 / state.speed);
  }

  function togglePlayback() {
    if (!view) return;
    if (state.playing) { pausePlayback(); return; }
    if (view.tokens.length <= 1) return;
    if (state.token >= view.tokens.length - 1) applyToken(view.firstVisible, {reveal: true});
    state.playing = true;
    updatePlayButton();
    scheduleStep();
  }

  function stepToken(delta) {
    if (!view || view.tokens.length <= 1) return;
    pausePlayback();
    applyToken(state.token + delta, {reveal: true});
  }

  function buildLedgerRow(block) {
    const row = document.createElement("tr");
    row.dataset.index = String(block.index);
    row.tabIndex = 0;
    row.setAttribute("aria-label", "第 " + (block.index + 1) + " 块，方法 " + block.method + "，点击切换");
    const no = document.createElement("td");
    const noWrap = document.createElement("span"); noWrap.className = "block-id";
    const noMain = document.createElement("span"); noMain.textContent = "B" + pad(block.index + 1);
    const noOff = document.createElement("small"); noOff.textContent = "@" + fmt.format(block.offset);
    noWrap.append(noMain, noOff); no.appendChild(noWrap);
    const method = document.createElement("td");
    const badge = document.createElement("span"); badge.className = "badge " + METHODS[block.method].cls; badge.textContent = block.method;
    method.appendChild(badge);
    row.append(no, method);
    const numeric = [
      ["input_size", fmt.format(block.input_size), ""],
      ["output_size", fmt.format(block.output_size), ""],
      ["payload_size", fmt.format(block.payload_size), ""],
      ["header_size", fmt.format(block.header_size), ""],
      ["saved", signed(block.saved), block.saved >= 0 ? " saved-pos" : " saved-neg"],
      ["ratio", pct(block.ratio, 1), ""]
    ];
    for (const [key, text, extra] of numeric) {
      const cell = document.createElement("td");
      cell.className = "num" + (extra ? " " + extra.trim() : "");
      cell.dataset.metric = key;
      cell.textContent = text;
      row.appendChild(cell);
    }
    return row;
  }

  function buildLedgerCard(block) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "ledger-card";
    card.dataset.index = String(block.index);
    card.setAttribute("aria-label", "第 " + (block.index + 1) + " 块，方法 " + block.method + "，原文 " + block.input_size + " 字节，输出 " + block.output_size + " 字节，点击切换");
    const top = document.createElement("div"); top.className = "lc-top";
    const num = document.createElement("span"); num.className = "lc-no"; num.textContent = "B" + pad(block.index + 1);
    const badge = document.createElement("span"); badge.className = "badge " + METHODS[block.method].cls; badge.textContent = block.method;
    const ratio = document.createElement("span"); ratio.className = "lc-ratio"; ratio.textContent = "保留 " + pct(block.ratio, 1);
    top.append(num, badge, ratio);
    const flow = document.createElement("div"); flow.className = "lc-flow";
    const input = document.createElement("span"); const inputB = document.createElement("b"); inputB.textContent = fmt.format(block.input_size); input.append(inputB, "B 原文");
    const arrow = document.createElement("span"); arrow.className = "arrow"; arrow.textContent = "→";
    const output = document.createElement("span"); const outputB = document.createElement("b"); outputB.textContent = fmt.format(block.output_size); output.append(outputB, "B 输出");
    const saved = document.createElement("span"); saved.className = "lc-saved" + (block.saved < 0 ? " neg" : "");
    saved.textContent = block.saved >= 0 ? "省 " + fmt.format(block.saved) + " B" : "胀 " + fmt.format(-block.saved) + " B";
    flow.append(input, arrow, output, saved);
    const sub = document.createElement("div"); sub.className = "lc-sub";
    const left = document.createElement("span"); left.textContent = "负载 " + fmt.format(block.payload_size) + " B · 块头 " + block.header_size + " B";
    const right = document.createElement("span"); right.textContent = "字节 " + fmt.format(block.offset) + "–" + fmt.format(block.offset + block.input_size);
    sub.append(left, right);
    card.append(top, flow, sub);
    return card;
  }

  function sortBlocks(blocks) {
    const key = state.sortKey;
    const direction = state.sortDir;
    return blocks.slice().sort((a, b) => {
      let order;
      if (key === "method") order = a.method.localeCompare(b.method);
      else order = a[key] - b[key];
      return direction * order || a.index - b.index;
    });
  }

  function updateSortIndicators() {
    $$("th", dom.ledgerTable).forEach((th) => {
      const key = th.dataset.key;
      th.setAttribute("aria-sort", key === state.sortKey ? (state.sortDir === 1 ? "ascending" : "descending") : "none");
    });
    dom.mobileSort.value = state.sortKey;
    dom.mobileDir.textContent = state.sortDir === 1 ? "↑ 升序" : "↓ 降序";
  }

  function renderLedger(animate) {
    const sample = currentSample();
    const body = dom.ledgerBody;
    const oldRows = Array.from(body.children);
    const oldTops = new Map();
    if (animate && !reducedMotion.matches) oldRows.forEach((row) => oldTops.set(Number(row.dataset.index), row.getBoundingClientRect().top));
    const sorted = sortBlocks(sample.blocks);
    body.textContent = "";
    for (const block of sorted) body.appendChild(buildLedgerRow(block));
    dom.ledgerCards.textContent = "";
    for (const block of sorted) dom.ledgerCards.appendChild(buildLedgerCard(block));
    if (animate && !reducedMotion.matches) {
      requestAnimationFrame(() => {
        for (const row of sorted.map((block) => body.querySelector('tr[data-index="' + block.index + '"]'))) {
          const previous = oldTops.get(Number(row.dataset.index));
          if (previous === undefined) continue;
          const delta = previous - row.getBoundingClientRect().top;
          if (!delta) continue;
          row.animate(
            [{transform: "translateY(" + delta + "px)"}, {transform: "translateY(0px)"}],
            {duration: 300, easing: "cubic-bezier(.2,.9,.25,1)"}
          );
        }
      });
    }
    updateSortIndicators();
    updateLedgerCurrent();
    dom.ledgerTotal.textContent = sample.blocks.length + " 块 · " + fmt.format(sample.original_size) + " B → " + fmt.format(sample.compressed_size) + " B";
  }

  function updateLedgerCurrent() {
    $$("tr", dom.ledgerBody).forEach((row) => {
      const active = Number(row.dataset.index) === state.block;
      row.classList.toggle("current", active);
      if (active) row.setAttribute("aria-current", "true"); else row.removeAttribute("aria-current");
    });
    $$(".ledger-card", dom.ledgerCards).forEach((card) => {
      const active = Number(card.dataset.index) === state.block;
      card.classList.toggle("current", active);
      card.setAttribute("aria-pressed", active ? "true" : "false");
      if (active) card.setAttribute("aria-current", "true"); else card.removeAttribute("aria-current");
    });
  }

  function setSort(key) {
    if (state.sortKey === key) state.sortDir *= -1;
    else { state.sortKey = key; state.sortDir = 1; }
    renderLedger(true);
  }

  // Wiring
  buildTabs();
  dom.traceScroll.addEventListener("click", (event) => {
    const span = event.target.closest(".tok");
    if (!span) return;
    pausePlayback();
    applyToken(Number(span.dataset.token), {reveal: true});
  });
  dom.rail.addEventListener("click", (event) => {
    const card = event.target.closest(".tok-card");
    if (!card) return;
    pausePlayback();
    applyToken(Number(card.dataset.token), {reveal: true});
  });
  dom.prevBlock.addEventListener("click", () => switchBlock(state.block - 1));
  dom.nextBlock.addEventListener("click", () => switchBlock(state.block + 1));
  dom.prevToken.addEventListener("click", () => stepToken(-1));
  dom.nextToken.addEventListener("click", () => stepToken(1));
  dom.playBtn.addEventListener("click", togglePlayback);
  $$(".speed button").forEach((button) => {
    button.addEventListener("click", () => {
      state.speed = Number(button.dataset.speed);
      $$(".speed button").forEach((other) => other.setAttribute("aria-pressed", other === button ? "true" : "false"));
      if (state.playing) scheduleStep();
    });
  });

  $$("button.srt", dom.ledgerTable).forEach((button) => {
    button.addEventListener("click", () => setSort(button.dataset.key));
    button.addEventListener("pointerdown", () => button.classList.add("pressing"));
    ["pointerup", "pointerleave", "pointercancel", "blur"].forEach((name) => button.addEventListener(name, () => button.classList.remove("pressing")));
  });
  dom.ledgerBody.addEventListener("click", (event) => {
    const row = event.target.closest("tr[data-index]");
    if (row) switchBlockFromLedger(Number(row.dataset.index));
  });
  dom.ledgerBody.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const row = event.target.closest("tr[data-index]");
    if (!row) return;
    event.preventDefault();
    switchBlockFromLedger(Number(row.dataset.index));
  });
  dom.ledgerCards.addEventListener("click", (event) => {
    const card = event.target.closest(".ledger-card");
    if (card) switchBlockFromLedger(Number(card.dataset.index));
  });
  dom.mobileSort.addEventListener("change", () => {
    state.sortKey = dom.mobileSort.value;
    state.sortDir = 1;
    renderLedger(false);
  });
  dom.mobileDir.addEventListener("click", () => {
    state.sortDir *= -1;
    renderLedger(false);
  });

  // Ignore the terminal-speed hotkeys when the user is typing in a native control.
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
    const tag = event.target && event.target.tagName;
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
    if (event.key === "ArrowLeft") { event.preventDefault(); stepToken(-1); }
    else if (event.key === "ArrowRight") { event.preventDefault(); stepToken(1); }
  });

  // Initial paint
  initHero();
  updateTabs();
  updateBrief();
  renderBlock(true);
  renderLedger(false);
})();
</script>
</body>
</html>
'''
