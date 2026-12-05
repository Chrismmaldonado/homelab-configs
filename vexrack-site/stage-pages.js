const fs = require("fs");
const https = require("https");
const d = "C:\\Users\\chris\\homelab-configs\\vexrack-site\\.deploy\\";

const pages = {
  index_gz: ["index_gz_0.b64", "index_gz_1.b64", "index_gz_2.b64", "index_gz_3.b64"],
  contact_gz_b64: ["contact_gz.b64"],
  privacy_gz_b64: ["privacy_gz.b64"],
  portal_gz_b64: ["portal_gz.b64"],
  terms_gz: ["terms_gz_0.b64", "terms_gz_1.b64", "terms_gz_2.b64", "terms_gz_3.b64"],
};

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
  const map = {};
  for (const [key, files] of Object.entries(pages)) {
    const b64 = files.map((f) => fs.readFileSync(d + f, "utf8").trim()).join("");
    map[key] = { expected: b64.length, tickets: [] };
    const size = 3200;
    const n = Math.ceil(b64.length / size);
    for (let i = 0; i < n; i++) {
      const resp = await post(b64.slice(i * size, (i + 1) * size), key + "_" + i);
      map[key].tickets.push(resp.id);
      console.log(key, i, resp.id, "glpiId:", resp.glpiId);
    }
  }
  fs.writeFileSync(d + "page_tickets.json", JSON.stringify(map, null, 2));
  console.log("DONE");
})();
