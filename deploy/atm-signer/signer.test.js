import assert from 'node:assert/strict';
import { createHash, createHmac } from 'node:crypto';
import { execSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import http from 'node:http';
import https from 'node:https';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, test } from 'node:test';
import { createServer, readConfig } from './server.js';
import { bodySha256, newHeaders, requestTarget, signRequest, transactionSignature } from './signing.js';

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

// Cross-language vector: security/tests/test_documented_examples.py asserts the same values.
const VECTOR_BODY = Buffer.from(
  '{"client_id":"11111111-1111-4111-8111-111111111111",' +
  '"account_id":"22222222-2222-4222-8222-222222222222",' +
  '"session_id":"33333333-3333-4333-8333-333333333333",' +
  '"challenge_id":"44444444-4444-4444-8444-444444444444",' +
  '"idempotency_key":"demo-key-0001","amount":"300.00"}');
const VECTOR_BODY_SHA256 = '9a9234219cc0c8e508e5e79e7168e00ee4f1c6eb9cf90906cd965024107cd435';
const EMPTY_SHA256 = 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855';
const VECTOR_NONCE = '0123456789abcdef0123456789abcdef';

test('cross-language vector: signature covers the body hash (matches Python)', () => {
  assert.equal(bodySha256(VECTOR_BODY), VECTOR_BODY_SHA256);
  assert.equal(bodySha256(Buffer.alloc(0)), EMPTY_SHA256);
  assert.equal(
    signRequest(SECRET, ATM_ID, '1700000000', VECTOR_NONCE, '/withdrawals/authorize', VECTOR_BODY),
    '3cd40d23b2935c069e353742a62d74073f64ac0f7b22bebf6ee896f7376ff428',
  );
  assert.equal(
    signRequest(SECRET, ATM_ID, '1700000000', VECTOR_NONCE, '/withdrawals/authorize', Buffer.alloc(0)),
    '651ef6803ddaa384e26c2880193b2a514ee459c70a8acb2b66f19946ea32714c',
  );
  // Changing one body byte changes the signature.
  const altered = Buffer.from(VECTOR_BODY);
  altered[altered.length - 3] = 0x39;
  assert.notEqual(
    signRequest(SECRET, ATM_ID, '1700000000', VECTOR_NONCE, '/withdrawals/authorize', altered),
    signRequest(SECRET, ATM_ID, '1700000000', VECTOR_NONCE, '/withdrawals/authorize', VECTOR_BODY),
  );
});

test('documented transaction signature matches exactly', () => {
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
    ATM_BACKEND_ORIGIN: 'ftp://backend:8000' }), /HTTP origin/);
  // TLS interne : https accepte ; une AC sans origine https, un certificat sans cle, ou une
  // origine https sans certificat client (mTLS) : refus.
  assert.equal(readConfig({ ATM_ID, ATM_SECRET: SECRET,
    ATM_BACKEND_ORIGIN: 'http://backend:8000' }).origin.protocol, 'http:');
  assert.throws(() => readConfig({ ATM_ID, ATM_SECRET: SECRET,
    ATM_BACKEND_ORIGIN: 'https://backend:8000' }), /ATM_CLIENT_CERT_FILE|ATM_BACKEND_CA_FILE/);
  assert.throws(() => readConfig({ ATM_ID, ATM_SECRET: SECRET,
    ATM_BACKEND_ORIGIN: 'http://backend:8000', ATM_BACKEND_CA_FILE: '/x' }), /requires an https/);
  assert.throws(() => readConfig({ ATM_ID, ATM_SECRET: SECRET,
    ATM_BACKEND_ORIGIN: 'https://backend:8000', ATM_SIGNER_TLS_CERT: '/x' }), /together/);
});

// --- TLS interne (R-101) : certificats de test generes par openssl dans un repertoire jetable.
function makePki() {
  const dir = mkdtempSync(join(tmpdir(), 'signer-tls-'));
  const sh = (cmd) => execSync(cmd, { cwd: dir, stdio: 'pipe' });
  const ca = (name) => {
    sh(`openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -keyout ${name}.key ` +
       `-out ${name}.crt -days 2 -subj /CN=${name} -addext basicConstraints=critical,CA:TRUE`);
  };
  const leaf = (name, signer, eku = 'serverAuth') => {
    writeFileSync(join(dir, `${name}.ext`), `subjectAltName=DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=${eku}\n`);
    sh(`openssl req -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -keyout ${name}.key -out ${name}.csr -subj /CN=${name}`);
    sh(`openssl x509 -req -in ${name}.csr -CA ${signer}.crt -CAkey ${signer}.key -CAcreateserial ` +
       `-days 2 -extfile ${name}.ext -out ${name}.crt`);
  };
  ca('ca'); ca('otherca'); leaf('server', 'ca'); leaf('rogue', 'otherca');
  leaf('client', 'ca', 'clientAuth');
  const read = (f) => readFileSync(join(dir, f));
  return { dir, read };
}

