import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";
import RunsList from "./pages/RunsList";
import RunPage from "./pages/RunPage";
import "./styles.css";

function App() {
  return (
    <BrowserRouter>
      <header className="topbar">
        <Link to="/" className="brand">Running Pod</Link>
        <span className="muted">Load-Aware Run Coach</span>
      </header>
      <main className="page">
        <Routes>
          <Route path="/" element={<RunsList />} />
          <Route path="/runs/:runId" element={<RunPage />} />
        </Routes>
      </main>
    </BrowserRouter>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
