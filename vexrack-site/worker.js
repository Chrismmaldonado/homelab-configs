const TICKET_TO = "contact@vexrack.com";
const INGEST_URL = "https://ingest.chrismaldonado.net/p";
const GLPI_TICKET_URL_DEFAULT = "https://ingest.chrismaldonado.net/ticket";

const HTML_HEADERS = {
  "content-type": "text/html;charset=UTF-8",
  "cache-control": "public, max-age=60",
  "x-content-type-options": "nosniff",
  "referrer-policy": "strict-origin-when-cross-origin",
  "x-frame-options": "DENY",
  "content-security-policy":
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://challenges.cloudflare.com; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self' https://formsubmit.co https://challenges.cloudflare.com; frame-src https://challenges.cloudflare.com; base-uri 'self'; form-action 'self' https://formsubmit.co; frame-ancestors 'none'; upgrade-insecure-requests",
  "strict-transport-security": "max-age=63072000; includeSubDomains; preload",
};

const SITEMAP_XML = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://vexrack.com/</loc></url>
  <url><loc>https://vexrack.com/contact</loc></url>
  <url><loc>https://vexrack.com/privacy</loc></url>
  <url><loc>https://vexrack.com/terms</loc></url>
</urlset>
`;

const ROBOTS_TXT = `User-agent: *
Allow: /

