import { createHash, createHmac, randomBytes } from 'node:crypto';

export const ROUTES = new Set([
  '/auth/challenge',
  '/verify',
  '/auth/totp/verify',
  '/withdrawals/authorize',
]);

const TRANSACTION_FIELDS = [
  'account_id', 'amount', 'atm_id', 'challenge_id', 'client_id',
  'idempotency_key', 'session_id',
];

export function bodySha256(body) {
  return createHash('sha256').update(body).digest('hex');
}

// E3-5: the signature covers the whole request target, so a query string cannot
// be added or changed after signing. No query = path only (same vector as before).
export function requestTarget(path, query = '') {
  return query ? `${path}?${query}` : path;
}

export function signRequest(secret, atmId, timestamp, nonce, path, body, query = '') {
  const canonical = [atmId, String(timestamp), nonce, 'POST',
    requestTarget(path, query), bodySha256(body)];
  if (canonical.some((part) => part.includes('\n'))) {
    throw new Error('Invalid signature field');
  }
  return createHmac('sha256', secret).update(canonical.join('\n'), 'utf8').digest('hex');
}

export function transactionSignature(secret, atmId, body) {
  let payload;
  try {
    payload = JSON.parse(body.toString('utf8'));
  } catch {
    throw new TypeError('Invalid JSON transaction');
  }
  if (payload === null || typeof payload !== 'object' || Array.isArray(payload)) {
    throw new TypeError('Invalid JSON transaction');
  }
  if (typeof payload.amount !== 'string' ||
      !/^(?:0|[1-9]\d{0,11})\.\d{2}$/.test(payload.amount)) {
    throw new TypeError('Amount must be a two-decimal string');
  }
  const fields = { ...payload, atm_id: atmId };
  const canonical = ['withdrawal'];
  for (const field of TRANSACTION_FIELDS) {
    if (typeof fields[field] !== 'string' || fields[field].includes('\n')) {
      throw new TypeError('Invalid transaction field');
    }
    canonical.push(`${field}=${fields[field]}`);
  }
  const digest = createHash('sha256').update(canonical.join('\n'), 'utf8').digest('hex');
  return createHmac('sha256', secret).update(digest, 'ascii').digest('hex');
}

export function newHeaders(config, path, body, now = Date.now(), query = '') {
  const timestamp = String(Math.floor(now / 1000));
  const nonce = randomBytes(24).toString('hex');
  const headers = {
    'X-ATM-ID': config.atmId,
    'X-ATM-Timestamp': timestamp,
    'X-ATM-Nonce': nonce,
    'X-ATM-Signature': signRequest(
      config.secret, config.atmId, timestamp, nonce, path, body, query,
    ),
  };
  if (path === '/withdrawals/authorize') {
    headers['X-Transaction-Signature'] = transactionSignature(
      config.secret, config.atmId, body,
    );
  }
  return headers;
}
