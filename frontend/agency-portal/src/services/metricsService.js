import { get } from './api.js';

export const getMetrics = () => get('/metrics');
