const fs = require('fs'), p = require('path');
const d = p.join(__dirname, '.deploy');
fs.writeFileSync(p.join(d, 'logo512.b64'), fs.readFileSync(p.join(d, 'logo512.jpg')).toString('base64'));
console.log('ok');