Sitemap: https://vexrack.com/sitemap.xml
`;

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "content-type": "application/json;charset=UTF-8",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
      "strict-transport-security": "max-age=63072000; includeSubDomains; preload",
    },
  });
}

async function verifyTurnstile(token, request, env) {
  const secret = (env.TURNSTILE_SECRET || "").trim();
  if (!secret) return { ok: false, reason: "not-configured" };
  if (!token || typeof token !== "string" || token.length > 2048) return { ok: false, reason: "missing-token" };
  try {
    const res = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        secret,
        response: token,
        remoteip: request.headers.get("cf-connecting-ip") || undefined,
      }),
    });
    const data = await res.json();
    return { ok: !!data.success, reason: data.success ? "ok" : "failed" };
  } catch {
    return { ok: false, reason: "verify-error" };
  }
}

async function bumpRate(env, key, ttl) {
  const cur = parseInt((await env.SITE.get(key)) || "0", 10) || 0;
  await env.SITE.put(key, String(cur + 1), { expirationTtl: ttl });
  return cur + 1;
}

async function htmlFromB64(b64) {
  const bin = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  const stream = new Response(bin).body.pipeThrough(new DecompressionStream("gzip"));
  return new Response(stream, { headers: HTML_HEADERS });
}

async function handlePortalRegister(request, env) {
  let body;
  try {
    body = await request.json();
  } catch {
    return json({ error: "invalid json" }, 400);
  }
  if (!body || typeof body !== "object") return json({ error: "invalid json" }, 400);
  if (String(body.company || "").trim()) return json({ ok: true });

  const ip = String(request.headers.get("cf-connecting-ip") || "unknown").trim();
  const dayStamp = new Date().toISOString().slice(0, 10);
  const burst = await bumpRate(env, "rl:pburst:" + ip, 300);
  const ipDay = await bumpRate(env, "rl:pipd:" + ip + ":" + dayStamp, 60 * 60 * 24);
  if (burst > 2 || ipDay > 5) {
    return json({ error: "Too many attempts. Please call or text us instead: 515-329-6694" }, 429);
  }

  const url = (env.GLPI_TICKET_URL || GLPI_TICKET_URL_DEFAULT || "").trim().replace(/\/$/, "");
  const token = (env.GLPI_TICKET_TOKEN || "").trim();
  if (!url || !token) {
    return json({ error: "portal register not configured" }, 503);
  }
  const registerUrl = url.endsWith("/ticket") ? url + "/register" : url + "/ticket/register";

  try {
    const res = await fetch(registerUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        Authorization: "Bearer " + token,
      },
      body: JSON.stringify({
        firstName: body.firstName,
        lastName: body.lastName,
        email: body.email,
        phone: body.phone,
        username: body.username,
        password: body.password,
        company: body.company || "",
      }),
    });
    const text = await res.text();
    let parsed = null;
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
    if (!res.ok || !parsed || !parsed.ok) {
      return json(
        {
          error: String((parsed && (parsed.error || parsed.detail)) || text).slice(0, 300),
        },
        res.status >= 400 && res.status < 600 ? res.status : 502
      );
    }
    return json({
      ok: true,
      username: parsed.username,
      portal: parsed.portal || "https://support.vexrack.com",
    });
  } catch (err) {
    return json({ error: String(err && err.message || err).slice(0, 300) }, 502);
  }
}

async function sendToGlpi(ticket, env) {
  const url = (env.GLPI_TICKET_URL || GLPI_TICKET_URL_DEFAULT || "").trim();
  const token = (env.GLPI_TICKET_TOKEN || "").trim();
  if (!url || !token) {
    return { ok: false, detail: "GLPI_TICKET_URL/TOKEN not configured" };
  }
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        Authorization: "Bearer " + token,
      },
      body: JSON.stringify({
        id: ticket.id,
        firstName: ticket.firstName,
        lastName: ticket.lastName,
        phone: ticket.phone,
        email: ticket.email,
        issue: ticket.issue,
      }),
    });
    const text = await res.text();
    let parsed = null;
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
    if (!res.ok || !parsed || !parsed.ok) {
      return {
        ok: false,
        detail: String((parsed && (parsed.detail || parsed.error)) || text).slice(0, 500),
      };
    }
    return { ok: true, glpi_id: parsed.glpi_id || null, account: parsed.account || null };
  } catch (err) {
    return { ok: false, detail: String(err && err.message || err).slice(0, 500) };
  }
}

function autoResponseText() {
  // Central time, hours-aware auto reply body for the customer
  let day = 0, hour = 0;
  try {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: "America/Chicago",
      weekday: "short",
      hour: "numeric",
      hour12: false,
    }).formatToParts(new Date());
    const wd = parts.find((x) => x.type === "weekday").value;
    hour = parseInt(parts.find((x) => x.type === "hour").value, 10);
    day = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 }[wd] ?? 0;
  } catch {}
  const inHours = (day === 6 || day === 0 || day === 1) && hour >= 9 && hour < 18;
  if (inHours) {
    return "Thanks for reaching out to Vexrack IT. Your request is in and I have everything I need.\n\nI will get back to you within 24 hours. If it is urgent, text or call 515-329-6694.";
  }
  return "Thanks for reaching out to Vexrack IT. Your request is in.\n\nFor a quicker reply, text 515-329-6694. Just so you know: bench work and pickups happen Saturday through Monday, 9 AM to 6 PM, so you will hear from me then at the latest.";
}

function escHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function signatureHtml() {
  return '<table cellpadding="0" cellspacing="0" border="0" style="margin-top:28px"><tr>'
    + '<td style="vertical-align:middle;padding-right:14px">'
    + '<img src="https://vexrack.com/assets/vexrack-logo-square.jpg" width="72" height="72" alt="Vexrack IT" style="display:block;border-radius:10px">'
    + '</td>'
    + '<td style="vertical-align:middle;font-family:Arial,Helvetica,sans-serif;font-size:13px;line-height:1.55;color:#3a3a3a;border-left:3px solid #14b8a6;padding-left:14px">'
    + '<span style="font-size:15px;font-weight:bold;color:#111">Chris Maldonado</span><br>'
    + 'Owner and Lead Technician, Vexrack IT<br>'
    + '<a href="tel:+15153296694" style="color:#0d9488;text-decoration:none">515-329-6694</a>'
    + ' &nbsp;|&nbsp; <a href="https://vexrack.com" style="color:#0d9488;text-decoration:none">vexrack.com</a><br>'
    + '<span style="color:#777">Service hours: Saturday - Monday, 9 AM - 6 PM</span><br>'
    + '<span style="color:#777">Radcliffe, Iowa - serving Hardin County and nearby towns</span>'
    + '</td></tr></table>';
}

function signatureText() {
  return "Chris Maldonado\nOwner and Lead Technician, Vexrack IT\n515-329-6694 | vexrack.com\nService hours: Saturday - Monday, 9 AM - 6 PM\nRadcliffe, Iowa - serving Hardin County and nearby towns";
}

async function sendCustomerReply(ticket, env) {
  if (!ticket.email) return { sent: false, reason: "no email" };
  const key = (env.RESEND_API_KEY || "").trim();
  if (!key) return { sent: false, reason: "RESEND_API_KEY not configured" };
  const firstName = String(ticket.firstName || "").trim() || "there";
  const bodyText = autoResponseText();
  const refLine = "Your ticket reference: " + ticket.id;
  var credsText = "";
  var credsHtml = "";
  var nl = "";
  if (ticket.account && ticket.account.created && ticket.account.password) {
    credsText = `

