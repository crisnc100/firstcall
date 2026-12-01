import "../styles/rail-tokens.css";
import "./front.css";
import { dashboardView } from "../dashboard";
import results from "./replay-results.json";

document.getElementById("results")?.replaceChildren(dashboardView(results));
