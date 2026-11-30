import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import Checki from "./pages/base";
import LoginGate from "./pages/login";
import "./styles/base.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <LoginGate>
      <Checki />
    </LoginGate>
  </StrictMode>,
);
