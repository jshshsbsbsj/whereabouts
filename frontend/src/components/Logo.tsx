import { useId } from 'react';

export const WHEREABOUTS_SLOGAN = 'Your world, remembered.';

interface LogoProps {
  /** `mark` = symbol only, `lockup` = symbol + serif wordmark + slogan. */
  variant?: 'mark' | 'lockup';
  /** Height/width of the mark in px. */
  size?: number;
  /** Pin drop-in + heart pulse + pupil glance (off under reduced motion). */
  animated?: boolean;
  /** `ink` for paper backgrounds, `cream` for ink-navy panels. */
  tone?: 'ink' | 'cream';
  className?: string;
}

/**
 * WHEREABOUTS mark — Memory Atlas identity.
 * A bold Thread-Red location pin (where) with a Paper-Cream heart cut
 * out of its body (the things you love) and a red pupil dot glancing
 * sideways (the eye that saw it last). Negative space keeps the
 * silhouette readable at 16px. Pure inline SVG, works offline.
 */
export function LogoMark({
  size = 40,
  animated = true,
  className,
}: Omit<LogoProps, 'variant' | 'tone'>) {
  const uid = useId().replace(/[^a-zA-Z0-9]/g, '');
  const pinGrad = `wa-pin-${uid}`;
  const pinPath =
    'M32 59C20.5 47.5 11 38.2 11 26.5a21 21 0 1 1 42 0C53 38.2 43.5 47.5 32 59Z';
  const heartPath =
    'M32 44.2C25.2 37.4 20 32.7 20 26.9C20 21.9 23.8 18.1 28 18.1C30.2 18.1 31.6 19.3 32 20.7C32.4 19.3 33.8 18.1 36 18.1C40.2 18.1 44 21.9 44 26.9C44 32.7 38.8 37.4 32 44.2Z';

  return (
    <svg
      className={`wa-logo${animated ? ' wa-logo-animated' : ''}${className ? ` ${className}` : ''}`}
      width={size}
      height={size}
      viewBox="0 0 64 64"
      role="img"
      aria-label="WHEREABOUTS logo"
      focusable="false"
    >
      <defs>
        <linearGradient id={pinGrad} x1="0.15" y1="0" x2="0.6" y2="1">
          <stop offset="0" stopColor="#e5322d" />
          <stop offset="0.55" stopColor="#d9231f" />
          <stop offset="1" stopColor="#b90f14" />
        </linearGradient>
      </defs>
      <g className="wa-logo-pin">
        <path d={pinPath} fill={`url(#${pinGrad})`} />
        <path className="wa-logo-heart" d={heartPath} fill="#f7f1e3" />
        <g className="wa-logo-pupil">
          <path d="M38.6 23.4 45.4 20.2 40.6 28.6Z" fill="#d9231f" />
          <circle cx="35.6" cy="26.6" r="4.7" fill="#d9231f" />
        </g>
      </g>
    </svg>
  );
}

export default function Logo({
  variant = 'lockup',
  size = 46,
  animated = true,
  tone = 'ink',
  className,
}: LogoProps) {
  if (variant === 'mark') {
    return <LogoMark size={size} animated={animated} className={className} />;
  }
  return (
    <span className={`wa-lockup wa-lockup-${tone}${className ? ` ${className}` : ''}`}>
      <LogoMark size={size} animated={animated} />
      <span className="wa-lockup-text">
        <span className="wa-wordmark">WHEREABOUTS</span>
        <span className="wa-slogan">
          {WHEREABOUTS_SLOGAN}
          <svg
            className="wa-slogan-thread"
            viewBox="0 0 120 7"
            preserveAspectRatio="none"
            aria-hidden="true"
            focusable="false"
          >
            <path d="M2 4.6C34 1.6 82 1.2 118 3.4" fill="none" stroke="#d9231f" strokeWidth="2.1" strokeLinecap="round" pathLength={100} />
          </svg>
        </span>
      </span>
    </span>
  );
}
