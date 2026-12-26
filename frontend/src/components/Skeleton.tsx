interface Props {
  height?: number | string;
  width?: number | string;
  radius?: number | string;
  label?: string;
}

/** Shimmer placeholder; render only while real data is loading. */
export default function Skeleton({ height = 16, width = '100%', radius, label }: Props) {
  return (
    <div
      className="skeleton"
      style={{ height, width, borderRadius: radius }}
      role={label ? 'status' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    />
  );
}

export function SceneCardSkeleton() {
  return (
    <div className="card" style={{ overflow: 'hidden' }} aria-hidden="true">
      <Skeleton height={180} radius={0} />
      <div style={{ padding: '15px 17px 17px', display: 'grid', gap: 9 }}>
        <Skeleton height={17} width="65%" />
        <Skeleton height={13} width="45%" />
        <Skeleton height={22} width="80%" radius={999} />
      </div>
    </div>
  );
}
