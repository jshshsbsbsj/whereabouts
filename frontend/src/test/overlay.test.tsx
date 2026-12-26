/**
 * DetectionOverlay (evidence boxes): normalized 0..1 coords must map to exact
 * percentage offsets, hidden detections must not render, and selection must
 * work by click and keyboard (boxes are native <button>s with aria-pressed).
 */
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import DetectionOverlay from '../components/DetectionOverlay';
import { makeDetection } from './fixtures';

describe('DetectionOverlay positioning', () => {
  it('maps normalized coords to exact percentage left/top/width/height', () => {
    // Binary-friendly fractions so percentages are exact: 25 / 12.5 / 50 / 50.
    render(<DetectionOverlay detections={[makeDetection()]} />);
    const box = screen.getByRole('button', { name: /Backpack, 87% confidence/ });
    expect(box.style.left).toBe('25%');
    expect(box.style.top).toBe('12.5%');
    expect(box.style.width).toBe('50%');
    expect(box.style.height).toBe('50%');
  });

  it('clamps degenerate (inverted) boxes to zero size instead of negative', () => {
    render(
      <DetectionOverlay detections={[makeDetection({ x1: 0.8, x2: 0.2, y1: 0.9, y2: 0.1 })]} />,
    );
    const box = screen.getByRole('button');
    expect(box.style.width).toBe('0%');
    expect(box.style.height).toBe('0%');
  });

  it('flips the label below the box when it sits near the top edge (y1 < 0.08)', () => {
    render(
      <DetectionOverlay
        detections={[
          makeDetection({ id: 'top', y1: 0.02, y2: 0.3 }),
          makeDetection({ id: 'mid', class_label: 'cup', y1: 0.5, y2: 0.8 }),
        ]}
      />,
    );
    expect(screen.getByRole('button', { name: /Backpack/ })).toHaveClass('flip-label');
    expect(screen.getByRole('button', { name: /Cup/ })).not.toHaveClass('flip-label');
  });
});

describe('DetectionOverlay rendering rules', () => {
  it('does not render hidden detections', () => {
    render(
      <DetectionOverlay
        detections={[
          makeDetection({ id: 'shown' }),
          makeDetection({ id: 'hidden', class_label: 'cup', is_hidden: true }),
        ]}
      />,
    );
    expect(screen.getAllByRole('button')).toHaveLength(1);
    expect(screen.queryByRole('button', { name: /Cup/ })).not.toBeInTheDocument();
  });

  it('prefers display_label over class_label, in label text and aria-label', () => {
    render(<DetectionOverlay detections={[makeDetection({ display_label: 'school bag' })]} />);
    const box = screen.getByRole('button', { name: 'School bag, 87% confidence' });
    expect(box).toHaveTextContent('School bag 87%');
  });

  it('showLabels=false hides the visible label but keeps the accessible name', () => {
    render(<DetectionOverlay detections={[makeDetection()]} showLabels={false} />);
    const box = screen.getByRole('button', { name: 'Backpack, 87% confidence' });
    expect(box).toHaveTextContent('');
  });

  it('renders its own image inside the overlay wrapper when src is given', () => {
    const { container } = render(
      <DetectionOverlay src="/api/v1/scenes/scene-1/image?variant=normalized" alt="Desk" detections={[makeDetection()]} />,
    );
    const img = screen.getByRole('img', { name: 'Desk' });
    expect(img).toHaveAttribute('src', '/api/v1/scenes/scene-1/image?variant=normalized');
    expect(container.querySelector('.detection-overlay')).toContainElement(img);
  });

  it('renders bare boxes (no img) when src is omitted', () => {
    render(<DetectionOverlay detections={[makeDetection()]} />);
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    expect(screen.getByRole('button')).toBeInTheDocument();
  });
});

describe('DetectionOverlay selection', () => {
  it('marks the selected box with .selected and aria-pressed=true, others false', () => {
    render(
      <DetectionOverlay
        detections={[makeDetection({ id: 'a' }), makeDetection({ id: 'b', class_label: 'cup' })]}
        selectedId="b"
      />,
    );
    const a = screen.getByRole('button', { name: /Backpack/ });
    const b = screen.getByRole('button', { name: /Cup/ });
    expect(b).toHaveClass('selected');
    expect(b).toHaveAttribute('aria-pressed', 'true');
    expect(a).not.toHaveClass('selected');
    expect(a).toHaveAttribute('aria-pressed', 'false');
  });

  it('accepts activeId / highlightedId aliases, selectedId taking precedence', () => {
    const { rerender } = render(
      <DetectionOverlay detections={[makeDetection({ id: 'a' })]} activeId="a" />,
    );
    expect(screen.getByRole('button')).toHaveAttribute('aria-pressed', 'true');
    rerender(<DetectionOverlay detections={[makeDetection({ id: 'a' })]} highlightedId="a" />);
    expect(screen.getByRole('button')).toHaveAttribute('aria-pressed', 'true');
    rerender(
      <DetectionOverlay detections={[makeDetection({ id: 'a' })]} selectedId={null} activeId="a" />,
    );
    // selectedId ?? activeId: explicit null falls through to the alias.
    expect(screen.getByRole('button')).toHaveAttribute('aria-pressed', 'true');
  });

  it('click selects an unselected box and deselects the selected one', () => {
    const onSelect = vi.fn();
    const { rerender } = render(
      <DetectionOverlay detections={[makeDetection({ id: 'a' })]} onSelect={onSelect} />,
    );
    fireEvent.click(screen.getByRole('button'));
    expect(onSelect).toHaveBeenCalledWith('a');

    rerender(
      <DetectionOverlay detections={[makeDetection({ id: 'a' })]} selectedId="a" onSelect={onSelect} />,
    );
    fireEvent.click(screen.getByRole('button'));
    expect(onSelect).toHaveBeenLastCalledWith(null);
  });

  it('boxes are native, focusable, tabbable buttons (keyboard activation is platform behavior)', () => {
    // jsdom does not synthesize click from Enter/Space on buttons (verified),
    // so unit-level we assert the semantics that guarantee keyboard operation
    // in a real browser; e2e/whereabouts.e2e.ts presses Enter for real.
    render(<DetectionOverlay detections={[makeDetection({ id: 'a' })]} onSelect={vi.fn()} />);
    const box = screen.getByRole('button');
    expect(box.tagName).toBe('BUTTON');
    expect(box).toHaveAttribute('type', 'button');
    expect(box).not.toBeDisabled();
    expect(box.tabIndex).toBe(0);
    box.focus();
    expect(box).toHaveFocus();
  });
});
