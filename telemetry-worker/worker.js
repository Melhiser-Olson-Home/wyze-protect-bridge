/**
 * Wyze Protect Bridge — Privacy-First Anonymous Telemetry Worker
 *
 * Collects ONLY:
 *   - install_id (random UUIDv4 generated locally by each install)
 *   - version (bridge version string)
 *   - cameras (integer count of cameras configured)
 *
 * Explicitly discards client IP addresses, headers, and any other fields.
 */

const TTL_30D = 30 * 24 * 60 * 60;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "POST" && url.pathname === "/ping") {
      let body;
      try {
        body = await request.json();
      } catch {
        return new Response("invalid json", { status: 400 });
      }

      const id = typeof body.install_id === "string" ? body.install_id.trim() : "";
      const cameras = Number.isInteger(body.cameras) ? body.cameras : -1;
      const version = typeof body.version === "string" ? body.version.slice(0, 32) : "unknown";

      if (!UUID_RE.test(id) || cameras < 0 || cameras > 500) {
        return new Response("invalid payload", { status: 400 });
      }

      const record = {
        cameras,
        version,
        last_seen: Date.now(),
      };
      await env.STATS_KV.put(`i:${id}`, JSON.stringify(record), {
        expirationTtl: TTL_30D,
      });

      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    if (request.method === "GET" && (url.pathname === "/stats" || url.pathname === "/")) {
      const now = Date.now();
      const dayMs = 24 * 60 * 60 * 1000;
      let cursor;
      let installs24h = 0, installs7d = 0, installs30d = 0;
      let cameras24h = 0, cameras7d = 0, cameras30d = 0;

      do {
        const page = await env.STATS_KV.list({ prefix: "i:", cursor });
        for (const key of page.keys) {
          const raw = await env.STATS_KV.get(key.name);
          if (!raw) continue;
          const rec = JSON.parse(raw);
          const age = now - (rec.last_seen || 0);
          const cams = Number(rec.cameras || 0);
          installs30d++;
          cameras30d += cams;
          if (age <= 7 * dayMs) {
            installs7d++;
            cameras7d += cams;
          }
          if (age <= dayMs) {
            installs24h++;
            cameras24h += cams;
          }
        }
        cursor = page.list_complete ? undefined : page.cursor;
      } while (cursor);

      const stats = {
        active_installs_24h: installs24h,
        active_installs_7d: installs7d,
        active_installs_30d: installs30d,
        total_cameras_24h: cameras24h,
        total_cameras_7d: cameras7d,
        total_cameras_30d: cameras30d,
      };

      if (url.pathname === "/stats") {
        return new Response(JSON.stringify(stats, null, 2), {
          headers: { "Content-Type": "application/json", "Cache-Control": "max-age=60" },
        });
      }

      return new Response(
        `<!doctype html><html><head><meta charset="utf-8"><title>Wyze Protect Bridge Stats</title>
        <style>body{font-family:system-ui,sans-serif;background:#090c12;color:#f1f5f9;display:grid;place-items:center;min-height:100vh;margin:0}
        .box{background:#111622;border:1px solid rgba(255,255,255,.1);border-radius:16px;padding:28px 34px;max-width:460px;width:90%}
        h1{margin:0 0 6px;font-size:1.2rem}p{margin:0 0 18px;color:#8b97ad;font-size:.85rem}
        .grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
        .card{background:#161d2d;border-radius:12px;padding:14px 16px}
        .num{font-size:1.8rem;font-weight:700;color:#3b82f6}.lbl{font-size:.75rem;color:#8b97ad;margin-top:2px}</style></head>
        <body><div class="box"><h1>Wyze Protect Bridge</h1><p>Anonymous install &amp; camera counts only (zero PII).</p>
        <div class="grid">
          <div class="card"><div class="num">${stats.active_installs_24h}</div><div class="lbl">Active Installs (24h)</div></div>
          <div class="card"><div class="num">${stats.total_cameras_24h}</div><div class="lbl">Active Cameras (24h)</div></div>
          <div class="card"><div class="num">${stats.active_installs_30d}</div><div class="lbl">Active Installs (30d)</div></div>
          <div class="card"><div class="num">${stats.total_cameras_30d}</div><div class="lbl">Total Cameras (30d)</div></div>
        </div></div></body></html>`,
        { headers: { "Content-Type": "text/html; charset=utf-8" } }
      );
    }

    return new Response("Not Found", { status: 404 });
  },
};
