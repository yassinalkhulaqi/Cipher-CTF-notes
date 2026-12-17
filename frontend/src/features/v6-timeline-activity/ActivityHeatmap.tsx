import { useRef, type KeyboardEvent, type ReactElement } from "react";
import { CalendarDays } from "lucide-react";

import {
  HEAT_LEVELS,
  WEEKDAY_LABELS,
  type ActivityHeatmap as HeatmapModel,
} from "./types";
import {
  busiestWeekday,
  calendarWeeks,
  heatmapCell,
  intensityLabel,
} from "./heatmap";

export interface ActivityHeatmapProps {
  heatmap: HeatmapModel;
}

export function ActivityHeatmap({
  heatmap,
}: ActivityHeatmapProps): ReactElement {
  const cellRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const weeks = calendarWeeks(heatmap);
  const columns = weeks.length;
  const firstFocusable = weeks.flat().findIndex((entry) => entry !== null);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>): void => {
    const target = event.target as HTMLElement;
    const raw = target.dataset.flatIndex;
    if (raw === undefined) return;
    const index = Number(raw);
    let next = index;
    if (event.key === "ArrowRight") next = index + 1;
    else if (event.key === "ArrowLeft") next = index - 1;
    else if (event.key === "ArrowDown") next = index + 7;
    else if (event.key === "ArrowUp") next = index - 7;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = columns * 7 - 1;
    else return;
    event.preventDefault();
    const direction = next > index ? 1 : -1;
    let probe = Math.max(0, Math.min(columns * 7 - 1, next));
    while (probe >= 0 && probe < columns * 7) {
      const candidate = cellRefs.current[probe];
      if (candidate !== undefined && candidate !== null) {
        candidate.focus();
        return;
      }
      probe += direction;
    }
  };

  return (
    <section className="ta-heatmap" aria-labelledby="ta-heatmap-title">
      <h3 id="ta-heatmap-title" className="ta-card-title">
        <CalendarDays aria-hidden="true" size={14} />
        Activity heatmap
      </h3>
      <p className="ta-heatmap-meta">
        {heatmap.total} dated events over {heatmap.cells.length} days
        {heatmap.undated > 0 ? ` · ${heatmap.undated} undated` : ""}
        {heatmap.peakDate ? ` · peak ${heatmap.peakDate}` : ""}
      </p>
      {heatmap.cells.length === 0 ? (
        <p className="ta-empty" role="status">
          No dated events yet.
        </p>
      ) : (
        <>
          <div
            className="ta-heat-grid"
            role="grid"
            aria-label="Activity by day"
            onKeyDown={onKeyDown}
          >
            <div className="ta-heat-weekdays" role="row" aria-hidden="true">
              {WEEKDAY_LABELS.map((label) => (
                <span key={label} className="ta-heat-weekday">
                  {label}
                </span>
              ))}
            </div>
            <div className="ta-heat-weeks" role="rowgroup">
              {weeks.map((week, weekIndex) => (
                <div
                  key={`week-${weekIndex}`}
                  className="ta-heat-week"
                  role="row"
                >
                  {week.map((date, dayIndex) => {
                    const flatIndex = weekIndex * 7 + dayIndex;
                    const cell =
                      date === null ? null : heatmapCell(heatmap, date);
                    if (cell === null || date === null) {
                      return (
                        <span
                          key={`empty-${weekIndex}-${dayIndex}`}
                          className="ta-heat-cell ta-heat-empty"
                          role="gridcell"
                          aria-hidden="true"
                        />
                      );
                    }
                    return (
                      <span key={date} className="ta-heat-slot" role="gridcell">
                        <button
                          type="button"
                          className="ta-heat-cell"
                          data-level={cell.level}
                          data-flat-index={flatIndex}
                          tabIndex={flatIndex === firstFocusable ? 0 : -1}
                          ref={(node) => {
                            cellRefs.current[flatIndex] = node;
                          }}
                          aria-label={`${date}: ${cell.count} events, ${intensityLabel(cell.level)}`}
                          title={`${date}: ${cell.count} events`}
                        >
                          <span aria-hidden="true">{cell.count}</span>
                        </button>
                      </span>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>
          <div className="ta-heat-legend" aria-label="Heat levels">
            <span className="ta-legend-label">less</span>
            {Array.from({ length: HEAT_LEVELS + 1 }, (_, level) => (
              <span
                key={level}
                className="ta-heat-swatch"
                data-level={level}
                aria-label={intensityLabel(level)}
              />
            ))}
            <span className="ta-legend-label">more</span>
          </div>
          <p className="ta-heatmap-foot">
            Busiest weekday: {busiestWeekday(heatmap) || "none"}
          </p>
        </>
      )}
    </section>
  );
}
