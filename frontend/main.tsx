import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import Checki from "./pages/base";
import "./styles/base.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Checki />
  </StrictMode>,
);