function request(url, ca, body = '{}', client) {
  return new Promise((resolve, reject) => {
    const req = https.request(url, { method: 'POST', ca, ...(client || {}),
      headers: { 'content-type': 'application/json', 'content-length': Buffer.byteLength(body) } },
    (res) => { res.resume(); res.on('end', () => resolve(res.statusCode)); });
    req.on('error', reject);
    req.end(body);
  });
}

function querySignature(secret, atmId, timestamp, nonce, path, body, query) {
  const canonical = [atmId, timestamp, nonce, 'POST', requestTarget(path, query),
    createHash('sha256').update(body).digest('hex')].join('\n');
  return createHmac('sha256', secret).update(canonical).digest('hex');
}

test('TLS interne : serveur HTTPS cote nginx, backend https verifie par la CA', async () => {
  const pki = makePki();
  try {
    const seen = [];
    const backend = https.createServer({ cert: pki.read('server.crt'), key: pki.read('server.key') },
      (req, res) => { seen.push(req.url); res.writeHead(200, { 'content-type': 'application/json' }); res.end('{}'); });
    await new Promise((r) => backend.listen(0, '127.0.0.1', r)); servers.push(backend);
    const origin = new URL(`https://localhost:${backend.address().port}`);
    const mk = (extra) => createServer({ atmId: ATM_ID, secret: SECRET, origin,
      maxBodyBytes: 1024 * 1024, timeoutMs: 2000, tls: { cert: pki.read('server.crt'), key: pki.read('server.key') }, ...extra });

    const good = mk({ backendCa: pki.read('ca.crt') });
    await new Promise((r) => good.listen(0, '127.0.0.1', r)); servers.push(good);
    const goodUrl = `https://localhost:${good.address().port}/auth/challenge`;
    assert.equal(await request(goodUrl, pki.read('ca.crt')), 200);
    assert.deepEqual(seen, ['/auth/challenge']);
    // cote nginx : le client doit lui aussi verifier le signer (CA inconnue -> echec)
    await assert.rejects(request(goodUrl, pki.read('otherca.crt')), /certificate/i);
    // texte clair vers le port TLS : aucune reponse HTTP
    await assert.rejects(new Promise((resolve, reject) => {
      const req = http.request({ host: '127.0.0.1', port: good.address().port, method: 'POST', path: '/auth/challenge', timeout: 2000 },
        (res) => resolve(res.statusCode));
      req.on('error', reject); req.on('timeout', () => req.destroy(new Error('timeout'))); req.end('{}');
    }));

    // AC du backend inconnue du signer : le relais echoue (502), la requete n'atteint pas le backend
    const before = seen.length;
    const untrusting = mk({ backendCa: pki.read('otherca.crt') });
    await new Promise((r) => untrusting.listen(0, '127.0.0.1', r)); servers.push(untrusting);
    assert.equal(await request(`https://localhost:${untrusting.address().port}/auth/challenge`, pki.read('ca.crt')), 502);
    // nom non couvert par le certificat : refus (verification du nom)
    const wrongName = mk({ backendCa: pki.read('ca.crt'), origin: new URL(`https://127.0.0.2:${backend.address().port}`) });
    await new Promise((r) => wrongName.listen(0, '127.0.0.1', r)); servers.push(wrongName);
    assert.equal(await request(`https://localhost:${wrongName.address().port}/auth/challenge`, pki.read('ca.crt')), 502);
    assert.equal(seen.length, before);
  } finally {
    rmSync(pki.dir, { recursive: true, force: true });
  }
});

