import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import Checki from "./pages/base";
import { setUpNativeApp, warmUpLocation } from "./lib/native";
import LoginGate from "./pages/login";
import "./styles/base.css";

setUpNativeApp();
warmUpLocation();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <LoginGate>
      <Checki />
    </LoginGate>
  </StrictMode>,
);
