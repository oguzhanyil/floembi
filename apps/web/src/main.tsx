import { FloemIconSprite } from "@floem/report/src/FloemIcon";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles.css";
import "./studio.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <FloemIconSprite />
    <App />
  </StrictMode>,
);
