/**
 * Algobani Monitor API — Cloudflare Worker
 *
 * Serves the public-aggregate monitor feed data from KV storage.
 * Endpoints:
 *   GET /feed/:name   — returns a feed file (data.json, goal_check.json, etc.)
 *   PUT /feed/:name   — upserts a feed file (requires AUTH_TOKEN header)
 *   GET /health       — health check
 *
 * Data is written by the publish-monitor-data GitHub Actions workflow via
 * the Cloudflare API (KV put), and read by the monitor app.
 *
 * PAPER ONLY — this serves aggregate paper-trading data, never real orders.
 */

const ALLOWED_FEEDS = new Set([
  'data.json',
  'goal_check.json',
  'weekly_report.json',
  'daily_history.json',
  'first_goal_report.json',
  'first_goal_report.md',
  'archived_history.json',
]);

const CORS_HEADERS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, PUT, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type, Authorization, X-Auth-Token',
  'Access-Control-Max-Age': '86400',
};

function jsonResponse(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json',
      ...CORS_HEADERS,
      ...extraHeaders,
    },
  });
}

function textResponse(text, status = 200, contentType = 'text/plain') {
  return new Response(text, {
    status,
    headers: {
      'Content-Type': contentType,
      ...CORS_HEADERS,
    },
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;

    // CORS preflight
    if (request.method === 'OPTIONS') {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    // Health check
    if (path === '/health' || path === '/') {
      return jsonResponse({
        status: 'ok',
        service: 'algobani-monitor-api',
        paper_only: true,
        timestamp: new Date().toISOString(),
      });
    }

    // Feed endpoints: /feed/:name
    const feedMatch = path.match(/^\/feed\/(.+)$/);
    if (feedMatch) {
      const feedName = feedMatch[1];

      if (!ALLOWED_FEEDS.has(feedName)) {
        return jsonResponse({ error: 'unknown feed', allowed: [...ALLOWED_FEEDS] }, 404);
      }

      // GET — read feed from KV
      if (request.method === 'GET') {
        const value = await env.MONITOR_DATA.get(feedName);
        if (value === null) {
          return jsonResponse({ error: 'no data yet', feed: feedName }, 404);
        }
        const contentType = feedName.endsWith('.md') ? 'text/markdown' : 'application/json';
        return textResponse(value, 200, contentType);
      }

      // PUT — write feed to KV (authenticated)
      if (request.method === 'PUT') {
        const authToken = request.headers.get('X-Auth-Token') || request.headers.get('Authorization');
        if (!env.AUTH_TOKEN || authToken !== `Bearer ${env.AUTH_TOKEN}`) {
          return jsonResponse({ error: 'unauthorized' }, 401);
        }

        const body = await request.text();
        if (!body || body.length < 2) {
          return jsonResponse({ error: 'empty body' }, 400);
        }

        // Store with metadata for cache-busting
        await env.MONITOR_DATA.put(feedName, body, {
          metadata: {
            updated_at: new Date().toISOString(),
            size: body.length,
          },
        });

        return jsonResponse({
          ok: true,
          feed: feedName,
          size: body.length,
          updated_at: new Date().toISOString(),
        });
      }
    }

    // Catch-all
    return jsonResponse({
      error: 'not found',
      endpoints: {
        health: 'GET /',
        feed: 'GET /feed/{name}',
        feeds_available: [...ALLOWED_FEEDS],
      },
    }, 404);
  },
};
