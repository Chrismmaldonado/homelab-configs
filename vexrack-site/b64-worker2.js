const fs = require('fs'), p = require('path');
const b = fs.readFileSync(p.join(__dirname, 'worker.js')).toString('base64');
fs.writeFileSync(p.join(__dirname, '.deploy', 'worker_wrapped.b64'), b.replace(/(.{1800})/g, '$1\n'));
console.log(b.length);
