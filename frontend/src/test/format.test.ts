/** Format helpers (src/lib/format.ts) — pure functions, boundary-focused. */
import { describe, expect, it } from 'vitest';
import {
  formatBytes,
  formatConfidence,
  formatDate,
  formatDateTime,
  plural,
  prettyLabel,
} from '../lib/format';

describe('formatDate / formatDateTime', () => {
  it('renders an em dash for null, undefined, empty and invalid input', () => {
    for (const bad of [null, undefined, '', 'not-a-date']) {
      expect(formatDate(bad)).toBe('—');
      expect(formatDateTime(bad)).toBe('—');
    }
  });

  it('formats a valid ISO timestamp with day, month and year', () => {
    const out = formatDate('2026-12-20T10:00:00Z');
    expect(out).toContain('2026');
    expect(out).not.toBe('—');
    expect(formatDateTime('2026-12-20T10:00:00Z')).toContain('2026');
  });
});

describe('formatBytes', () => {
  it('renders an em dash for null/undefined/non-finite', () => {
    expect(formatBytes(null)).toBe('—');
    expect(formatBytes(undefined)).toBe('—');
    expect(formatBytes(Number.NaN)).toBe('—');
    expect(formatBytes(Number.POSITIVE_INFINITY)).toBe('—');
  });

  it('formats bytes and each unit boundary', () => {
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1023)).toBe('1023 B');
    expect(formatBytes(1024)).toBe('1.0 KB');
    expect(formatBytes(1536)).toBe('1.5 KB');
    expect(formatBytes(1024 * 1024)).toBe('1.0 MB');
    expect(formatBytes(5 * 1024 * 1024 * 1024)).toBe('5.0 GB');
  });

  it('drops the decimal at >= 100 of a unit', () => {
    expect(formatBytes(150 * 1024)).toBe('150 KB');
    expect(formatBytes(99.9 * 1024)).toBe('99.9 KB');
  });
});

describe('formatConfidence', () => {
  it('rounds to whole percent', () => {
    expect(formatConfidence(0)).toBe('0%');
    expect(formatConfidence(0.874)).toBe('87%');
    expect(formatConfidence(0.875)).toBe('88%');
    expect(formatConfidence(1)).toBe('100%');
  });
});

describe('prettyLabel', () => {
  it('capitalizes the first letter and trims', () => {
    expect(prettyLabel('backpack')).toBe('Backpack');
    expect(prettyLabel('dining table')).toBe('Dining table');
    expect(prettyLabel('  cup ')).toBe('Cup');
  });

  it('leaves empty/whitespace labels empty and preserves user casing beyond letter one', () => {
    expect(prettyLabel('')).toBe('');
    expect(prettyLabel('   ')).toBe('');
    expect(prettyLabel('my KEYS')).toBe('My KEYS');
  });
});

describe('plural', () => {
  it('picks singular only for exactly 1', () => {
    expect(plural(1, 'scene')).toBe('scene');
    expect(plural(0, 'scene')).toBe('scenes');
    expect(plural(2, 'scene')).toBe('scenes');
  });

  it('supports an explicit plural form', () => {
    expect(plural(1, 'category', 'categories')).toBe('category');
    expect(plural(3, 'category', 'categories')).toBe('categories');
  });
});
