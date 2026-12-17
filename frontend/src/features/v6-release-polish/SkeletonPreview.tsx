import {
  describeSkeleton,
  skeletonHeight,
  type SkeletonLayout,
} from "./surfaces";

export interface SkeletonPreviewProps {
  layout: SkeletonLayout;
  animated?: boolean;
}

export function SkeletonPreview({
  layout,
  animated = true,
}: SkeletonPreviewProps) {
  const label = layout.label || describeSkeleton(layout);
  return (
    <figure className="rp-skeleton-figure">
      <div
        className={`rp-skeleton${animated ? " rp-skeleton--animated" : ""}`}
        role="status"
        aria-busy="true"
        aria-label={label}
        style={{ minHeight: `${skeletonHeight(layout)}px` }}
      >
        {layout.blocks.map((block, index) => (
          <div
            key={`${block.kind}-${index}`}
            className={`rp-skeleton__block rp-skeleton__block--${block.kind}`}
            aria-hidden="true"
            style={{ width: `${block.width}%`, height: `${block.height}px` }}
          >
            {block.kind === "text" &&
              Array.from({ length: block.lines }, (_, line) => (
                <span
                  key={line}
                  className="rp-skeleton__line"
                  style={{ width: `${Math.max(30, block.width - line * 8)}%` }}
                />
              ))}
          </div>
        ))}
      </div>
      <figcaption className="rp-skeleton-figure__caption">
        {layout.name} · {label}
      </figcaption>
    </figure>
  );
}
