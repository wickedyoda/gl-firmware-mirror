// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 WickedYoda
/**
 * Cloudflare Worker for the firmware mirror.
 *
 *   /firmware/*  -> stream the object from the R2 bucket (supports Range,
 *                   so resumed downloads and .sha256 sidecars work)
 *   everything else -> the static site built by scripts/build_site.py
 *
 * Deploy: see README ("Hosting on Cloudflare").
 */
export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

    if (url.pathname.startsWith("/firmware/")) {
      return serveObject(request, env, url);
    }

    // Static assets. The Worker runtime handles conditional requests, ETags
    // and 404s for us.
    return env.ASSETS.fetch(request);
  },
};

async function serveObject(request, env, url) {
  const key = decodeURIComponent(url.pathname.slice(1)); // keep "firmware/..." as the key

  const wantsHead = request.method === "HEAD";
  if (!["GET", "HEAD"].includes(request.method)) {
    return new Response("Method Not Allowed", { status: 405, headers: { allow: "GET, HEAD" } });
  }

  // Range requests must be handled explicitly: R2's `get` accepts a range and
  // returns a 206 with the right Content-Range.
  const range = request.headers.get("range");
  const obj = await env.MIRROR.get(key, range ? { range: request.headers } : undefined);
  if (!obj) {
    return new Response("Not Found", { status: 404, headers: { "content-type": "text/plain" } });
  }

  const headers = new Headers();
  obj.writeHttpMetadata(headers);
  headers.set("etag", obj.httpEtag);
  headers.set("accept-ranges", "bytes");
  headers.set("cache-control", "public, max-age=31536000, immutable");
  headers.set("x-content-type-options", "nosniff");
  headers.set("strict-transport-security", "max-age=31536000");

  if (range && obj.range) {
    const start = obj.range.offset ?? 0;
    const length = obj.range.length ?? obj.size - start;
    headers.set("content-range", `bytes ${start}-${start + length - 1}/${obj.size}`);
    headers.set("content-length", String(length));
    return new Response(wantsHead ? null : obj.body, { status: 206, headers });
  }

  headers.set("content-length", String(obj.size));
  return new Response(wantsHead ? null : obj.body, { status: 200, headers });
}
