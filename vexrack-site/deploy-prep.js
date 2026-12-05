const fs = require('fs'), z = require('zlib'), p = require('path');
const d = __dirname;
const out = p.join(d, '.deploy');
fs.mkdirSync(out, { recursive: true });
for (const f of ['index', 'contact', 'portal', 'privacy', 'terms']) {
  const gz = z.gzipSync(fs.readFileSync(p.join(d, f + '.html')), { level: 9 });
  fs.writeFileSync(p.join(out, f + '_gz.b64'), gz.toString('base64'));
  console.log(f, gz.length);
}
const logo = fs.readFileSync(p.join(d, 'assets', 'vexrack-logo-square.jpg'));
fs.writeFileSync(p.join(out, 'vexrack_logo_jpg.b64'), logo.toString('base64'));
console.log('logo', logo.length);
