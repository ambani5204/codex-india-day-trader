/**
 * Algobani Monitor API — Cloudflare Worker
 *
 * Serves recorded PAPER execution data exclusively from D1.
 * Endpoints:
 *   GET /feed/:name   — returns a feed file (data.json, goal_check.json, etc.)
 *   POST /api/engine/events — immutable authenticated PAPER event ingestion
 *   GET /health       — health check
 *
 * Imported inferred identities remain unqualified. KV is used only for
 * existing nonfinancial control requests, never as a trade-data fallback.
 *
 * PAPER ONLY — recorded paper executions, never real orders.
 */

import {ingestHeartbeat} from './heartbeat.js';
import {ingestMarks} from './marks.js';
import {ingest,feed as d1Feed,PaperError} from './paper.js';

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
  'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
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

    if (path === '/api/engine/events'||path === '/api/engine/heartbeat'||path === '/api/engine/marks') {
      if(request.method!=='POST')return jsonResponse({error:'method not allowed'},405);
      try{return jsonResponse(await (path.endsWith('/heartbeat')?ingestHeartbeat:path.endsWith('/marks')?ingestMarks:ingest)(request,env));}
      catch(error){return jsonResponse({ok:false,persisted:false,error:error instanceof PaperError?error.message:'D1_UNAVAILABLE'},error instanceof PaperError?error.status:503);}
    }

    // Health check
    if (path === '/health' || path === '/') {
      return jsonResponse({
        status: 'ok',
        service: 'algobani-monitor-api',
        paper_only: true,
        trade_source: 'CLOUDFLARE_D1',
        d1_binding_configured: Boolean(env.PAPER_DB),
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

      // GET — consistent D1 read; no KV/GitHub fallback.
      if (request.method === 'GET') {
        try{return jsonResponse(await d1Feed(feedName,url,env),200,{'Cache-Control':'no-store'});}
        catch(error){return jsonResponse({error:error instanceof PaperError?error.message:'D1_UNAVAILABLE',source:'CLOUDFLARE_D1',paper_only:true},error instanceof PaperError?error.status:503,{'Cache-Control':'no-store'});}
      }

      // Financial feed replacement is disabled; ingest immutable engine events.
      if (request.method === 'PUT') {
        return jsonResponse({error:'D1_AUTHORITATIVE_USE_ENGINE_EVENTS'},405);
      }
    }

    // ---- Per-trade manual exit requests ----
    // PUT /exit/:strategy/:symbol — monitor app requests a manual close
    // Separate control authorization; no credential belongs in a public APK.
    const exitPut = path.match(/^\/exit\/([^/]+)\/(.+)$/);
    if (exitPut && request.method === 'PUT') {
      if(!env.AUTH_TOKEN)return jsonResponse({error:'CONTROL_AUTH_NOT_CONFIGURED'},503);
      if(request.headers.get('Authorization')!==`Bearer ${env.AUTH_TOKEN}`)return jsonResponse({error:'unauthorized'},401);
      const strategy = decodeURIComponent(exitPut[1]);
      const symbol = decodeURIComponent(exitPut[2]);
      const key = `exit_request:${strategy}:${symbol}`;
      await env.MONITOR_DATA.put(key, JSON.stringify({
        strategy,
        symbol,
        requested_at: new Date().toISOString(),
      }), {
        // Auto-expire after 10 minutes — stale requests should not close
        // positions in the next session.
        expirationTtl: 600,
      });
      return jsonResponse({ ok: true, key, strategy, symbol });
    }

    // GET /exits — list all pending exit requests (paper engine polls this)
    if (path === '/exits' && request.method === 'GET') {
      const list = await env.MONITOR_DATA.list({ prefix: 'exit_request:' });
      const exits = [];
      for (const k of list.keys) {
        const val = await env.MONITOR_DATA.get(k.name);
        if (val) {
          try { exits.push({ key: k.name, ...JSON.parse(val) }); }
          catch { exits.push({ key: k.name, raw: val }); }
        }
      }
      return jsonResponse({ exits });
    }

    // DELETE /exit/:key — paper engine clears a processed exit request
    const exitDel = path.match(/^\/exit\/(.+)$/);
    if (exitDel && request.method === 'DELETE') {
      if(!env.AUTH_TOKEN)return jsonResponse({error:'CONTROL_AUTH_NOT_CONFIGURED'},503);
      if(request.headers.get('Authorization')!==`Bearer ${env.AUTH_TOKEN}`)return jsonResponse({error:'unauthorized'},401);
      const key = decodeURIComponent(exitDel[1]);
      if (!key.startsWith('exit_request:')) {
        return jsonResponse({ error: 'invalid key' }, 400);
      }
      await env.MONITOR_DATA.delete(key);
      return jsonResponse({ ok: true, deleted: key });
    }

    // Catch-all
    return jsonResponse({
      error: 'not found',
      endpoints: {
        health: 'GET /',
        feed: 'GET /feed/{name}',
        exit_put: 'PUT /exit/{strategy}/{symbol}',
        exits_list: 'GET /exits',
        exit_delete: 'DELETE /exit/{key}',
        feeds_available: [...ALLOWED_FEEDS],
      },
    }, 404);
  },
};
