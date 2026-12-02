import { StrictMode, useEffect } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Outlet, Route, Routes, useLocation } from "react-router-dom";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/barlow-condensed/600.css";
import "@fontsource/barlow-condensed/700.css";
import "@fontsource/jetbrains-mono/400.css";
import "@fontsource/jetbrains-mono/500.css";
import "./theme.css";
import "./styles.css";
import Nav from "./components/Nav";
import Home from "./pages/Home";
import RunsList from "./pages/RunsList";
import RunPage from "./pages/RunPage";
import SystemLog from "./pages/SystemLog";
import Evaluation from "./pages/Evaluation";

// Screenshots for the report's appendix: "?capture=wide" on any page lifts the content width limit,
// so wide tables (evaluation) show every column instead of scrolling inside their card.
if (new URLSearchParams(window.location.search).get("capture") === "wide") {
  document.documentElement.dataset.capture = "wide";
}

/** Scroll to #hash after navigation, or to the top on a new page. */
function ScrollManager() {
  const { pathname, hash } = useLocation();
  useEffect(() => {
    if (hash) {
      const t = setTimeout(() => document.getElementById(hash.slice(1))?.scrollIntoView(), 50);
      return () => clearTimeout(t);
    }
    window.scrollTo(0, 0);
  }, [pathname, hash]);
  return null;
}

function Layout() {
  return (
    <>
      <a href="#main" className="btn btn--primary skip">Skip to content</a>
      <div className="hero-bg" aria-hidden="true" />
      <ScrollManager />
      <Nav />
      <main id="main">
        <Outlet />
      </main>
      <footer className="footer">
        <div className="footer-inner">
          <span className="label">© 2026 Imran Rizki Putranto · DESE71003 Sensing and IoT · Imperial College London</span>
          <span className="row label">
            <Link to="/runs">Run log</Link>
            <Link to="/evaluation">Evaluation</Link>
            <Link to="/system">System log</Link>
            <a href="#main">Back to top ↑</a>
          </span>
        </div>
      </footer>
    </>
  );
}

function NotFound() {
  return (
    <section className="wrap page stack">
      <span className="label">404</span>
      <h1 className="display" style={{ fontSize: 80 }}>Off course.<span className="dim" style={{ display: "block" }}>Nothing here.</span></h1>
      <Link className="btn btn--primary" to="/" style={{ justifySelf: "start" }}>Back to the overview</Link>
    </section>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<Home />} />
          <Route path="/runs" element={<RunsList />} />
          <Route path="/runs/:runId" element={<RunPage />} />
          <Route path="/evaluation" element={<Evaluation />} />
          <Route path="/system" element={<SystemLog />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </StrictMode>,
);
