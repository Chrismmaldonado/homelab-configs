/**
 * Cloudflare Email Worker: receive routed mail, POST raw MIME to home ingest
 * over orange-cloud HTTPS (origin IP never published in public DNS).
 */
export default {
  async email(message, env, ctx) {
    const url = env.INGEST_URL;
    const token = env.INGEST_TOKEN;
    if (!url || !token) {
      message.setReject("Ingest not configured");
      return;
    }

    const raw = await new Response(message.raw).arrayBuffer();
    const bytes = new Uint8Array(raw);
    let bin = "";
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    const rawBase64 = btoa(bin);

    const res = await fetch(url, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        "X-Envelope-From": message.from || "",
        "X-Envelope-To": message.to || "",
      },
      body: JSON.stringify({
        from: message.from,
        to: message.to,
        subject: message.headers.get("subject") || "",
        rawBase64,
      }),
    });

    if (!res.ok) {
      const text = await res.text();
      console.error(`ingest failed ${res.status}: ${text}`);
      // Fallback so mail is not lost while debugging.
      if (env.FALLBACK_EMAIL) {
        await message.forward(env.FALLBACK_EMAIL);
        return;
      }
      message.setReject(`Ingest failed (${res.status})`);
      return;
    }
  },
};
