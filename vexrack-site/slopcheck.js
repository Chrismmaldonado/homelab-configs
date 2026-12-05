// One-shot MCP client for mcp-ai-slop-checker over stdio.
// Usage: node slopcheck.js <file-with-text>
const { spawn } = require("child_process");
const fs = require("fs");

const text = fs.readFileSync(process.argv[2], "utf8");
const npx = "C:\\Users\\chris\\AppData\\Local\\hermes\\node\\npx.cmd";
const proc = spawn(npx, ["-y", "github:parweb/mcp-ai-slop-checker"], { stdio: ["pipe", "pipe", "pipe"], shell: true });

let buf = "";
const pending = new Map();
let idc = 0;

function send(method, params) {
  const id = ++idc;
  proc.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
  return new Promise((resolve) => pending.set(id, resolve));
}

proc.stdout.on("data", (d) => {
  buf += d.toString();
  let idx;
  while ((idx = buf.indexOf("\n")) >= 0) {
    const line = buf.slice(0, idx).trim();
    buf = buf.slice(idx + 1);
    if (!line) continue;
    try {
      const msg = JSON.parse(line);
      if (msg.id && pending.has(msg.id)) {
        pending.get(msg.id)(msg);
        pending.delete(msg.id);
      }
    } catch {}
  }
});

proc.stderr.on("data", () => {});

(async () => {
  const deadline = Date.now() + 60000;
  let init;
  while (Date.now() < deadline) {
    try {
      init = await Promise.race([
        send("initialize", {
          protocolVersion: "2024-11-05",
          capabilities: {},
          clientInfo: { name: "slopcheck-cli", version: "1.0" },
        }),
        new Promise((_, rej) => setTimeout(() => rej(new Error("timeout")), 15000)),
      ]);
      break;
    } catch {
      await new Promise((r) => setTimeout(r, 3000));
    }
  }
  if (!init) { console.log("INIT FAILED"); process.exit(1); }
  proc.stdin.write(JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }) + "\n");
  const tools = await send("tools/list", {});
  const names = (tools.result.tools || []).map((t) => t.name);
  console.error("tools:", names.join(","));
  const tool = tools.result.tools[0];
  const argKey = Object.keys(tool.inputSchema.properties || { text: {} })[0] || "text";
  const res = await send("tools/call", { name: tool.name, arguments: { [argKey]: text } });
  for (const c of res.result.content || []) {
    if (c.text) console.log(c.text);
  }
  proc.kill();
  process.exit(0);
})();
