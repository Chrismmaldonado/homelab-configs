const fs = require('fs'), p = require('path');
const lines = fs.readFileSync(p.join(__dirname, '.deploy', 'worker_wrapped.b64'), 'utf8').replace(/\r/g, '').split('\n').filter(l => l.length);
lines.forEach((l, i) => fs.writeFileSync(p.join(__dirname, '.deploy', 'wtmp_' + i), l));
console.log(lines.length + ' chunks, total ' + lines.join('').length);
