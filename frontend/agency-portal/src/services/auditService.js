import { get } from './api.js';

export const listAuditEvents = ({ limit = 50, offset = 0 } = {}) =>
  get(`/audit/events?${new URLSearchParams({ limit, offset })}`);

export const getAuditIntegrity = () => get('/audit/integrity');
