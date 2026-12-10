import fs from 'node:fs';
import http from 'node:http';
import https from 'node:https';
import { pathToFileURL } from 'node:url';
import { ROUTES, newHeaders, requestTarget } from './signing.js';

const RESPONSE_HEADERS = [
  'content-type', 'retry-after', 'www-authenticate', 'allow',
  'pragma',
];
const MAX_BODY_BYTES = 22 * 1024 * 1024;
const UPSTREAM_TIMEOUT_MS = 10_000;

export function readConfig(env = process.env) {
  const atmId = env.ATM_ID;
  const secret = env.ATM_SECRET;
  const rawOrigin = env.ATM_BACKEND_ORIGIN;
  if (!atmId || atmId.includes('\n') || !secret || secret.length < 32 || !rawOrigin) {
    throw new Error('ATM_ID, ATM_SECRET (32+ characters) and ATM_BACKEND_ORIGIN are required');
  }
  let origin;
  try {
    origin = new URL(rawOrigin);
  } catch {
    throw new Error('ATM_BACKEND_ORIGIN must be an HTTP origin');
  }
  if (!['http:', 'https:'].includes(origin.protocol) || origin.username || origin.password ||
      origin.pathname !== '/' || origin.search || origin.hash) {
    throw new Error('ATM_BACKEND_ORIGIN must be an HTTP origin without path or credentials');
  }
  const port = Number(env.ATM_SIGNER_PORT || 8080);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error('ATM_SIGNER_PORT must be a valid port');
  }
  // TLS interne (R-101). Origine https : le certificat du backend est TOUJOURS verifie (chaine
  // + nom) ; ATM_BACKEND_CA_FILE ajoute l'AC interne de test. Aucun mode « sans verification ».
  const caFile = env.ATM_BACKEND_CA_FILE;
  if (caFile && origin.protocol !== 'https:') {
    throw new Error('ATM_BACKEND_CA_FILE requires an https ATM_BACKEND_ORIGIN');
  }
  const certFile = env.ATM_SIGNER_TLS_CERT;
  const keyFile = env.ATM_SIGNER_TLS_KEY;
  if (Boolean(certFile) !== Boolean(keyFile)) {
    throw new Error('ATM_SIGNER_TLS_CERT and ATM_SIGNER_TLS_KEY must be set together');
  }
  // mTLS interne (R-101) : le signer exige un certificat client signe par l'AC interne
  // (nginx), et presente le sien au backend (ATM_CLIENT_CERT_FILE/KEY).
  const clientCertFile = env.ATM_CLIENT_CERT_FILE;
  const clientKeyFile = env.ATM_CLIENT_KEY_FILE;
  if (Boolean(clientCertFile) !== Boolean(clientKeyFile)) {
    throw new Error('ATM_CLIENT_CERT_FILE and ATM_CLIENT_KEY_FILE must be set together');
  }
  if (certFile && !caFile) {
    throw new Error('ATM_BACKEND_CA_FILE is required to verify DAB client certificates');
  }
  if (origin.protocol === 'https:' && !clientCertFile) {
    throw new Error('ATM_CLIENT_CERT_FILE is required for an https ATM_BACKEND_ORIGIN');
  }
  const backendCa = caFile ? fs.readFileSync(caFile) : undefined;
  const tls = certFile ? {
    cert: fs.readFileSync(certFile), key: fs.readFileSync(keyFile),
    ca: backendCa, requestCert: true, rejectUnauthorized: true,
  } : undefined;
  const client = clientCertFile ? {
    cert: fs.readFileSync(clientCertFile), key: fs.readFileSync(clientKeyFile),
  } : undefined;
  return {
    atmId, secret, origin, backendCa, tls, client,
    host: env.ATM_SIGNER_HOST || '0.0.0.0', port,
    maxBodyBytes: MAX_BODY_BYTES, timeoutMs: UPSTREAM_TIMEOUT_MS,
  };
}

function error(res, status, code, message, headers = {}) {
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store',
    ...headers,
  });
  res.end(JSON.stringify({ detail: { code, message } }));
}

