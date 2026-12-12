"""Generate the standalone R5 menu guide from the stock mode inventory."""
import argparse
from collections import Counter
from html import escape
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "docs" / "r5-mode-guide.html"
BUILD = "c75c7d6147a6"


def modes(menu):
    # The camera calls RAW a separate size. Show it under the same DCI canvas.
    result = []
    for row in menu["rows"]:
        entry = dict(zip(menu["columns"], row, strict=True))
        geometry = entry["geometry"]
        rate, codec = entry["camera_rate_x100"], entry["compression"]
        if geometry == "8K RAW":
            assert menu["sizes"][geometry] == menu["sizes"]["8K DCI"]
            assert entry["writer"] == "CRX" and codec in ("RAW", "RAW Light")
            geometry = "8K DCI"
            minutes = 60 if rate == 2997 else 0
        elif codec == "IPB":
            assert (entry["writer"], entry["audio_entry"], entry["quality"]) == ("MP4", "twos", 0)
            assert rate in (2398, 2400, 2500, 2997, 5000, 5994)
            minutes = 120 if rate <= 2997 else 60
        else:
            assert codec in ("IPB Light", "ALL-I")
            minutes = 0
        result.append([geometry, rate, codec, entry["nominal_Mbps"], minutes, 0])
    assert len(result) == 76 and len(menu["high_speed_all_i"]) == 6
    for hfr in menu["high_speed_all_i"]:
        assert hfr["capture_x100"] == hfr["file_x100"] * 4
        result.append([hfr["geometry"], hfr["capture_x100"], "ALL-I", None, 0, hfr["file_x100"]])
    assert len({tuple(m[:3]) for m in result}) == 82
    assert Counter((m[2], m[4]) for m in result if m[4]) == {
        ("IPB", 120): 17, ("IPB", 60): 6, ("RAW", 60): 1, ("RAW Light", 60): 1
    }
    return result


