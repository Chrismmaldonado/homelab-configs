const fs = require("fs");
const d = "C:\\Users\\chris\\homelab-configs\\vexrack-site\\.deploy\\";
for (const n of [0, 1]) {
  const b = fs.readFileSync(d + "ltmp_" + n, "utf8");
  fs.writeFileSync(d + "ltmp_" + n + "a", b.slice(0, 700), "utf8");
  fs.writeFileSync(d + "ltmp_" + n + "b", b.slice(700), "utf8");
  console.log(n, b.length, "->", b.slice(0, 700).length, b.slice(700).length);
}
