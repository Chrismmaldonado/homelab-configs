const fs = require("fs");
const d = "C:\\Users\\chris\\homelab-configs\\vexrack-site\\.deploy\\";
const b = fs.readFileSync(d + "logo512.b64", "utf8").trim();
const size = 1400;
const n = Math.ceil(b.length / size);
for (let i = 0; i < n; i++) {
  fs.writeFileSync(d + "ltmp_" + i, b.slice(i * size, (i + 1) * size), "utf8");
}
console.log("total", b.length, "chunk size", size, "count", n);
for (let i = 0; i < n; i++) console.log("ltmp_" + i, b.slice(i * size, (i + 1) * size).length);
