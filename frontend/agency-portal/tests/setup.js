import '@testing-library/jest-dom/vitest';
import { afterEach } from 'vitest';
import { cleanup } from '@testing-library/react';

// Pas de globals vitest : le nettoyage du DOM entre les tests est explicite.
afterEach(() => cleanup());
