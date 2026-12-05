import { StrictMode, lazy, Suspense, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter-tight";
import "@fontsource-variable/fraunces/opsz.css";
import "@fontsource-variable/fraunces/opsz-italic.css";
import "@fontsource-variable/jetbrains-mono";
import "./index.css";
import HrApp from "./hr/HrApp";

// One server, two apps. The SpectoV HR system is the product (#/dashboard, #/leave, ...). The NeuroRoute
// engine console (#how, #overview, #executions, ...) is the AI service's own console; it is opened from
// AI Intelligence and its data endpoints need an administrator session.
const EngineConsole = lazy(() => import("./App"));
const ENGINE_KEYS = ["how", "playground", "overview", "executions", "routing", "benchmark", "rag", "cost", "performance", "engine"];
const isEngine = () => ENGINE_KEYS.includes(window.location.hash.slice(1).split(/[/?]/)[0]);

function Root() {
  const [engine, setEngine] = useState(isEngine);
  useEffect(() => {
    const on = () => setEngine(isEngine());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return engine ? <Suspense fallback={null}><EngineConsole /></Suspense> : <HrApp />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
