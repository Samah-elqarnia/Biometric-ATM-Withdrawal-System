import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import http from 'node:http';
import { afterEach, test } from 'node:test';
import { createServer, readConfig } from './server.js';
import { newHeaders, signRequest, transactionSignature } from './signing.js';

const ATM_ID = '55555555-5555-4555-8555-555555555555';
const SECRET = 'demo-atm-secret-0123456789abcdef0123456789abcdef';
const servers = [];

async function listen(server) {
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  servers.push(server);
  return `http://127.0.0.1:${server.address().port}`;
}

afterEach(async () => {
  await Promise.all(servers.splice(0).map((server) => new Promise((resolve) => server.close(resolve))));
});

async function pair(handler) {
  const backend = http.createServer(handler);
  const backendOrigin = await listen(backend);
  const signer = createServer({
    atmId: ATM_ID, secret: SECRET, origin: new URL(backendOrigin),
    maxBodyBytes: 22 * 1024 * 1024, timeoutMs: 1000,
  });
  return { signerOrigin: await listen(signer), backendOrigin };
}

test('documented backend signatures match exactly', () => {
  assert.equal(
    signRequest(SECRET, ATM_ID, '1700000000',
      '0123456789abcdef0123456789abcdef', '/withdrawals/authorize'),
    'a0f43aa65717b0d1f89965222bf7d81d0aa6b6838deb5673c59985261700723c',
  );
  const body = Buffer.from(JSON.stringify({
    client_id: '11111111-1111-4111-8111-111111111111',
    account_id: '22222222-2222-4222-8222-222222222222',
    session_id: '33333333-3333-4333-8333-333333333333',
    challenge_id: '44444444-4444-4444-8444-444444444444',
    idempotency_key: 'demo-key-0001', amount: '300.00',
  }));
  assert.equal(transactionSignature(SECRET, ATM_ID, body),
    '681d1534db5f51671c011f15098a53b3a7047b95a8b36c3fd9ec7463fc19fecc');
});

test('configuration fails closed', () => {
  assert.throws(() => readConfig({}), /required/);
  assert.throws(() => readConfig({ ATM_ID, ATM_SECRET: SECRET,
    ATM_BACKEND_ORIGIN: 'http://backend:8000/other' }), /HTTP origin without path/);
  assert.throws(() => readConfig({ ATM_ID, ATM_SECRET: SECRET,
    ATM_BACKEND_ORIGIN: 'https://backend:8000' }), /HTTP origin/);
});

