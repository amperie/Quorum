// Isolated real renderer entry for Python/Playwright component tests.
import { initialize, panels, q } from "./runtime";
initialize((message) => {
  const notice = document.getElementById("notice");
  if (notice) {
    notice.textContent = message;
    notice.hidden = !message;
  }
});
Object.assign(window, panels);
