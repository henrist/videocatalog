import "@fontsource-variable/figtree"
import "./app.css"
import { createRoot } from "react-dom/client"
import { App } from "./App"

createRoot(document.getElementById("root") as HTMLElement).render(<App />)
if (import.meta.env.PROD) navigator.serviceWorker?.register("/sw.js")
