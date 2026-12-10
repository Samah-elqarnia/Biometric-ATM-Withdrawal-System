import { get } from './api.js';

export const getMetrics = () => get('/metrics');
export const getRealMetrics = () => get('/metrics/real');
