import React, { useMemo } from "react";
import { AGE_LABEL, Card, Icon, StatCard } from "../components.jsx";
import { RULE_LABEL } from "./RulesPage.jsx";

// ---------------------------------------------------------------------------
// Overview: where the plan stands, the next step to take, and plan quality.
// ---------------------------------------------------------------------------
export default function OverviewPage({ hall, guests, rules, plan, busy, onSeat, go, guestsById }) {
  const counts = useMemo(() => {
    const c = { families: new Set(), side: { bride: 0, groom: 0 }, age: { elder: 0, senior: 0, adult: 0, child: 0 }, wheelchair: 0 };
    for (const g of guests) {
      c.families.add(g.family_id);
      c.side[g.side] = (c.side[g.side] || 0) + 1;
      c.age[g.age_group] = (c.age[g.age_group] || 0) + 1;
      if (g.wheelchair) c.wheelchair++;
    }
    return c;
  }, [guests]);

  const seats = hall.tables.reduce((s, t) => s + t.capacity, 0);
  const must = rules.filter((r) => r.hard).length;
  const met = plan ? plan.rule_reports.filter((r) => r.satisfied).length : 0;

  const steps = [
    {
      title: "Review family rules",
      text: rules.length ? `${rules.length} rules so far, ${must} of them must be kept.` : "Add the family's wishes in plain Hinglish.",
      done: rules.length > 0,
      action: <button className="btn ghost sm" onClick={() => go("rules")}>Open rules</button>,
    },
    {
      title: "Seat everyone",
      text: plan ? `Everyone seated in ${plan.solve_time_s} seconds.` : `The solver seats all ${guests.length} guests in about 8 seconds.`,
      done: !!plan,
      action: (
        <button className="btn primary sm" onClick={onSeat} disabled={busy}>
          {busy ? <><span className="spinner" />Seating…</> : plan ? "Re-seat" : "Seat everyone"}
        </button>
      ),
    },
    {
      title: "Check the floor plan",
      text: "See each table, who sits there and how warm it is.",
      action: <button className="btn ghost sm" onClick={() => go("plan")}>Open floor plan</button>,
    },
    {
      title: "Handle late changes",
      text: "Add late RSVPs without reshuffling the whole hall.",
      action: <button className="btn ghost sm" onClick={() => go("changes")}>Open late changes</button>,
    },
  ];

  return (
    <div className="stack">
      <div className="stat-grid">
        <StatCard label="Guests" value={guests.length} sub={`${counts.families.size} families, ${counts.wheelchair} wheelchair users`} />
        <StatCard label="Tables" value={hall.tables.length} sub={`${seats} seats, ${hall.heaters.length} heaters`} />
        <StatCard label="Family rules" value={rules.length} sub={`${must} must, ${rules.length - must} nice to have`} />
        <StatCard label="Rules met" tone={plan ? (met === plan.rule_reports.length ? "ok" : "warn") : undefined}
                  value={plan ? `${met}/${plan.rule_reports.length}` : "—"}
                  sub={plan ? `${plan.stats.elders_on_cold_tables} elders on cold tables` : "Seat everyone to check"} />
      </div>

      <div className="grid-2 wide-left">
        <Card title="Getting started">
          <ol className="steps">
            {steps.map((s, i) => (
              <li key={s.title} className={s.done ? "done" : ""}>
                <span className="step-no">{s.done ? <Icon name="check" size={15} /> : i + 1}</span>
                <div className="step-body">
                  <div className="step-title">{s.title}</div>
                  <div className="muted small">{s.text}</div>
                </div>
                {s.action}
              </li>
            ))}
          </ol>
        </Card>

        <Card title="Guest mix">
          <Bars total={guests.length} items={[
            { label: "Bride's side", value: counts.side.bride, cls: "bar-bride" },
            { label: "Groom's side", value: counts.side.groom, cls: "bar-groom" },
          ]} />
          <div className="divider" />
          <Bars total={guests.length} items={Object.entries(AGE_LABEL).map(([k, label]) => ({
            label, value: counts.age[k] || 0, cls: `bar-${k}`,
          }))} />
        </Card>
      </div>

      {plan && (
        <div className="grid-2">
          <Card title="Plan quality">
            <dl className="kv">
              <div><dt>Seats filled</dt><dd>{plan.stats.seats_filled_pct}%</dd></div>
              <div><dt>Tables used</dt><dd>{plan.stats.tables_used} of {hall.tables.length}</dd></div>
              <div><dt>Elders and seniors</dt><dd>{plan.stats.elders_and_seniors}</dd></div>
              <div><dt>Elders on cold tables</dt><dd>{plan.stats.elders_on_cold_tables}</dd></div>
              <div><dt>Average cold, elders</dt><dd>{plan.stats.avg_coldness_elders ?? "—"} / 10</dd></div>
              <div><dt>Average cold, everyone</dt><dd>{plan.stats.avg_coldness_everyone ?? "—"} / 10</dd></div>
              <div><dt>Solved in</dt><dd>{plan.solve_time_s}s</dd></div>
              {plan.version && <div><dt>Saved version</dt><dd>v{plan.version}</dd></div>}
            </dl>
          </Card>
          <Card title="Rule check" action={<button className="btn ghost sm" onClick={() => go("rules")}>All rules</button>}>
            <ul className="list">
              {plan.rule_reports.map((r) => {
                const rule = rules.find((x) => x.id === r.rule_id);
                return (
                  <li key={r.rule_id}>
                    <div>
                      <div className={`rule-type t-${rule?.type}`}>{rule ? RULE_LABEL[rule.type] : r.rule_id}</div>
                      <div className="small">{rule?.guests.map((g) => guestsById[g]?.name || g).join(", ")}</div>
                    </div>
                    <span className={`pill ${r.satisfied ? "pill-ok" : "pill-bad"}`} title={r.detail}>
                      {r.satisfied ? "Met" : "Not met"}
                    </span>
                  </li>
                );
              })}
              {!plan.rule_reports.length && <li className="muted">No family rules to check.</li>}
            </ul>
          </Card>
        </div>
      )}
    </div>
  );
}

function Bars({ items, total }) {
  return (
    <div className="bars">
      {items.map((it) => (
        <div key={it.label} className="bar-row">
          <span className="bar-label">{it.label}</span>
          <div className="bar"><i className={it.cls} style={{ width: `${(100 * it.value) / Math.max(1, total)}%` }} /></div>
          <span className="bar-value">{it.value}</span>
        </div>
      ))}
    </div>
  );
}
