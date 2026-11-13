import { useEffect, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { Icon } from "./ui";

const LINKS = [
  { to: "/#how", label: "How it works", hash: "how" },
  { to: "/#evaluation", label: "Evaluation", hash: "evaluation" },
  { to: "/#architecture", label: "Architecture", hash: "architecture" },
  { to: "/runs", label: "Run log" },
  { to: "/system", label: "System log" },
];

function useTheme(): ["light" | "dark", () => void] {
  const [theme, setTheme] = useState<"light" | "dark">(
    () => (document.documentElement.dataset.theme as "light" | "dark") ?? "dark",
  );
  const toggle = () => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("runpod-theme", next); } catch { /* storage blocked: theme still switches */ }
    setTheme(next);
  };
  return [theme, toggle];
}

export default function Nav() {
  const [theme, toggleTheme] = useTheme();
  const [open, setOpen] = useState(false);
  const [activeHash, setActiveHash] = useState<string | null>(null);
  const { pathname, hash } = useLocation();

  useEffect(() => setOpen(false), [pathname, hash]);

  // On the home page, highlight the section in view.
  useEffect(() => {
    if (pathname !== "/") { setActiveHash(null); return; }
    const ids = LINKS.filter((l) => l.hash).map((l) => l.hash!);
    const io = new IntersectionObserver((entries) => {
      const visible = entries.filter((e) => e.isIntersecting);
      if (visible.length) setActiveHash(visible[0].target.id);
    }, { rootMargin: "-40% 0px -55% 0px" });
    ids.forEach((id) => { const el = document.getElementById(id); if (el) io.observe(el); });
    return () => io.disconnect();
  }, [pathname]);

  return (
    <nav className="nav" aria-label="Main">
      <div className="wrap nav-inner">
        <Link to="/" className="brand" aria-label="Running Pod home">
          <span className="monogram">RP</span>
          <span className="brand-name">Running Pod <small className="mono subtle">· Load-aware run coach</small></span>
        </Link>
        <ul className={`nav-links${open ? " open" : ""}`} id="nav-links">
          {LINKS.map((l) =>
            l.hash ? (
              <li key={l.to}><Link to={l.to} className={activeHash === l.hash ? "active" : ""}>{l.label}</Link></li>
            ) : (
              <li key={l.to}><NavLink to={l.to} className={({ isActive }) => (isActive ? "active" : "")}>{l.label}</NavLink></li>
            ),
          )}
        </ul>
        <div className="nav-tools">
          <button type="button" className="btn btn--icon btn--sm" onClick={toggleTheme}
            aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}>
            {theme === "dark" ? <Icon.sun /> : <Icon.moon />}
          </button>
          <button type="button" className="btn btn--icon btn--sm menu-btn" aria-expanded={open} aria-controls="nav-links"
            aria-label="Menu" onClick={() => setOpen((o) => !o)}>
            {open ? <Icon.close /> : <Icon.menu />}
          </button>
        </div>
      </div>
    </nav>
  );
}
