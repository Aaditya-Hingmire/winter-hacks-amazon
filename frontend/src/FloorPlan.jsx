import React, { useMemo } from "react";

// Hall coordinates are metres with y = 0 at the entrance. SVG y grows downwards,
// so we flip: the stage (high y) is drawn at the top, the gate at the bottom.
const S = 20; // pixels per metre
const TABLE_R = 1.3;
const SEAT_R = TABLE_R + 0.5;

const COLD = [63, 109, 179];
const MID = [242, 240, 246];
const WARM = [226, 112, 42];

function mix(a, b, t) {
  return a.map((v, i) => Math.round(v + (b[i] - v) * t));
}
export function warmthColour(v) {
  const c = v < 0.5 ? mix(COLD, MID, v / 0.5) : mix(MID, WARM, (v - 0.5) / 0.5);
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

const AGE_CLASS = { elder: "seat-elder", senior: "seat-senior", child: "seat-child", adult: "seat-adult" };

export default function FloorPlan({
  hall, plan, guestsById, warmthGrid, showWarmth, moved, selectedTable, onSelectTable, focusGuest,
}) {
  const W = hall.width * S;
  const H = hall.height * S;
  const fy = (y) => (hall.height - y) * S;

  const heatCells = useMemo(() => {
    if (!warmthGrid) return null;
    const { step, values } = warmthGrid;
    const cells = [];
    values.forEach((row, r) =>
      row.forEach((v, c) =>
        cells.push(
          <rect key={`${r}-${c}`} x={(c * step - step / 2) * S} y={fy(r * step) - (step / 2) * S}
                width={step * S + 0.6} height={step * S + 0.6} fill={warmthColour(v)} />
        )
      )
    );
    return cells;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [warmthGrid, hall.height]);

  const focusTable = focusGuest && plan ? plan.assignment[focusGuest] : null;

  return (
    <svg className="floor" viewBox={`0 0 ${W} ${H}`} role="img"
         aria-label={`Floor plan of ${hall.name} with ${hall.tables.length} tables`}>
      <defs>
        <clipPath id="hall-clip"><rect x="0" y="0" width={W} height={H} rx="14" /></clipPath>
      </defs>
      <g clipPath="url(#hall-clip)">
        <rect x="0" y="0" width={W} height={H} className="hall-floor" />
        {showWarmth && <g className="heat" opacity="0.62" shapeRendering="crispEdges">{heatCells}</g>}
      </g>
      <rect x="1" y="1" width={W - 2} height={H - 2} rx="14" className="hall-edge" />

      {hall.stage && (
        <g>
          <rect x={(hall.stage.x - (hall.stage.w || 10) / 2) * S} y={fy(hall.stage.y + (hall.stage.h || 3) / 2)}
                width={(hall.stage.w || 10) * S} height={(hall.stage.h || 3) * S} rx="8" className="stage" />
          <text x={hall.stage.x * S} y={fy(hall.stage.y) + 5} className="stage-label">Mandap</text>
        </g>
      )}

      {hall.openings.map((o) => {
        // Put the label inside the hall, next to the wall the opening is on.
        const onLeft = o.x <= 1, onRight = o.x >= hall.width - 1;
        const side = onLeft || onRight;
        const lx = onLeft ? o.x * S + 16 : onRight ? o.x * S - 16 : o.x * S;
        const ly = side ? fy(o.y) : fy(o.y) - 32;
        return (
          <g key={o.id} className="opening">
            <circle cx={o.x * S} cy={fy(o.y)} r={22 * o.draught} />
            <text x={lx} y={ly} textAnchor="middle" dominantBaseline="middle"
                  transform={side ? `rotate(${onLeft ? -90 : 90} ${lx} ${ly})` : undefined}>{o.id}</text>
          </g>
        );
      })}

      {hall.heaters.map((h) => (
        <g key={h.id} className={`heater ${h.working === false ? "off" : ""}`} transform={`translate(${h.x * S},${fy(h.y)})`}>
          <title>{`Heater ${h.id}${h.working === false ? " (failed)" : ""}`}</title>
          <circle r="9" />
          <path d="M0,-6 C4,-2 4,3 0,6 C-4,3 -4,-2 0,-6 Z" className="flame" />
          {h.working === false && <path d="M-11,-11 L11,11 M11,-11 L-11,11" className="heater-x" />}
          <text y="22" className="heater-id">{h.id}</text>
        </g>
      ))}

      {hall.tables.map((t) => {
        const ids = plan?.tables?.[t.id] || [];
        const cx = t.x * S;
        const cy = fy(t.y);
        const isSel = selectedTable === t.id;
        const hasMoved = ids.some((g) => moved.has(g));
        return (
          <g key={t.id} className={`table zone-${t.zone} ${isSel ? "is-selected" : ""} ${focusTable === t.id ? "is-focus" : ""}`}
             transform={`translate(${cx},${cy})`} tabIndex={0} role="button"
             aria-label={`Table ${t.id}, ${ids.length} of ${t.capacity} seated${t.accessible ? ", wheelchair accessible" : ""}`}
             onClick={() => onSelectTable(t.id)}
             onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onSelectTable(t.id)}>
            {hasMoved && <circle r={(SEAT_R + 0.55) * S} className="moved-halo" />}
            <circle r={TABLE_R * S} className="table-top" />
            {t.accessible && <rect x={-6} y={TABLE_R * S - 12} width="12" height="7" rx="2" className="acc-badge" />}
            <text y="-1" className="table-id">{t.id}</text>
            <text y="11" className="table-count">{ids.length}/{t.capacity}</text>
            {ids.map((gid, i) => {
              const g = guestsById[gid];
              const a = (2 * Math.PI * i) / Math.max(t.capacity, ids.length) - Math.PI / 2;
              const sx = Math.cos(a) * SEAT_R * S;
              const sy = Math.sin(a) * SEAT_R * S;
              const cls = `${AGE_CLASS[g?.age_group] || "seat-adult"} ${moved.has(gid) ? "seat-moved" : ""} ${focusGuest === gid ? "seat-focus" : ""}`;
              return g?.wheelchair
                ? <rect key={gid} x={sx - 4.5} y={sy - 4.5} width="9" height="9" rx="2" className={`seat ${cls}`} />
                : <circle key={gid} cx={sx} cy={sy} r="4" className={`seat ${cls}`} />;
            })}
          </g>
        );
      })}
    </svg>
  );
}
