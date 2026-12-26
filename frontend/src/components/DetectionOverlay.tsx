import { formatConfidence, prettyLabel } from '../lib/format';
import type { Detection } from '../lib/types';

interface Props {
  /** When given, the overlay renders its own image inside the wrapper.
      When omitted, boxes are rendered bare and must sit inside a
      position:relative stage whose img is block / width:100% / height:auto. */
  src?: string;
  alt?: string;
  detections: Detection[];
  selectedId?: string | null;
  /** Aliases accepted for the detail page. */
  activeId?: string | null;
  highlightedId?: string | null;
  onSelect?: (id: string | null) => void;
  showLabels?: boolean;
}

/**
 * Evidence overlay. The wrapper is position:relative and the image is
 * block / width:100% / height:auto, so the wrapper box exactly matches the
 * rendered image content box (same aspect ratio). Normalized 0..1 boxes
 * therefore map correctly as percentage offsets at any display size.
 */
export default function DetectionOverlay({
  src,
  alt = '',
  detections,
  selectedId,
  activeId,
  highlightedId,
  onSelect,
  showLabels = true,
}: Props) {
  const selected = selectedId ?? activeId ?? highlightedId ?? null;
  const visible = detections.filter((d) => !d.is_hidden);
  const boxes = visible.map((d, i) => {
    const isSelected = d.id === selected;
    const label = d.display_label || d.class_label;
    return (
      <button
        key={d.id}
        type="button"
        className={`detection-box${isSelected ? ' selected' : ''}${d.y1 < 0.08 ? ' flip-label' : ''}`}
        style={{
          left: `${d.x1 * 100}%`,
          top: `${d.y1 * 100}%`,
          width: `${Math.max(0, d.x2 - d.x1) * 100}%`,
          height: `${Math.max(0, d.y2 - d.y1) * 100}%`,
          animationDelay: `${i * 70}ms`,
        }}
        aria-pressed={isSelected}
        aria-label={`${prettyLabel(label)}, ${formatConfidence(d.confidence)} confidence`}
        onClick={() => onSelect?.(isSelected ? null : d.id)}
      >
        {showLabels ? (
          <span className="detection-box-label">
            {prettyLabel(label)} {formatConfidence(d.confidence)}
          </span>
        ) : null}
      </button>
    );
  });

  if (!src) return <>{boxes}</>;
  return (
    <div className="detection-overlay">
      <img src={src} alt={alt} />
      {boxes}
    </div>
  );
}