Your customer portal account is ready, so you can follow this ticket online:
Portal: ${ticket.account.portal}
Username: ${ticket.account.username}
Temporary password: ${ticket.account.password}
After signing in, please change your password in your account preferences.`;    credsHtml = '<div style="margin:0 0 14px;padding:12px 14px;border:1px solid #d9e6e3;border-radius:8px;background:#f2faf8">' + nl      + '<p style="margin:0 0 8px"><strong>Your customer portal account is ready</strong>, so you can follow this ticket online:</p>' + nl      + '<p style="margin:0 0 2px">Portal: <a href="https://support.vexrack.com">support.vexrack.com</a></p>' + nl      + '<p style="margin:0 0 2px">Username: <strong>' + escHtml(ticket.account.username) + '</strong></p>' + nl      + '<p style="margin:0 0 8px">Temporary password: <strong>' + escHtml(ticket.account.password) + '</strong></p>' + nl      + '<p style="margin:0;font-size:12px;color:#666">After signing in, please change your password in your account preferences.</p>' + nl      + '</div>';
  } else if (ticket.account && ticket.account.existing) {
    credsText = `

You can follow this ticket in your customer portal: https://support.vexrack.com`;    credsHtml = '<p style="margin:0 0 14px">You can follow this ticket in your customer portal: <a href="https://support.vexrack.com">support.vexrack.com</a></p>';
  }
  const text = "Hi " + firstName + ",\n\n" + bodyText + credsText + "\n\n" + refLine + "\n\n" + signatureText() + "\n";
  const paras = bodyText.split("\n\n").map((p) => '<p style="margin:0 0 14px">' + escHtml(p).replace(/\n/g, "<br>") + "</p>").join("");
  const html = '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.6;color:#222;max-width:560px">'
    + '<p style="margin:0 0 14px">Hi ' + escHtml(firstName) + ",</p>"
    + paras
    + credsHtml
    + '<p style="margin:0 0 6px;font-size:12px;color:#888">' + escHtml(refLine) + "</p>"
    + signatureHtml()
    + "</div>";
  try {
    const res = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + key,
      },
      body: JSON.stringify({
        from: "Vexrack IT <contact@vexrack.com>",
        to: [ticket.email],
        reply_to: "contact@vexrack.com",
        subject: "Got your request - Vexrack IT",
        text,
        html,
      }),
    });
    if (!res.ok) {
      const detail = await res.text();
      return { sent: false, reason: detail.slice(0, 300) };
    }
    return { sent: true };
  } catch (err) {
    return { sent: false, reason: String(err && err.message || err).slice(0, 300) };
  }
}

async function sendOwnerNotify(ticket, mailBody, env) {
  const key = (env.RESEND_API_KEY || "").trim();
  if (!key) return { emailed: false, via: "resend", detail: "RESEND_API_KEY not configured" };
  const subject = "Vexrack ticket from " + ticket.firstName + " " + ticket.lastName + " [" + ticket.id + "]";
  const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const rows = [
    ["Name", ticket.firstName + " " + ticket.lastName],
    ["Email", ticket.email || "(none)"],
    ["Phone", ticket.phone || "(none)"],
    ["Service type", ticket.serviceType || "(not set)"],
    ticket.glpiId ? ["GLPI", "#" + ticket.glpiId] : null,
  ].filter(Boolean).map((r) => "<p style=\"margin:0 0 4px\"><strong>" + r[0] + ":</strong> " + esc(r[1]) + "</p>").join("");
  const html = "<div style=\"font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#222\">"
    + "<h3 style=\"margin:0 0 10px\">New ticket: " + esc(ticket.id) + "</h3>"
    + rows
    + "<hr style=\"border:none;border-top:1px solid #ddd;margin:12px 0\">"
    + "<p style=\"margin:0;white-space:pre-wrap\">" + esc(ticket.issue) + "</p></div>";
  try {
    const res = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + key },
      body: JSON.stringify({
        from: "Vexrack Tickets <contact@vexrack.com>",
        to: [TICKET_TO],
        reply_to: ticket.email || undefined,
        subject, text: mailBody, html,
      }),
    });
    if (!res.ok) {
      const detail = await res.text();
      return { emailed: false, via: "resend", detail: detail.slice(0, 300) };
    }
    return { emailed: true, via: "resend" };
  } catch (err) {
    return { emailed: false, via: "resend", detail: String(err && err.message || err).slice(0, 300) };
  }
}

