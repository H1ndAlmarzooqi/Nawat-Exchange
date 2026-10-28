const { chromium } = require('playwright');
const fs = require('fs'); const path = require('path');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  await p.setContent('<html><body></body></html>');
  await p.addScriptTag({ path: 'node_modules/mermaid/dist/mermaid.min.js' });
  await p.evaluate(() => mermaid.initialize({ startOnLoad: false, theme: 'neutral', fontFamily: 'Helvetica, Arial, sans-serif',
     flowchart: { htmlLabels: true, curve: 'basis', wrappingWidth: 260 }, sequence: { wrap: true, width: 170 } }));
  fs.mkdirSync('svg', { recursive: true });
  for (const f of fs.readdirSync('src').filter(f => f.endsWith('.mmd'))) {
    const code = fs.readFileSync(path.join('src', f), 'utf8');
    try {
      const svg = await p.evaluate(async ([id, c]) => (await mermaid.render(id, c)).svg, ['d_' + f.replace(/\W/g, '_'), code]);
      fs.writeFileSync(path.join('svg', f.replace('.mmd', '.svg')), svg); console.log('ok', f);
    } catch (e) { console.log('ERR', f, String(e).slice(0, 300)); }
  }
  await b.close();
})();
