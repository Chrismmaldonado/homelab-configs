const fs = require('fs'), p = require('path');
const d = p.join(__dirname, '.deploy');
// Split each page b64 into 4 roughly-equal parts; logo into 6.
const split = (b64, n) => {
  const sz = Math.ceil(b64.length / n), out = [];
  for (let i = 0; i < n; i++) out.push(b64.slice(i * sz, (i + 1) * sz));
  return out;
};
for (const f of ['index', 'contact', 'portal', 'privacy', 'terms']) {
  const parts = split(fs.readFileSync(p.join(d, f + '_gz.b64'), 'utf8'), 4);
  parts.forEach((v, i) => fs.writeFileSync(p.join(d, f + '_gz_' + i + '.b64'), v));
}
const logo = fs.readFileSync(p.join(d, 'vexrack_logo_jpg.b64'), 'utf8');
split(logo, 6).forEach((v, i) => fs.writeFileSync(p.join(d, 'vexrack_logo_jpg_' + i + '.b64'), v));
console.log('done');