async function sendViaFormSubmit(ticket, mailBody) {
  const payload = {
    _subject: "Vexrack ticket from " + ticket.firstName + " " + ticket.lastName,
    _template: "table",
    _captcha: "false",
    name: ticket.firstName + " " + ticket.lastName,
    phone: ticket.phone || "(none)",
    email: ticket.email || "noreply@vexrack.com",
    message: mailBody,
    ticketId: ticket.id,
  };
  if (ticket.email) payload._replyto = ticket.email;

  const res = await fetch("https://formsubmit.co/ajax/" + TICKET_TO, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      Origin: "https://vexrack.com",
      Referer: "https://vexrack.com/",
    },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    const detail = await res.text();
    return { emailed: false, via: "formsubmit", detail: detail.slice(0, 500) };
  }

  let bodyText = "";
  try {
    bodyText = await res.text();
    const parsed = JSON.parse(bodyText);
    if (parsed && (parsed.success === false || parsed.success === "false")) {
      return {
        emailed: false,
        via: "formsubmit",
        detail: String(parsed.message || bodyText).slice(0, 500),
      };
    }
  } catch {
    // Non-JSON success body is still fine
  }

  return { emailed: true, via: "formsubmit" };
}

async function handleTicket(request, env, ctx) {
  let body;
  try {
    body = await request.json();
  } catch {
    return json({ error: "Invalid JSON body." }, 400);
  }

  const firstName = String(body.firstName || "").trim();
  const lastName = String(body.lastName || "").trim();
  const phone = String(body.phone || "").trim();
  const email = String(body.email || "").trim();
  const issue = String(body.issue || "").trim();
  const serviceType = String(body.serviceType || "").trim().slice(0, 60);
  const company = String(body.company || "").trim();

  if (company) return json({ ok: true });

  if (!firstName || !lastName) {
    return json({ error: "First and last name are required." }, 400);
  }
  if (!phone && !email) {
    return json({ error: "Phone or email is required." }, 400);
  }
  if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    return json({ error: "Email looks invalid." }, 400);
  }
  if (!issue) {
    return json({ error: "Please describe the issue." }, 400);
  }
  if (
    firstName.length > 80 ||
    lastName.length > 80 ||
    phone.length > 40 ||
    email.length > 120 ||
    issue.length > 4000
  ) {
    return json({ error: "One or more fields are too long." }, 400);
  }

  // --- anti-spam: IP logging + rate limits (KV, approximate but deterrent) ---
  const ip = String(request.headers.get("cf-connecting-ip") || "unknown").trim();
  const dayStamp = new Date().toISOString().slice(0, 10);
  async function bump(key, ttl) {
    return bumpRate(env, key, ttl);
  }
  const maskedEmail = email ? email.slice(0, 2) + "***@" + email.split("@")[1] : "(none)";
  // Check BEFORE counting: blocked attempts must not re-increment, or a
  // tripped limit never resets within its window.
  const peek = async (key) => parseInt((await env.SITE.get(key)) || "0", 10) || 0;
  const [pBurst, pIpDay, pEmDay] = await Promise.all([
    peek("rl:burst:" + ip),
    peek("rl:ipd:" + ip + ":" + dayStamp),
    email ? peek("rl:emd:" + email.toLowerCase() + ":" + dayStamp) : Promise.resolve(0),
  ]);
  const blocked = pBurst >= 3 || pIpDay >= 5 || pEmDay >= 3;
  if (blocked) {
    return json({ error: "Too many requests from this network or address. Please call or text us instead: 515-329-6694" }, 429);
  }

  const now = new Date().toISOString();
  const id =
    "t_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 8);
  const ticket = { id, createdAt: now, firstName, lastName, phone, email, issue, serviceType };

  const mailBody = [
    "New Vexrack ticket: " + id,
    "Submitted: " + now,
    "Name: " + firstName + " " + lastName,
    "Phone: " + (phone || "(none)"),
    "Email: " + (email || "(none)"),
    "Service type: " + (serviceType || "(not set)"),
    "",
    issue,
  ].join("\n");

  // Respond to the customer immediately; counters, logging, storage, GLPI and email all happen in the background.
  const bg = (async () => {
    await Promise.all([
      bump("rl:burst:" + ip, 120),
      bump("rl:ipd:" + ip + ":" + dayStamp, 60 * 60 * 24),
      email ? bump("rl:emd:" + email.toLowerCase() + ":" + dayStamp, 60 * 60 * 24) : Promise.resolve(0),
      env.SITE.put(
        "iplog:" + Date.now() + ":" + Math.random().toString(36).slice(2, 6),
        JSON.stringify({ at: now, ip, email: maskedEmail, burst: pBurst, ipDay: pIpDay, emDay: pEmDay, blocked }),
        { expirationTtl: 60 * 60 * 24 * 30 }
      ),
      env.SITE.put("ticket:" + id, JSON.stringify(ticket), {
        expirationTtl: 60 * 60 * 24 * 180,
      }),
    ]);
    // Always push into homelab GLPI (public ingest -> LAN ticket-ingest -> API).
    const glpi = await sendToGlpi(ticket, env);
    if (glpi.account) ticket.account = glpi.account;
    if (!glpi.ok) {
      await env.SITE.put(
        "ticket-glpi-fail:" + id,
        JSON.stringify({ at: now, ...glpi }),
        { expirationTtl: 60 * 60 * 24 * 30 }
      );
    } else if (glpi.glpi_id) {
      ticket.glpiId = glpi.glpi_id;
      await env.SITE.put("ticket:" + id, JSON.stringify(ticket), {
        expirationTtl: 60 * 60 * 24 * 180,
      });
    }

    if (body.skipEmail) return;

    let mail;
    try {
      mail = await sendOwnerNotify(ticket, mailBody, env);
    } catch (err) {
      mail = {
        emailed: false,
        via: "resend",
        detail: String(err && err.message || err),
      };
    }

    if (!mail.emailed) {
      await env.SITE.put(
        "ticket-mail-fail:" + id,
        JSON.stringify({ at: now, ...mail }),
        { expirationTtl: 60 * 60 * 24 * 30 }
      );
    }

    const reply = await sendCustomerReply(ticket, env);
    if (!reply.sent) {
      await env.SITE.put(
        "ticket-reply-fail:" + id,
        JSON.stringify({ at: now, ...reply }),
        { expirationTtl: 60 * 60 * 24 * 30 }
      );
    }
  })();
  if (ctx && ctx.waitUntil) ctx.waitUntil(bg); else await bg;

  return json({ ok: true, id });
}