def build():
    menu = json.loads((HERE / "movie-kinds.json").read_bytes())
    sources = " · ".join(
        f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{title}</a>'
        for title, url in zip(("佳能规格与码率", "短片记录画质", "机型资料"), menu["canon_sources"], strict=True)
    )
    data = {"modes": modes(menu), "sizes": menu["sizes"]}
    return (PAGE.replace("@BUILD@", BUILD).replace("@SOURCES@", sources)
            .replace("@DATA@", json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")))


PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EOS R5 长录选档 · 2.2.1</title>
<style>
*{box-sizing:border-box}
:root{--ink:#172f39;--dim:#506571;--line:#d5e0e3;--paper:#fff;--accent:#006954;--soft:#ddf5ec;--warn:#8f420d;--warm:#fff0db}
body{margin:0;background:#f2f5f6;color:var(--ink);font:16px/1.6 "Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
main,header{width:min(1080px,94%);margin:auto}
header,.row{display:flex;align-items:center;justify-content:space-between;gap:.6rem;flex-wrap:wrap}
header{padding:2rem 0 1.25rem}
header span{color:var(--dim);font-size:.85rem}
h1,h2,h3,p,ul{margin:0}
h1{font-size:clamp(1.6rem,4vw,2.12rem);line-height:1.4}
h2{font-size:1.17rem}
h3{font-size:1rem}
a{color:var(--accent)}
p,ul{margin-top:.45rem}
ul{padding-left:1.3rem}
li+li{margin-top:.2rem}
small,.sub,footer{font-size:.88rem;color:var(--dim)}
.eyebrow{color:var(--accent);font-size:.8rem;font-weight:700;letter-spacing:.08em}
.panel{background:var(--paper);border:1px solid var(--line);border-radius:18px;padding:clamp(1rem,2.6vw,1.6rem);min-width:0}
.layout{display:grid;grid-template-columns:1fr 1fr;gap:1rem}
.fields{display:grid;grid-template-columns:1fr 1fr;gap:.75rem;margin:1rem 0}
.fields label{color:var(--dim);font-size:.88rem;min-width:0}
select,input,button{font:inherit;color:var(--ink);font-size:1rem}
select,input[type=number]{display:block;min-height:45px;width:100%;margin-top:.22rem;padding:.5rem;background:white;border:1px solid #a7babc;border-radius:9px}
input[type=checkbox]{width:1.15rem;height:1.15rem;accent-color:var(--accent);margin:.15rem .5rem 0 0;flex:none}
button{cursor:pointer;background:var(--accent);color:white;padding:.58rem .9rem;border:0;border-radius:9px;font-weight:600}
button:hover{filter:brightness(.93)}
:focus-visible{outline:3px solid #2389c4;outline-offset:2px}
button.link{padding:.25rem 0;background:transparent;color:var(--accent);font-size:.9rem}
.checks{margin-top:.85rem;padding-top:.75rem;border-top:1px solid var(--line)}
.checks label{display:flex;padding:.33rem 0;font-size:.94rem;line-height:1.48;cursor:pointer}
[hidden]{display:none!important}
.result{padding:0;overflow:hidden}
.hero{background:#10363c;color:white;padding:1.5rem}
.hero p{color:#d3e7ea;font-size:.91rem}
.hero .badge{color:#99f3d7;font-weight:600}
.hero.warn .badge{color:#ffd79d}
#duration{font-size:clamp(2rem,5vw,3.25rem);line-height:1.2;letter-spacing:-.025em;margin:.3rem 0;font-weight:650}
.detail{padding:1.25rem 1.5rem}
.note{background:#edf4f6;padding:.8rem 1rem;border-radius:12px;font-size:.92rem}
#advice{margin-top:1rem}
#fix{margin-top:.85rem}
.amount{font-size:1.65rem;font-weight:650;line-height:1.4}
.capacity{align-items:flex-end}
.capacity label{width:9rem;font-size:.87rem}
.good{color:var(--accent)}
.alert{color:var(--warn)}
#room{font-weight:600}
#evidence{margin-top:1rem;border-top:1px solid var(--line);padding-top:.8rem}
#lookup{margin-top:1rem}
.scroll{margin-top:1rem;overflow:auto;max-height:32rem}
table{border-spacing:0;border-collapse:separate;width:100%;text-align:center;white-space:nowrap;font-size:.91rem}
th,td{padding:.32rem .25rem;border-bottom:1px solid #e6edef}
th{background:#f1f6f7}
thead th{position:sticky;top:0;padding:.7rem .35rem;z-index:2}
tbody th{position:sticky;left:0;z-index:1;text-align:left;padding:0 .55rem;font-weight:500}
thead th:first-child{left:0;z-index:3}
td button{width:100%;color:var(--dim);background:#f0f3f5;font-size:.88rem;min-height:2.35rem;padding:.4rem .3rem}
td button.on{background:var(--soft);color:var(--accent)}
td button[aria-pressed=true]{box-shadow:inset 0 0 0 2px var(--ink)}
.legend{font-size:.87rem;color:var(--dim);margin-top:.5rem}
footer{padding:1.2rem .35rem 2rem}
@media(max-width:780px){
  .layout{grid-template-columns:1fr}
  header{padding:1.25rem 0 .9rem}
  .hero,.detail{padding:1.1rem}
  table{font-size:.84rem}
  .amount{font-size:1.32rem}
  .capacity label{width:7.5rem}
  .fields{gap:.6rem}
  .fields select{font-size:1rem;padding:.45rem .2rem}
}
@media(max-width:360px){.fields{grid-template-columns:1fr}}
</style>
</head>
<body>
<header>
  <div><div class="eyebrow">CANON EOS R5　/　2.2.1</div><h1>单文件长录选档</h1></div>
  <span>离线查询　·　实验版 @BUILD@…　·　<a href="#lookup">全部速查 ↓</a></span>
</header>
<main>
<noscript>请在浏览器里启用 JavaScript，再打开这份离线查询表。</noscript>
<div class="layout">
 <section class="panel" id="settings">
  <div class="row"><h2>核对录像设置</h2><button class="link" id="reset">还原 8K DCI 示例</button></div>
  <p class="sub">预选值仅供对照。页面不连接相机，也不会读取卡或改动菜单。</p>
  <div class="fields">
   <label>记录卡槽<select id="card"><option value="cf">① CFexpress</option><option value="sd">② SD / V90</option></select></label>
   <label>画幅与尺寸<select id="size"></select></label>
   <label>拍摄帧率<select id="rate"></select></label>
   <label>压缩方式<select id="codec"></select></label>
  </div>
  <div id="format" class="sub"></div>
  <div class="checks">
   <label><input type="checkbox" id="single" checked>标准单卡记录，关闭双卡同录与 RAW + MP4</label>
   <label id="clusterLabel"><input type="checkbox" id="cluster" checked>CFexpress 使用 exFAT，簇大小 512 KiB</label>
   <label><input type="checkbox" id="color" checked><span id="colorLabel"></span></label>
   <label id="pcmLabel"><input type="checkbox" id="pcm" checked>录音开启，音频压缩关闭，LPCM 48 kHz / 16 位双声道</label>
   <label id="normalLabel"><input type="checkbox" id="normal" checked>普通短片，关闭 HQ、裁切、延时短片及其他特殊模式</label>
  </div>
  <p class="sub">两卡可以同时插入。用 V90 启动时，把短片记录和回放都设为 ①。单卡指只向一张卡录像。</p>
 </section>
 <section class="panel result" aria-live="polite" aria-atomic="true">
  <div class="hero" id="hero">
   <div class="badge" id="status"></div>
   <h2 id="duration"></h2>
   <p id="selected"></p>
  </div>
  <div class="detail">
   <div id="budget">
    <div class="row capacity">
     <div><div class="sub">录满目标约需</div><div class="amount" id="estimate"></div></div>
     <label>可用空间（GB）<input id="available" type="number" inputmode="decimal" min="0" step="any" placeholder="选填"></label>
    </div>
    <p id="room" class="sub"></p>
    <p id="formula" class="sub"></p>
   </div>
   <div class="note" id="advice">
    <h3 id="adviceTitle"></h3>
    <ul id="steps"></ul>
    <button id="fix">预览推荐设置</button>
   </div>
   <p id="evidence" class="sub"></p>
  </div>
 </section>
</div>
<section class="panel" id="lookup">
 <div class="row"><h2>全部速查</h2><a href="#settings">回到选档 ↑</a></div>
 <p>按 ① CFexpress 且满足上方全部条件列出。76 个普通档里，23 个 IPB 标准档和 2 个 RAW 档有长录目标。另列 6 个高帧频档。</p>
 <p class="legend">点选任一档可查看详情，保留当前卡槽和勾选项。“无目标”表示本版不承诺延时。空格表示菜单无此组合。窄屏可横向滑动。</p>
 <div class="scroll" tabindex="0" role="region" aria-label="全部 82 个录像档位">
  <table>
   <thead><tr><th scope="col">尺寸 · 拍摄帧率</th><th scope="col">IPB 标准</th><th scope="col">IPB 轻</th><th scope="col">ALL-I</th><th scope="col">RAW 标准</th><th scope="col">RAW 轻</th></tr></thead>
   <tbody id="matrix"></tbody>
  </table>
 </div>
 <p class="sub">高帧频只计现场拍摄时间。100p、119.9p（约 119.88p）分别生成 25p、29.97p 四倍慢放文件，无声。4K HQ 和裁切没有独立长测结论。实际可选档位还受视频制式、镜头与存储卡规格限制。</p>
</section>
<footer>
 <p><strong>实录进展</strong>　本版 4K DCI 59.94p IPB 标准已录满一小时，机主确认自动停止和机内回放。8K DCI 29.97p IPB 标准已录至 1:06:32.655，两小时目标尚未验证。旧版 8K DCI 29.97p 标准 RAW 已通过一小时实录和回放。其余组合请按实验目标安排，注意供电、卡速和温度。</p>
 <p><strong>SD 旧版记录</strong>　FHD IPB 标准、LPCM 条件下，29.97p 实录 58 分 59 秒，59.94p 实录 51 分 48 秒，25p 目标 2 小时 04 分，尚未长测。这些结果分别来自此前的实验版。</p>
 <p>数据来自 R5 2.2.1 菜单清单 movie-kinds.json。以下参考资料需联网打开。@SOURCES@</p>
</footer>
</main>
<script>
"use strict";
const {modes,sizes} = @DATA@;
const names = {"IPB":"IPB 标准","IPB Light":"IPB 轻","ALL-I":"ALL-I","RAW":"RAW 标准","RAW Light":"RAW 轻"};
const geometries = ["8K DCI","8K UHD","4K DCI","4K UHD","FHD"];
const ids = ["single","cluster","color","pcm","normal"];
const byId = id => document.getElementById(id);
const write = (id,text) => {byId(id).textContent = text};
const fps = rate => rate===2400 ? "24.00p" : rate===11988 ? "119.9p" : (rate/100)+"p";
const title = m => m[0]+" · "+fps(m[1])+" · "+names[m[2]];
const rates = size => [...new Set(modes.filter(m=>m[0]===size).map(m=>m[1]))].sort((a,b)=>a-b);
const at = (size,rate,codec) => modes.find(m=>m[0]===size && m[1]===rate && m[2]===codec);
const buttons = new Map();
let current, recommendation, estimate;

function options(id,entries,value) {
  byId(id).replaceChildren(...entries.map(([key,label])=>new Option(label,key)));
  byId(id).value = value;
}

function selectMode(size,rate,codec) {
  const speeds = rates(size);
  if (!speeds.includes(rate)) rate = rate===2400 ? 2398 : rate===5000 || rate===10000 ? 2500 : 2997;
  const choices = Object.keys(names).filter(c=>at(size,rate,c));
  if (!choices.includes(codec)) codec = choices[0];
  current = at(size,rate,codec);
  byId("size").value = size;
  options("rate",speeds.map(n=>[n,fps(n)+(n>=10000?" 高帧频":"")]),rate);
  options("codec",choices.map(c=>[c,names[c]]),codec);
  for (const [m,b] of buttons) b.setAttribute("aria-pressed",String(current===m));
  update();
}

function suggest(m) {
  if (m[4]) return m;
  if (m[2].startsWith("RAW")) return at(m[0],2997,m[2]);
  return at(m[0],m[5] ? m[5]*2 : m[1],"IPB");
}

function room() {
  if (!estimate) return;
  const input = byId("available"), value = input.valueAsNumber;
  const margin = Math.ceil(estimate*1.1);
  let line = "建议留约 10% 余量，准备 "+margin+" GB 可用空间。", style = "sub";
  if (input.validity.badInput || value<0 || (!Number.isFinite(value) && input.value!=="")) {
    line = "请填入非负的可用空间。"; style = "alert";
  } else if (Number.isFinite(value)) {
    if (value<estimate) {
      line = "预计空间不足，距目标还差约 "+(Math.ceil((estimate-value)*10)/10).toFixed(1)+" GB。"; style = "alert";
    } else if (value<margin) {
      line = "接近预算，建议预留到 "+margin+" GB。"; style = "alert";
    } else {
      line = "按标称码率估算，空间够用并留有约 10% 以上余量。"; style = "good";
    }
  }
  byId("room").className = style;
  write("room",line);
}

function update() {
  const [size,rate,codec,mbps,minutes,slow] = current;
  const sd = byId("card").value==="sd", raw = codec.startsWith("RAW");
  const steps = [];
  byId("clusterLabel").hidden = sd;
  byId("normalLabel").hidden = Boolean(slow);
  byId("pcmLabel").hidden = Boolean(slow) || codec==="IPB Light";
  write("colorLabel",raw ? "Canon Log 和 HDR PQ 均关闭，单独录制 RAW" : "8 位 SDR，Canon Log 和 HDR PQ 均关闭");
  write("format",sizes[size].join(" × ")+"　·　"+(raw?"CRM":"MP4")+"　·　"+
    (slow?"无声慢放 "+fps(slow):rate===2500||rate===5000?"PAL":rate===2400?"24.00p 电影帧率":"NTSC"));
  recommendation = suggest(current);
  if (sd) steps.push("将短片记录、回放切换到 ① CFexpress，确认 exFAT 和 512 KiB 簇。");
  if (!byId("single").checked) steps.push("选择标准单卡记录，关闭双卡同录与 RAW + MP4。");
  if (!sd && !byId("cluster").checked) steps.push("使用已确认是 exFAT、512 KiB 簇的 CFexpress 卡。");
  if (!minutes) {
    if (slow) steps.push("高帧频原厂拍摄上限 7 分 29 秒。切换普通速度将失去四倍慢放。");
    if (raw) steps.push("两种 RAW 都只有 8K DCI 29.97p 有长录目标。若要保留当前帧率，可改用 IPB 标准。");
    steps.push("建议改用 "+title(recommendation)+"，目标 "+recommendation[4]/60+" 小时。");
  }
  if (!byId("color").checked) steps.push(raw?"关闭 Canon Log 和 HDR PQ。":"选择 8 位 SDR，关闭 Canon Log 和 HDR PQ。");
  if (!byId("pcm").checked || codec==="IPB Light" || slow) steps.push("确认开启录音并关闭音频压缩，使用 48 kHz、16 位双声道 LPCM。");
  if (!byId("normal").checked) steps.push("恢复普通短片，关闭 HQ、裁切和特殊录制功能。");
  const ok = steps.length===0;
  byId("hero").className = ok ? "hero" : "hero warn";
  write("status",ok?"符合实验条件　/　单文件目标":sd?"SD 卡　/　仅供查阅旧实验":"本版不承诺延时");
  write("duration",ok?minutes/60+" 小时":sd?"请查旧版记录":slow?"高帧频":"未满足条件");
  write("selected",(sd?"② SD":"① CFexpress")+"　·　"+title(current));
  byId("budget").hidden = !ok;
  estimate = ok ? (mbps+1.536)*minutes*60/8000 : 0;
  if (ok) {
    write("estimate",estimate.toFixed(1)+" GB");
    write("formula","按视频 "+mbps+" Mb/s 和 LPCM 1.536 Mb/s 估算。十进制 GB，未含封装开销与码率波动。");
    room();
    steps.push("核对机身显示的画幅、帧率、压缩方式和记录卡槽。");
    steps.push("确认供电、卡速和温度允许长录。拍摄后检查片尾画面和声音。");
  }
  write("adviceTitle",ok?"开录前再核对":"如何切换到长录档");
  byId("steps").replaceChildren(...steps.map(text=>{const li=document.createElement("li");li.textContent=text;return li}));
  byId("fix").hidden = ok;
  let note = "该组合仍待本版机身长测。普通短片若未启用延时，应按原厂 29 分 59 秒安排拍摄。";
  if (ok && size==="8K DCI" && rate===2997 && codec==="IPB") note = "本版单文件实录 1:06:32.655，已越过旧版 29:59 停点。尚未验证两小时自动停录。";
  if (ok && size==="4K DCI" && codec==="IPB" && rate===5994) note = "本版实录 1:00:00.063，单文件 105.11 GB，215,788 帧。机主确认自动停录和机内回放。仅对应本档。";
  if (raw && rate===2997) note = codec==="RAW"?"旧版标准 RAW 已实拍 1:00:00.130，自动停录并通过机内回放。本版未复测。":"旧版实拍满一小时的是标准 RAW，RAW 轻尚未完成机身长测。";
  if (slow) note = "拍摄 "+fps(rate)+"，文件 "+fps(slow)+"，慢放四倍且无声。请按现场拍摄时间安排。";
  if (sd) {
    const old = {2997:"旧版实录 58 分 59 秒",5994:"旧版实录 51 分 48 秒",2500:"旧版目标 2 小时 04 分，尚未长测"};
    note = size==="FHD" && codec==="IPB" && old[rate]
      ? "SD 卡 FHD IPB 标准、LPCM 条件下，"+old[rate]+"。本版不承诺相同时长。"
      : "SD 卡只保留此前 FHD 实验的参考记录。此档没有可用的 SD 长录结论。";
  }
  write("evidence",note);
}

function preview(mode) {
  if (byId("card").value!=="cf") byId("available").value="";
  byId("card").value="cf";
  for (const id of ids) byId(id).checked=true;
  selectMode(...mode);
}

for (const size of geometries) for (const rate of rates(size)) {
  const tr = document.createElement("tr"), th = document.createElement("th");
  th.scope="row"; th.textContent=size+" · "+fps(rate)+(rate>=10000?" 高帧频":"");
  tr.append(th);
  for (const codec of Object.keys(names)) {
    const td=document.createElement("td"), mode=at(size,rate,codec);
    if (mode) {
      const b=document.createElement("button");
      b.textContent=mode[4]?mode[4]/60+" 小时":"无目标";
      b.className=mode[4]?"on":"";
      b.setAttribute("aria-label",title(mode)+"，"+b.textContent);
      b.onclick=()=>{selectMode(...mode);byId("size").focus();byId("settings").scrollIntoView()};
      buttons.set(mode,b);
      td.append(b);
    }
    tr.append(td);
  }
  byId("matrix").append(tr);
}
options("size",geometries.map(g=>[g,g]),"8K DCI");
for (const id of ["size","rate","codec"]) byId(id).onchange=()=>selectMode(byId("size").value,Number(byId("rate").value),byId("codec").value);
for (const id of ids) byId(id).onchange=update;
byId("card").onchange=()=>{byId("available").value="";update()};
byId("available").oninput=room;
byId("fix").onclick=()=>preview(recommendation);
byId("reset").onclick=()=>{byId("available").value="";preview(at("8K DCI",2997,"IPB"))};
byId("reset").onclick();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check the saved guide without writing it.")
    args = parser.parse_args()
    payload = build().encode("utf-8")
    if args.check:
        if OUT.read_text(encoding="utf-8") != payload.decode("utf-8"):
            raise SystemExit("Guide is out of date. Run mode_guide.py to refresh it.")
    else:
        OUT.write_bytes(payload)
    print(f"{OUT.name}: 76 ordinary + 6 HFR combinations, 25 CFexpress targets")
