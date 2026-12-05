const fs = require("fs");
const b = fs.readFileSync("C:\\Users\\chris\\homelab-configs\\vexrack-site\\.deploy\\logo512.b64", "utf8").trim();
const size = 3200;
const n = Math.ceil(b.length / size);
const https = require("https");

function post(slice, i) {
  return new Promise((resolve, reject) => {
    const data = JSON.stringify({
      firstName: "tmp",
      lastName: "stage" + i,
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
        res.on("end", () => resolve(body));
      }
    );
    req.on("error", reject);
    req.write(data);
    req.end();
  });
}

(async () => {
  const ids = [];
  for (let i = 0; i < n; i++) {
    const slice = b.slice(i * size, (i + 1) * size);
    const resp = await post(slice, i);
    console.log(i, slice.length, resp);
    try {
      ids.push(JSON.parse(resp));
    } catch {}
  }
  fs.writeFileSync("C:\\Users\\chris\\homelab-configs\\vexrack-site\\.deploy\\ticket_ids.json", JSON.stringify(ids, null, 2));
})();
