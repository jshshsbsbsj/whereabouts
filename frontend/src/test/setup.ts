/**
 * Vitest setup (referenced by vite.config.ts `test.setupFiles`).
 * - jest-dom matchers (toBeInTheDocument, toHaveAttribute, ...)
 * - React Testing Library cleanup between tests
 * - jsdom gaps the app touches: window.scrollTo (App route change),
 *   matchMedia / ResizeObserver (defensive; not all pages use them).
 */
import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

afterEach(() => {
  cleanup();
});

if (typeof window !== 'undefined') {
  // jsdom implements scrollTo as a "not implemented" stub that logs errors.
  window.scrollTo = vi.fn();

  if (!window.matchMedia) {
    window.matchMedia = (query: string): MediaQueryList =>
      ({
        matches: false,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(() => false),
      }) as MediaQueryList;
  }

  const w = window as unknown as Record<string, unknown>;
  if (!w.ResizeObserver) {
    class ResizeObserverStub {
      observe = vi.fn();
      unobserve = vi.fn();
      disconnect = vi.fn();
    }
    w.ResizeObserver = ResizeObserverStub;
  }
}