async function kvImage(env, key, missing) {
  const imgB64 = await env.SITE.get(key);
  if (imgB64 == null) return new Response(missing, { status: 404 });
  const bytes = Uint8Array.from(atob(imgB64), (c) => c.charCodeAt(0));
  return new Response(bytes, {
    headers: {
      "content-type": "image/jpeg",
      "cache-control": "public, max-age=86400",
      "x-content-type-options": "nosniff",
      "access-control-allow-origin": "*",
    },
  });
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.hostname === "www.vexrack.com") {
      url.hostname = "vexrack.com";
      return Response.redirect(url.toString(), 301);
    }

    let path = url.pathname;
    if (path.length > 1 && path.endsWith("/")) path = path.slice(0, -1);

    if (path === "/api/ticket") {
      if (request.method === "OPTIONS") {
        return new Response(null, { status: 204, headers: { Allow: "POST, OPTIONS" } });
      }
      if (request.method !== "POST") return json({ error: "Method not allowed" }, 405);
      return handleTicket(request, env, ctx);
    }

    if (path === "/api/portal/register") {
      if (request.method === "OPTIONS") {
        return new Response(null, { status: 204, headers: { Allow: "POST, OPTIONS" } });
      }
      if (request.method !== "POST") return json({ error: "Method not allowed" }, 405);
      return handlePortalRegister(request, env);
    }

    // Silent visitor beacon -> homelab visitor-intel (same dash as lab.chrismaldonado.net)
    if (path === "/_t/p") {
      if (request.method === "OPTIONS") {
        return new Response(null, {
          status: 204,
          headers: {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
          },
        });
      }
      if (request.method !== "POST") return new Response("Method not allowed", { status: 405 });
      let body = {};
      try {
        body = await request.json();
      } catch {
        body = {};
      }
      const envelope = {
        site: "vexrack.com",
        path: body.path || "/",
        ref: body.ref || request.headers.get("Referer") || "",
        sw: body.sw,
        sh: body.sh,
        tz: body.tz,
        lang: body.lang,
        plat: body.plat,
        dpr: body.dpr,
        conn: body.conn,
        cf_ip: request.headers.get("CF-Connecting-IP"),
        cf_country: request.headers.get("CF-IPCountry"),
        ua: request.headers.get("User-Agent"),
        accept_language: request.headers.get("Accept-Language"),
      };
      try {
        await fetch(env.INGEST_URL || INGEST_URL, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "User-Agent": envelope.ua || "vexrack-forward",
            "X-Forwarded-For": envelope.cf_ip || "",
            "X-Original-Referer": envelope.ref || "",
          },
          body: JSON.stringify(envelope),
        });
      } catch {
        // ignore ingest failures; page must still load
      }
      return new Response(null, { status: 204 });
    }

    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Method not allowed", { status: 405 });
    }

    if (path === "/favicon.ico") {
      return Response.redirect(url.origin + "/assets/vexrack-logo-square.jpg", 302);
    }

    if (path === "/assets/chris.jpg") {
      return kvImage(env, "chris_jpg_b64", "Missing owner photo");
    }

    if (path === "/assets/vexrack-logo-square.jpg") {
      return kvImage(env, "vexrack_logo_jpg_b64", "Missing logo");
    }

    if (path === "/robots.txt") {
      return new Response(ROBOTS_TXT, {
        headers: {
          "content-type": "text/plain;charset=UTF-8",
          "cache-control": "public, max-age=3600",
        },
      });
    }

    if (path === "/sitemap.xml") {
      return new Response(SITEMAP_XML, {
        headers: {
          "content-type": "application/xml;charset=UTF-8",
          "cache-control": "public, max-age=3600",
        },
      });
    }

    let b64;
    if (path === "/" || path === "/index.html") {
      const chunks = [];
      for (let i = 0; i < 4; i++) {
        const c = await env.SITE.get("index_gz_" + i);
        if (c == null) return new Response("Missing index chunk " + i, { status: 500 });
        chunks.push(c);
      }
      b64 = chunks.join("");
    } else if (path === "/privacy" || path === "/privacy.html") {
      b64 = await env.SITE.get("privacy_gz_b64");
      if (b64 == null) return new Response("Missing privacy page", { status: 500 });
    } else if (path === "/contact" || path === "/contact.html") {
      b64 = await env.SITE.get("contact_gz_b64");
      if (b64 == null) return new Response("Missing contact page", { status: 500 });
    } else if (path === "/portal" || path === "/portal.html") {
      b64 = await env.SITE.get("portal_gz_b64");
      if (b64 == null) return new Response("Missing portal page", { status: 500 });
    } else if (path === "/terms" || path === "/terms.html") {
      const chunks = [];
      for (let i = 0; i < 4; i++) {
        const c = await env.SITE.get("terms_gz_" + i);
        if (c == null) return new Response("Missing terms chunk " + i, { status: 500 });
        chunks.push(c);
      }
      b64 = chunks.join("");
    } else {
      return new Response("Not found", { status: 404 });
    }

    return htmlFromB64(b64);
  },
};
