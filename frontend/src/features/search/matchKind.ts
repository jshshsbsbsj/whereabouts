import type { MatchKind } from '../../lib/types';

/** Badge wording for how a search hit matched. Null = backend didn't say
    (v1 payload) — we don't guess a kind it didn't claim. */
export function matchKindLabel(kind: MatchKind | undefined | null): string | null {
  switch (kind) {
    case 'category':
      return 'Category';
    case 'semantic':
      return 'Semantic';
    case 'open_vocab':
      return 'Open-vocab';
    default:
      return null;
  }
}

export function matchKindClass(kind: MatchKind | undefined | null): string {
  switch (kind) {
    case 'semantic':
      return 'wa-match-badge wa-match-badge--semantic';
    case 'open_vocab':
      return 'wa-match-badge wa-match-badge--open-vocab';
    default:
      return 'wa-match-badge wa-match-badge--category';
  }
}

/**
 * Similarity score for semantic hits, shown as a raw score —
 * never as a confidence percentage, because it isn't one. Category hits
 * already carry detection confidence, so no score is shown for them.
 */
export function matchScoreLabel(
  kind: MatchKind | undefined | null,
  score: number | null | undefined,
): string | null {
  if (kind !== 'semantic' && kind !== 'open_vocab') return null;
  if (score == null || !Number.isFinite(score)) return null;
  return `similarity score ${score.toFixed(2)}`;
}

/** One honest line explaining what each match kind does and doesn't mean.
    Only category and semantic matches exist today — there is no
    open-vocabulary detector; the 'open_vocab' badge kind is kept for
    API compatibility only. */
export const MATCH_KIND_EXPLAINER =
  'Category = the detector recognised that category. Semantic = visually similar to your words. ' +
  'None of them prove it is the same physical item.';