test('mTLS interne : certificat client obligatoire et presente au backend', async () => {
  const pki = makePki();
  try {
    let peer;
    const backend = https.createServer({
      cert: pki.read('server.crt'), key: pki.read('server.key'),
      ca: pki.read('ca.crt'), requestCert: true, rejectUnauthorized: true,
    }, (req, res) => {
      peer = req.socket.getPeerCertificate();
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end('{}');
    });
    await new Promise((r) => backend.listen(0, '127.0.0.1', r)); servers.push(backend);
    const origin = new URL(`https://localhost:${backend.address().port}`);
    const signer = createServer({
      atmId: ATM_ID, secret: SECRET, origin, maxBodyBytes: 1024 * 1024, timeoutMs: 2000,
      backendCa: pki.read('ca.crt'),
      tls: { cert: pki.read('server.crt'), key: pki.read('server.key'),
        ca: pki.read('ca.crt'), requestCert: true, rejectUnauthorized: true },
      client: { cert: pki.read('client.crt'), key: pki.read('client.key') },
    });
    await new Promise((r) => signer.listen(0, '127.0.0.1', r)); servers.push(signer);
    const url = `https://localhost:${signer.address().port}/auth/challenge`;

    // Un DAB sans certificat client est refuse des la poignee de main.
    await assert.rejects(request(url, pki.read('ca.crt')));
    assert.equal(peer, undefined);
    // Avec le certificat client : accepte, et le backend recoit ce meme certificat.
    assert.equal(await request(url, pki.read('ca.crt'), '{}',
      { cert: pki.read('client.crt'), key: pki.read('client.key') }), 200);
    assert.equal(peer.subject.CN, 'client');
  } finally {
    rmSync(pki.dir, { recursive: true, force: true });
  }
});

test('query string is signed and relayed unchanged', async () => {
  let seenPath;
  const { signerOrigin } = await pair(async (req, res) => {
    seenPath = req.url;
    assert.equal(req.url, '/auth/challenge?x=1&y=%2F');
    assert.equal(req.headers['x-atm-signature'], querySignature(
      SECRET, ATM_ID, req.headers['x-atm-timestamp'], req.headers['x-atm-nonce'],
      '/auth/challenge', Buffer.alloc(0), 'x=1&y=%2F'));
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end('{}');
  });
  const response = await fetch(`${signerOrigin}/auth/challenge?x=1&y=%2F`, {
    method: 'POST', headers: { 'content-type': 'application/json',
      'x-atm-signature': 'injected', 'x-atm-nonce': 'injected' },
  });
  assert.equal(response.status, 200);
  assert.equal(seenPath, '/auth/challenge?x=1&y=%2F');
  // La query fait partie du texte signe : la changer change la signature.
  assert.notEqual(querySignature(SECRET, ATM_ID, '1700000000', VECTOR_NONCE,
    '/auth/challenge', Buffer.alloc(0), ''),
  querySignature(SECRET, ATM_ID, '1700000000', VECTOR_NONCE,
    '/auth/challenge', Buffer.alloc(0), 'x=1'));
  // Cross-language vector: security/tests/test_atm_auth.py asserts the same value.
  assert.equal(signRequest(SECRET, ATM_ID, '1700000000', VECTOR_NONCE,
    '/auth/challenge', Buffer.alloc(0), 'x=1'),
  'e5271329175acbfc965b8b1e9e6a44456ae1c170846c5ed513ed045df932215b');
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
      req.headers['x-atm-nonce'], 'POST', req.url,
      createHash('sha256').update(raw).digest('hex')].join('\n');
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
    ['/auth/challenge', 'GET'], ['/enroll', 'POST'], ['/auth/challenge/', 'POST'],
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
    // The ATM signature hashes the exact bytes the backend received.
    assert.equal(req.headers['x-atm-signature'], signRequest(
      SECRET, ATM_ID, req.headers['x-atm-timestamp'], req.headers['x-atm-nonce'],
      req.url, Buffer.concat(chunks)));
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

test('empty body is signed over the hash of empty bytes', async () => {
  const { signerOrigin } = await pair(async (req, res) => {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    assert.equal(Buffer.concat(chunks).length, 0);
    const canonical = [ATM_ID, req.headers['x-atm-timestamp'],
      req.headers['x-atm-nonce'], 'POST', req.url, EMPTY_SHA256].join('\n');
    assert.equal(req.headers['x-atm-signature'],
      createHmac('sha256', SECRET).update(canonical).digest('hex'));
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end('{}');
  });
  const response = await fetch(`${signerOrigin}/auth/challenge`, {
    method: 'POST', headers: { 'content-type': 'application/json' },
  });
  assert.equal(response.status, 200);
});

test('newHeaders signature depends on the body', () => {
  const a = newHeaders({ atmId: ATM_ID, secret: SECRET }, '/auth/challenge', Buffer.from('{"a":1}'), 1700000000000);
  const canonical = [ATM_ID, '1700000000', a['X-ATM-Nonce'], 'POST', '/auth/challenge',
    createHash('sha256').update('{"a":1}').digest('hex')].join('\n');
  assert.equal(a['X-ATM-Signature'], createHmac('sha256', SECRET).update(canonical).digest('hex'));
});
