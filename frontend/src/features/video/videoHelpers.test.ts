import { describe, expect, it } from 'vitest';
import { makeDetection } from '../../test/fixtures';
import {
  buildMarkers,
  detectionsAtTime,
  formatTimestampMs,
  nearestFrameTimestamp,
  parseSeekParam,
} from './videoHelpers';

describe('formatTimestampMs', () => {
  it('formats seconds, minutes and hours', () => {
    expect(formatTimestampMs(0)).toBe('0:00');
    expect(formatTimestampMs(4000)).toBe('0:04');
    expect(formatTimestampMs(83_000)).toBe('1:23');
    expect(formatTimestampMs(3_723_000)).toBe('1:02:03');
    expect(formatTimestampMs(599_999)).toBe('9:59');
  });
  it('renders an em dash for missing/invalid input', () => {
    expect(formatTimestampMs(null)).toBe('—');
    expect(formatTimestampMs(undefined)).toBe('—');
    expect(formatTimestampMs(Number.NaN)).toBe('—');
    expect(formatTimestampMs(-5)).toBe('—');
  });
});

describe('parseSeekParam', () => {
  it('accepts non-negative numbers only', () => {
    expect(parseSeekParam('4000')).toBe(4000);
    expect(parseSeekParam('0')).toBe(0);
    expect(parseSeekParam(null)).toBeNull();
    expect(parseSeekParam('')).toBeNull();
    expect(parseSeekParam('soon')).toBeNull();
    expect(parseSeekParam('-100')).toBeNull();
  });
});

describe('nearestFrameTimestamp', () => {
  it('picks the closest sampled frame, ties to the earlier one', () => {
    expect(nearestFrameTimestamp([0, 4000, 9000], 5000)).toBe(4000);
    expect(nearestFrameTimestamp([0, 4000], 2000)).toBe(0);
    expect(nearestFrameTimestamp([4000, 0], 2000)).toBe(0);
    expect(nearestFrameTimestamp([], 2000)).toBeNull();
  });
});

describe('detectionsAtTime', () => {
  const dets = [
    makeDetection({ id: 'a', class_label: 'cat', frame_timestamp_ms: 0 }),
    makeDetection({ id: 'b', class_label: 'cat', frame_timestamp_ms: 4000 }),
    makeDetection({ id: 'c', class_label: 'cup', frame_timestamp_ms: 4000 }),
    makeDetection({ id: 'd', class_label: 'dog', frame_timestamp_ms: 4000, is_hidden: true }),
    makeDetection({ id: 'e', class_label: 'book', frame_timestamp_ms: null }),
  ];
  it('returns visible detections from the nearest sampled frame', () => {
    const at = detectionsAtTime(dets, 5200);
    expect(at.timestampMs).toBe(4000);
    expect(at.detections.map((d) => d.id)).toEqual(['b', 'c']);
  });
  it('uses the frame list when provided, even for frames with no detections', () => {
    const at = detectionsAtTime(dets, 8600, [
      { timestamp_ms: 0, detection_count: 1 },
      { timestamp_ms: 4000, detection_count: 2 },
      { timestamp_ms: 9000, detection_count: 0 },
    ]);
    expect(at.timestampMs).toBe(9000);
    expect(at.detections).toEqual([]);
  });
  it('returns nothing when no detection is timestamped', () => {
    expect(detectionsAtTime([makeDetection()], 1000)).toEqual({
      timestampMs: null,
      detections: [],
    });
  });
});

describe('buildMarkers', () => {
  it('makes one "label at time" marker per label+frame, best confidence, time-sorted', () => {
    const markers = buildMarkers([
      makeDetection({ id: '1', class_label: 'cat', confidence: 0.6, frame_timestamp_ms: 4000 }),
      makeDetection({ id: '2', class_label: 'cat', confidence: 0.9, frame_timestamp_ms: 4000 }),
      makeDetection({ id: '3', class_label: 'cup', confidence: 0.8, frame_timestamp_ms: 0 }),
      makeDetection({ id: '4', class_label: 'dog', confidence: 0.99, frame_timestamp_ms: 2000, is_hidden: true }),
      makeDetection({ id: '5', class_label: 'book', confidence: 0.7, frame_timestamp_ms: null }),
    ]);
    expect(markers).toEqual([
      { timestampMs: 0, label: 'cup', detectionId: '3', confidence: 0.8 },
      { timestampMs: 4000, label: 'cat', detectionId: '2', confidence: 0.9 },
    ]);
    expect(`${markers[1].label} at ${formatTimestampMs(markers[1].timestampMs)}`).toBe('cat at 0:04');
  });
  it('prefers the user display label', () => {
    const markers = buildMarkers([
      makeDetection({ class_label: 'cat', display_label: 'Miso', frame_timestamp_ms: 1000 }),
    ]);
    expect(markers[0].label).toBe('Miso');
  });
});
