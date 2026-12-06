// Isolated real renderer entry for Python/Playwright component tests.
import { initialize, panels, q } from "./runtime";
import { renderInteraction } from "./event-detail";
import { createElement } from "react";
import { createRoot } from "react-dom/client";
import { TaskPanels } from "./task-panels";
initialize((message) => {
  const notice = document.getElementById("notice");
  if (notice) {
    notice.textContent = message;
    notice.hidden = !message;
  }
});
Object.assign(window, panels, {renderInteraction, mountTaskPanels:(root:HTMLElement,props:Parameters<typeof TaskPanels>[0])=>createRoot(root).render(createElement(TaskPanels,props))});
