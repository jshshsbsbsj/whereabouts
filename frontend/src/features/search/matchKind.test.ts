import { describe, expect, it } from 'vitest';
import { matchKindLabel, matchScoreLabel } from './matchKind';

describe('matchKindLabel', () => {
  it('labels each v2 match kind for its badge', () => {
    expect(matchKindLabel('category')).toBe('Category');
    expect(matchKindLabel('semantic')).toBe('Semantic');
    expect(matchKindLabel('open_vocab')).toBe('Open-vocab');
  });
  it('does not guess a kind the backend did not claim', () => {
    expect(matchKindLabel(undefined)).toBeNull();
    expect(matchKindLabel(null)).toBeNull();
  });
});

describe('matchScoreLabel', () => {
  it('shows a raw similarity score for semantic/open-vocab hits', () => {
    expect(matchScoreLabel('semantic', 0.823)).toBe('similarity score 0.82');
    expect(matchScoreLabel('open_vocab', 0.5)).toBe('similarity score 0.50');
  });
  it('never dresses a score up as confidence for category hits or missing scores', () => {
    expect(matchScoreLabel('category', 0.9)).toBeNull();
    expect(matchScoreLabel('semantic', null)).toBeNull();
    expect(matchScoreLabel('semantic', undefined)).toBeNull();
    expect(matchScoreLabel(undefined, 0.9)).toBeNull();
  });
});
