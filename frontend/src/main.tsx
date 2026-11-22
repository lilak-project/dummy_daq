import { StrictMode } from "react"
import { createRoot } from "react-dom/client"

import "@neon/neon.css"
import "@neon/tong.css"
import "./app.css"

import { applySkin } from "@neon"
import App from "./App.tsx"

// Dummy DAQ is operated, not just watched: the TONG skin (neon_ui/src/tong.css).
applySkin("tong")

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
