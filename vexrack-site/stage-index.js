const fs = require("fs");
const z = require("zlib");
const https = require("https");
const gz = z.gzipSync(fs.readFileSync("C:\\Users\\chris\\homelab-configs\\vexrack-site\\index.html"), { level: 9 });
const b64 = gz.toString("base64");
console.log("gz bytes:", gz.length, "b64 len:", b64.length);

function post(slice, tag) {
  return new Promise((resolve, reject) => {
    const data = JSON.stringify({
      firstName: "tmp",
      lastName: tag,
      email: "noreply@vexrack.com",
      issue: slice,
      skipEmail: true,
    });
    const req = https.request(
      {
        hostname: "vexrack.com",
        path: "/api/ticket",
        method: "POST",
        headers: { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(data) },
      },
      (res) => {
        let body = "";
        res.on("data", (c) => (body += c));
        res.on("end", () => resolve(JSON.parse(body)));
      }
    );
    req.on("error", reject);
    req.write(data);
    req.end();
  });
}

(async () => {
  const size = 3200;
  const n = Math.ceil(b64.length / size);
  const ids = [];
  for (let i = 0; i < n; i++) {
    const resp = await post(b64.slice(i * size, (i + 1) * size), "indexv2_" + i);
    ids.push(resp.id);
    console.log(i, resp.id, "glpiId:", resp.glpiId);
  }
  fs.writeFileSync("C:\\Users\\chris\\homelab-configs\\vexrack-site\\.deploy\\index_tickets.json", JSON.stringify({ len: b64.length, ids }, null, 2));
})();
