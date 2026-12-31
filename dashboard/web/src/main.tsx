import { render } from "@solidjs/web";
import { App } from "./app";
import { start } from "./data";
import "./app.css";

render(() => <App />, document.body);
start();
