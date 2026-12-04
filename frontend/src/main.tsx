import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "./index.css";
import { useEffect, useState } from "react";
import App from "./App";
import Workplace, { WORKPLACE_KEYS } from "./workplace/Workplace";

// Two separate apps on one server: SpectoV Workplace (the product, the default) and the NeuroRoute
// engine console (#how, #overview, #executions, ...). The hash decides which one is shown.
const isWorkplace = () => WORKPLACE_KEYS.includes(window.location.hash.slice(1).split(/[/?]/)[0]);
function Root() {
  const [wp, setWp] = useState(isWorkplace);
  useEffect(() => {
    const on = () => setWp(isWorkplace());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return wp ? <Workplace /> : <App />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
