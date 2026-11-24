/* 注入 P 数组 → 生成最终 HTML；语法 + DOM 桩验证；从 HTML 反解 P 导出 CSV 与合并核验清单。 */
const fs = require('fs');
const path = require('path');

const DIR = '/Users/yishuaicai/mywork/mrbtp-demo/outputs/research/tro_multirobot_bt';
const R = (f) => fs.readFileSync(path.join(DIR, f), 'utf8');

const part1 = R('part1.html');
const pArray = R('p_array.js').trim();
let part2 = R('part2.html');
if (!part2.includes('/*__P_ARRAY__*/')) throw new Error('placeholder missing');
part2 = part2.replace('/*__P_ARRAY__*/', pArray);
const html = part1 + part2;
const htmlPath = path.join(DIR, 'TRO_multirobot_BT_survey.html');
fs.writeFileSync(htmlPath, html, 'utf8');
console.log('HTML bytes:', Buffer.byteLength(html), 'lines:', html.split('\n').length);

/* 1) 从最终 HTML 反解 P */
const m = html.match(/const P=(\[[\s\S]*?\]);\nvar S=/);
if (!m) throw new Error('cannot extract P array from final HTML');
const P = JSON.parse(m[1]);
console.log('P entries:', P.length, '| TRO:', P.filter(p => p.tr === 'TRO').length,
  '| TRO-EA:', P.filter(p => p.tr === 'TRO-EA').length,
  '| RAL:', P.filter(p => p.tr === 'RAL').length,
  '| OTHER:', P.filter(p => p.tr === 'OTHER').length);

/* 2) JS 语法检查（不执行） */
const script = html.slice(html.lastIndexOf('<script>') + 8, html.lastIndexOf('</script>'));
new Function(script);
console.log('JS syntax: OK');

/* 3) DOM 桩执行，确认 init()/render() 不抛错且行数 = 条目数 */
const els = {};
function mk() {
  return { value: '', innerHTML: '', textContent: '', style: {},
    addEventListener() {}, getAttribute() { return null; }, setAttribute() {},
    querySelectorAll() { return []; } };
}
global.document = {
  getElementById(id) { return els[id] || (els[id] = mk()); },
  querySelectorAll() { return []; },
  createElement() { return mk(); }
};
new Function(script)();
const rows = (els.tb.innerHTML.match(/<tr>/g) || []).length;
console.log('render() rows:', rows, '| expected:', P.length, rows === P.length ? 'OK' : 'MISMATCH');
if (rows !== P.length) throw new Error('render row count mismatch');
if (!/显示 <b>/.test(els.count.innerHTML)) throw new Error('count label missing');
console.log('count label:', els.count.innerHTML.replace(/<[^>]+>/g, ''));

/* 4) CSV（BOM + 双引号转义，可直接导入 Excel / Zotero） */
const headers = ['年份', '标题', '作者', 'venue/卷期页', '口径', '类别', '架构标签',
  '是否多机器人', '是否真机', '一句话贡献', '证据URL', '核实状态'];
const q = (v) => '"' + String(v == null ? '' : v).replace(/"/g, '""') + '"';
const lines = [headers.map(q).join(',')];
for (const p of P) {
  lines.push([p.y || '待核实', p.t, p.a, p.v, p.tr, p.c, p.ar, p.mr, p.em, p.n, p.u, p.f].map(q).join(','));
}
fs.writeFileSync(path.join(DIR, '文献总表.csv'), '\uFEFF' + lines.join('\r\n') + '\r\n', 'utf8');
console.log('CSV rows:', P.length, 'bytes:', Buffer.byteLength(fs.readFileSync(path.join(DIR, '文献总表.csv'), 'utf8')));

/* 5) 合并核验清单（四册 + 主 agent 回源附件） */
const sections = [
  ['01_classic.md', '第一册｜理论根基与奠基'],
  ['02a_recent_org.md', '第二册 A｜T-RO 近期机制（2021–2026）'],
  ['02b_recent_eval.md', '第二册 B｜BT×多机 / 生成验证 / 评测'],
  ['03_embodied.md', '第三册｜应用域专项：竞品、真机、三档判定与数值走读'],
  ['arxiv_verification.md', '附件 A｜arXiv 官方 API 一手核验表（15 个高风险编号）'],
  ['tro_crossref_candidates.md', '附件 B｜Crossref 全量 T-RO 题录候选清单（3333 条分母）'],
];
let md = '# 调研核验清单 · T-RO 多机器人行为树 / 行为规划\n\n';
md += '生成日期 2026-11-10。四册分册由并行检索线落盘，附件由主 agent 回源核验生成。\n\n';
md += '## 目录\n\n';
sections.forEach(([f, t], i) => { md += `${i + 1}. ${t}（源文件 \`${f}\`)\n`; });
md += '\n> 口径：[TRO] 正刊 / [TRO-EA] Early Access / [RAL] Robotics and Automation Letters / [OTHER] 其它 venue 与预印本。\n\n';
for (const [f, t] of sections) {
  md += '\n---\n\n## ' + t + '\n\n';
  md += R(f).trim() + '\n';
}
fs.writeFileSync(path.join(DIR, '调研核验清单_四册合并.md'), md, 'utf8');
console.log('merged md bytes:', Buffer.byteLength(md));
