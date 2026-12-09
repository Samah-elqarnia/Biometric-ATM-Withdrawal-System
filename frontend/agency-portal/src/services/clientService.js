import { get, post, putForm, del } from './api.js';

const q = (params) => new URLSearchParams(params).toString();
const enc = encodeURIComponent;

export const listClients = ({ limit = 50, offset = 0 } = {}) => get(`/clients?${q({ limit, offset })}`);

export const getClient = (clientId) => get(`/clients/${enc(clientId)}`);

export const listTransactions = (clientId, { limit = 20, offset = 0 } = {}) =>
  get(`/clients/${enc(clientId)}/transactions?${q({ limit, offset })}`);

export const suspendAccount = (accountId) => post(`/accounts/${enc(accountId)}/suspend`);

export const reactivateAccount = (accountId) => post(`/accounts/${enc(accountId)}/reactivate`);

export function updateTemplate(templateId, faceImage, fingerprintImage) {
  const form = new FormData();
  form.append('face_image', faceImage);
  form.append('fingerprint_image', fingerprintImage);
  return putForm(`/templates/${enc(templateId)}`, form);
}

export const revokeTemplate = (templateId) => del(`/templates/${enc(templateId)}`);

export const deleteClient = (clientId) => del(`/clients/${enc(clientId)}`);
