import { afterEach } from 'vitest';
import { cleanup } from '@testing-library/react';

// React 18 act() support in the jsdom test environment.
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

afterEach(() => {
  cleanup();
});
