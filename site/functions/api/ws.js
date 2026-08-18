const HEADERS = {
  "Content-Type": "application/json; charset=utf-8",
  "Cache-Control": "no-store, no-cache, must-revalidate",
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, OPTIONS",
};

const STABLE = "wss://terminal.dobasmp.net";

export async function onRequest(context) {
  if (context.request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: HEADERS });
  }
  if (context.request.method !== "GET") {
    return new Response(JSON.stringify({ error: "method not allowed" }), {
      status: 405,
      headers: HEADERS,
    });
  }

  const envUrl = context.env.WS_URL || "";
  const url = (envUrl.includes("trycloudflare.com") || !envUrl) ? STABLE : envUrl;
  const fallbacks = [STABLE];
  if (context.env.WS_FALLBACK_URL) fallbacks.push(context.env.WS_FALLBACK_URL);

  const body = {
    url,
    fallbacks: [...new Set(fallbacks.filter(Boolean))],
    source: "pages-api",
    updatedAt: context.env.WS_UPDATED_AT || null,
  };

  return new Response(JSON.stringify(body), { status: 200, headers: HEADERS });
}
