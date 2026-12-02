import { useState } from "react";
import { Link, NavLink } from "react-router-dom";
import { Icon } from "./ui";

const LINKS = [
  { to: "/", label: "Overview", icon: Icon.home, end: true },
  { to: "/runs", label: "Training", icon: Icon.activity, end: false },
  { to: "/evaluation", label: "Evaluation", icon: Icon.chart, end: false },
  { to: "/system", label: "System", icon: Icon.server, end: false },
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

/** Floating pill navigation. Labels collapse to icons on narrow screens. */
export default function Nav() {
  const [theme, toggleTheme] = useTheme();
  return (
    <nav className="nav" aria-label="Main">
      <div className="nav-pill">
        <Link to="/" className="brand" aria-label="Athlete Intelligence home">
          <span className="logo"><Icon.bolt /></span>
          <span className="brand-name">Athlete Intelligence</span>
        </Link>
        <ul className="nav-links">
          {LINKS.map(({ to, label, icon: I, end }) => (
            <li key={to}>
              <NavLink to={to} end={end} className={({ isActive }) => (isActive ? "active" : "")} aria-label={label}>
                <I /><span>{label}</span>
              </NavLink>
            </li>
          ))}
        </ul>
        <button type="button" className="icon-btn" onClick={toggleTheme}
          aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}>
          {theme === "dark" ? <Icon.sun /> : <Icon.moon />}
        </button>
      </div>
    </nav>
  );
}
