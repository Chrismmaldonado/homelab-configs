const fs = require("fs");
const d = "C:\\Users\\chris\\homelab-configs\\vexrack-site\\.deploy\\";
const files = fs.readdirSync(d).filter((f) => /logo/i.test(f));
console.log("files:", files);
for (const f of files) {
  const b = fs.readFileSync(d + f, "utf8").trim();
  const buf = Buffer.from(b, "base64");
  console.log(f, b.length, "chars ->", buf.length, "bytes magic", buf.slice(0, 3).toString("hex"));
}
