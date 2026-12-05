const fs = require('fs'), p = require('path');
fs.writeFileSync(p.join(__dirname, '.deploy', 'worker.b64'), fs.readFileSync(p.join(__dirname, 'worker.js')).toString('base64'));
console.log('ok');