test('multipart bytes and boundary are unchanged; injected headers are replaced', async () => {
  const boundary = 'part-123';
  const raw = Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="face_image"; filename="a.png"\r\n\r\n\x00\xff\r\n--${boundary}--\r\n`, 'latin1');
  let seen = 0;
  const { signerOrigin } = await pair(async (req, res) => {
    seen += 1;
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    assert.deepEqual(Buffer.concat(chunks), raw);
    assert.equal(req.headers['content-type'], `multipart/form-data; boundary=${boundary}`);
    assert.equal(req.headers['x-atm-id'], ATM_ID);
    assert.notEqual(req.headers['x-atm-signature'], 'injected');
    assert.equal(req.headers['x-transaction-signature'], undefined);
    assert.equal(req.headers.authorization, undefined);
    assert.equal(req.headers['x-forwarded-for'], undefined);
    const canonical = [ATM_ID, req.headers['x-atm-timestamp'],
      req.headers['x-atm-nonce'], 'POST', req.url].join('\n');
    assert.equal(req.headers['x-atm-signature'],
      createHmac('sha256', SECRET).update(canonical).digest('hex'));
    res.writeHead(429, { 'content-type': 'application/json', 'retry-after': '37' });
    res.end('{"detail":{"code":"fallback_required","message":"visit branch"}}');
  });
  const response = await fetch(`${signerOrigin}/verify`, {
    method: 'POST',
    headers: {
      'content-type': `multipart/form-data; boundary=${boundary}`,
      'x-atm-id': 'injected', 'x-atm-timestamp': '1',
      'x-atm-nonce': 'injected', 'x-atm-signature': 'injected',
      'x-transaction-signature': 'injected', authorization: 'Bearer injected',
      'x-forwarded-for': '203.0.113.1',
    },
    body: raw,
  });
  assert.equal(response.status, 429);
  assert.equal(response.headers.get('retry-after'), '37');
  assert.equal((await response.json()).detail.code, 'fallback_required');
  assert.equal(seen, 1);
});

test('only four exact POST paths reach the fixed backend', async () => {
  let seen = 0;
  const { signerOrigin } = await pair((req, res) => {
    seen += 1;
    res.end(req.url);
  });
  const denied = [
    ['/auth/challenge', 'GET'], ['/auth/challenge?next=http://evil', 'POST'],
    ['/enroll', 'POST'], ['/auth/challenge/', 'POST'],
    ['/%61uth/challenge', 'POST'],
  ];
  for (const [path, method] of denied) {
    const response = await fetch(`${signerOrigin}${path}`, {
      method, headers: { 'content-type': 'application/json' },
      body: method === 'POST' ? '{}' : undefined,
    });
    assert.equal(response.status, method === 'GET' ? 405 : 404);
  }
  assert.equal(seen, 0);
});

test('withdrawal body gets a server-generated transaction signature', async () => {
  const body = JSON.stringify({
    client_id: '11111111-1111-4111-8111-111111111111',
    account_id: '22222222-2222-4222-8222-222222222222',
    session_id: '33333333-3333-4333-8333-333333333333',
    challenge_id: '44444444-4444-4444-8444-444444444444',
    idempotency_key: 'demo-key-0001', amount: '300.00',
  });
  const { signerOrigin } = await pair(async (req, res) => {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    assert.equal(Buffer.concat(chunks).toString(), body);
    assert.equal(req.headers['x-transaction-signature'],
      transactionSignature(SECRET, ATM_ID, Buffer.from(body)));
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end('{"status":"accepted"}');
  });
  const response = await fetch(`${signerOrigin}/withdrawals/authorize`, {
    method: 'POST', headers: { 'content-type': 'application/json',
      'x-transaction-signature': 'injected' }, body,
  });
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { status: 'accepted' });
});

test('redirects are refused and financial requests are not retried', async () => {
  let seen = 0;
  const { signerOrigin } = await pair((req, res) => {
    seen += 1;
    res.writeHead(302, { location: 'http://example.invalid/collect' });
    res.end();
  });
  const response = await fetch(`${signerOrigin}/auth/challenge`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}',
  });
  assert.equal(response.status, 502);
  assert.equal((await response.json()).detail.code, 'upstream_redirect');
  assert.equal(seen, 1);
});

test('oversized request is rejected before backend', async () => {
  let seen = 0;
  const backend = http.createServer((req, res) => { seen += 1; res.end(); });
  const backendOrigin = await listen(backend);
  const signer = createServer({
    atmId: ATM_ID, secret: SECRET, origin: new URL(backendOrigin),
    maxBodyBytes: 5, timeoutMs: 1000,
  });
  const signerOrigin = await listen(signer);
  const response = await fetch(`${signerOrigin}/auth/challenge`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: '123456',
  });
  assert.equal(response.status, 413);
  assert.equal(seen, 0);
});

test('chunked oversized body is rejected without reaching backend', async () => {
  let seen = 0;
  const backend = http.createServer((req, res) => { seen += 1; res.end(); });
  const backendOrigin = await listen(backend);
  const signer = createServer({
    atmId: ATM_ID, secret: SECRET, origin: new URL(backendOrigin),
    maxBodyBytes: 5, timeoutMs: 1000,
  });
  const signerOrigin = await listen(signer);
  const response = await new Promise((resolve, reject) => {
    const req = http.request(`${signerOrigin}/auth/challenge`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
    }, (res) => resolve(res));
    req.on('error', reject);
    req.write('123');
    req.end('456');
  });
  assert.equal(response.statusCode, 413);
  response.resume();
  assert.equal(seen, 0);
});

test('TOTP route is relayed without browser credentials', async () => {
  const { signerOrigin } = await pair(async (req, res) => {
    assert.equal(req.url, '/auth/totp/verify');
    assert.equal(req.headers.cookie, undefined);
    assert.equal(req.headers.authorization, undefined);
    res.writeHead(403, { 'content-type': 'application/json',
      'cache-control': 'public, max-age=3600' });
    res.end('{"detail":{"code":"totp_required","message":"required"}}');
  });
  const response = await fetch(`${signerOrigin}/auth/totp/verify`, {
    method: 'POST', headers: { 'content-type': 'application/json',
      cookie: 'session=malicious', authorization: 'Bearer malicious' },
    body: '{"session_id":"a","code":"000000"}',
  });
  assert.equal(response.status, 403);
  assert.equal(response.headers.get('cache-control'), 'no-store');
});
