import React from "react";

// Small shared building blocks for every page. Icons are inline SVG so the app needs
// no icon library: each one is a few strokes on a 24x24 grid.
const ICONS = {
  overview: (
    <>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="3.5" width="7" height="4" rx="1.5" />
      <rect x="13.5" y="10.5" width="7" height="10" rx="1.5" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
    </>
  ),
  plan: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <circle cx="8.5" cy="10" r="2" />
      <circle cx="15.5" cy="10" r="2" />
      <circle cx="12" cy="15.5" r="2" />
    </>
  ),
  rules: (
    <>
      <path d="M10 6.5h10M10 12h10M10 17.5h10" />
      <path d="M3.5 6.5l1.5 1.5 2.5-3M3.5 12l1.5 1.5 2.5-3M3.5 17.5l1.5 1.5 2.5-3" />
    </>
  ),
  guests: (
    <>
      <circle cx="9" cy="8" r="3.5" />
      <path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6" />
      <circle cx="17" cy="9" r="2.5" />
      <path d="M17 14c2.6 0 4.5 1.8 4.5 5" />
    </>
  ),
  changes: (
    <>
      <path d="M4 12a8 8 0 1 0 2.4-5.7L4 8.5" />
      <path d="M4 4v4.5h4.5" />
      <path d="M12 8v4l3 2" />
    </>
  ),
  reset: (
    <>
      <path d="M4 12a8 8 0 1 0 2.4-5.7L4 8.5" />
      <path d="M4 4v4.5h4.5" />
    </>
  ),
  search: (
    <>
      <circle cx="11" cy="11" r="6.5" />
      <path d="M16 16l4.5 4.5" />
    </>
  ),
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  x: <path d="M6 6l12 12M18 6L6 18" />,
  alert: (
    <>
      <path d="M12 3.5l9 16.5H3z" />
      <path d="M12 10v4.5M12 17.3v.2" />
    </>
  ),
  flame: <path d="M12 3c3 4 6 6.5 6 10.5a6 6 0 0 1-12 0c0-2.5 1.5-4 3-5.5.3 2 1.2 3 2.5 3.5C11 9 11 6 12 3z" />,
  download: <path d="M12 4v11M7 10l5 5 5-5M5 20h14" />,
  arrow: <path d="M5 12h14M13 6l6 6-6 6" />,
  play: <path d="M7 5l12 7-12 7z" />,
  info: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 11v5.5M12 7.8v.2" />
    </>
  ),
};

export function Icon({ name, size = 18 }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
         strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {ICONS[name]}
    </svg>
  );
}

export function Card({ title, action, children, className = "" }) {
  return (
    <section className={`card ${className}`}>
      {(title || action) && (
        <div className="card-head">
          {title && <h2>{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function StatCard({ label, value, sub, tone }) {
  return (
    <div className={`stat-card ${tone ? `tone-${tone}` : ""}`}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  );
}

export function Empty({ icon = "info", title, children }) {
  return (
    <div className="empty">
      <span className="empty-icon"><Icon name={icon} size={22} /></span>
      <div>
        <p className="empty-title">{title}</p>
        {children && <div className="muted small">{children}</div>}
      </div>
    </div>
  );
}

export function Legend({ showWarmth }) {
  return (
    <div className="legend">
      <span><i className="dot seat-elder" />Elder</span>
      <span><i className="dot seat-senior" />Senior</span>
      <span><i className="dot seat-adult" />Adult</span>
      <span><i className="dot seat-child" />Child</span>
      <span><i className="sq" />Wheelchair user</span>
      <span><i className="acc" />Accessible table</span>
      <span><i className="zone zone-b" />Bride's side</span>
      <span><i className="zone zone-g" />Groom's side</span>
      <span><i className="dot ring" />Moved in last change</span>
      {showWarmth && <span className="ramp"><i />Cold to warm</span>}
    </div>
  );
}

export const AGE_LABEL = { elder: "Elder", senior: "Senior", adult: "Adult", child: "Child" };
export const SIDE_LABEL = { bride: "Bride's side", groom: "Groom's side", neutral: "Shared" };
