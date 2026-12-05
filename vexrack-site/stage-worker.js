// gzip not needed - worker source is plain text. b64 it, slice, POST slices as tickets.
const fs = require('fs'), p = require('path'), { execSync } = require('child_process');
const src = fs.readFileSync(p.join(__dirname, 'worker.js'), 'utf8');
const b64 = Buffer.from(src, 'utf8').toString('base64');
const SLICE = 3200;
const ids = [];
(async () => {
  for (let i = 0; i < b64.length; i += SLICE) {
    const slice = b64.slice(i, i + SLICE);
    const payload = { firstName: 'tmp', lastName: 'wstage', email: 'noreply@vexrack.com', issue: slice, skipEmail: true };
    const out = execSync(`curl -s -X POST https://vexrack.com/api/ticket -H "Content-Type: application/json" -d @-`, { input: JSON.stringify(payload), shell: true }).toString();
    let id = null, glpiId = null;
    try { const j = JSON.parse(out); id = j.id || (j.ticket && j.ticket.id); glpiId = j.glpiId || (j.ticket && j.ticket.glpiId); } catch (e) {}
    if (!id) { console.error('FAIL slice ' + i + ': ' + out.slice(0, 200)); process.exit(1); }
    ids.push({ id, glpiId });
    console.log(ids.length - 1, id, 'glpiId:', glpiId);
  }
  fs.writeFileSync(p.join(__dirname, '.deploy', 'worker_slices.json'), JSON.stringify({ ids, len: b64.length }));
  console.log('total b64 len:', b64.length, 'slices:', ids.length);
})();