async function readBody(req, maxBytes) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    let completed = false;
    req.on('data', (chunk) => {
      if (completed) return;
      size += chunk.length;
      if (size > maxBytes) {
        completed = true;
        chunks.length = 0;
        const failure = new Error('Request too large');
        failure.status = 413;
        reject(failure);
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      if (!completed) resolve(Buffer.concat(chunks, size));
    });
    req.on('error', (cause) => {
      if (!completed) reject(cause);
    });
  });
}

function relay(config, path, query, body, contentType, res) {
  const target = requestTarget(path, query);
  const headers = {
    ...newHeaders(config, path, body, Date.now(), query),
    'Content-Type': contentType,
    'Content-Length': String(body.length),
  };
  const secure = config.origin.protocol === 'https:';
  const options = { method: 'POST', headers, timeout: config.timeoutMs };
  if (secure) {
    options.minVersion = 'TLSv1.2';
    options.rejectUnauthorized = true;
    if (config.backendCa) options.ca = config.backendCa;
    if (config.client) {
      options.cert = config.client.cert;
      options.key = config.client.key;
    }
  }
  const upstream = (secure ? https : http).request(new URL(target, config.origin), options, (response) => {
    if (response.statusCode >= 300 && response.statusCode < 400) {
      response.resume();
      error(res, 502, 'upstream_redirect', 'Backend redirect refused');
      return;
    }
    const safeHeaders = { 'cache-control': 'no-store' };
    for (const name of RESPONSE_HEADERS) {
      if (response.headers[name] !== undefined) safeHeaders[name] = response.headers[name];
    }
    res.writeHead(response.statusCode, safeHeaders);
    response.pipe(res);
  });
  upstream.on('timeout', () => upstream.destroy(new Error('upstream_timeout')));
  upstream.on('error', (cause) => {
    if (!res.headersSent) {
      error(res, 502, 'upstream_unavailable',
        cause.message === 'upstream_timeout' ? 'Backend timeout' : 'Backend unavailable');
    } else {
      res.destroy();
    }
  });
  upstream.end(body);
}

export function createServer(config) {
  const handler = async (req, res) => {
    // E3-5 : le chemin seul choisit la route ; la query est signee et relayee telle quelle.
    const target = req.url;
    const separator = target.indexOf('?');
    const path = separator === -1 ? target : target.slice(0, separator);
    const query = separator === -1 ? '' : target.slice(separator + 1);
    // Un fragment n'est jamais transmis a l'amont : il rendrait la signature ambigue.
    if (target.includes('#') || !ROUTES.has(path)) {
      error(res, 404, 'not_found', 'Route not found');
      req.resume();
      return;
    }
    if (req.method !== 'POST') {
      error(res, 405, 'method_not_allowed', 'Method not allowed', { allow: 'POST' });
      req.resume();
      return;
    }
    const contentType = req.headers['content-type'] || '';
    const expected = path === '/verify'
      ? /^multipart\/form-data;\s*boundary=(?:[^;\s"]+|"[^"\r\n]+")\s*$/i
      : /^application\/json(?:;\s*charset=utf-8)?$/i;
    if (!expected.test(contentType) || req.headers['content-encoding']) {
      error(res, 415, 'unsupported_media_type', 'Unsupported media type');
      req.resume();
      return;
    }
    const length = Number(req.headers['content-length']);
    if (req.headers['content-length'] && length > config.maxBodyBytes) {
      error(res, 413, 'payload_too_large', 'Request too large');
      req.resume();
      return;
    }
    let body;
    try {
      body = await readBody(req, config.maxBodyBytes);
      relay(config, path, query, body, contentType, res);
    } catch (cause) {
      if (!res.headersSent) {
        const status = cause.status || 422;
        error(res, status, status === 413 ? 'payload_too_large' : 'validation_error',
          status === 413 ? 'Request too large' : 'Invalid request');
      }
    }
  };
  const server = config.tls
    ? https.createServer({ ...config.tls, minVersion: 'TLSv1.2' }, handler)
    : http.createServer(handler);
  server.requestTimeout = 15_000;
  server.headersTimeout = 15_000;
  return server;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const config = readConfig();
    createServer(config).listen(config.port, config.host, () => {
      process.stdout.write(`ATM signer listening on ${config.host}:${config.port}\n`);
    });
  } catch (cause) {
    process.stderr.write(`${cause.message}\n`);
    process.exitCode = 1;
  }
}
