import "../unified-timeline.css";

// Cards supply the spacing: markers cannot collide, and evidence is rendered once.
export function connectTimeline(feed, groups, q) {
  feed.classList.add("unified-timeline");
  let active=null;
  for(const {element,summary} of groups.values()) {
    element.classList.remove("timeline-active");
    element.querySelector(":scope > .timeline-event-marker")?.remove();
    const marker=q.node("button",undefined,"timeline-event-marker");marker.type="button";
    marker.setAttribute("aria-label",`Go to ${summary.textContent}`);
    marker.title="Open recorded event details";
    const highlight=()=>{active?.classList.remove("timeline-active");active=element;element.classList.add("timeline-active");};
    marker.onfocus=marker.onmouseenter=summary.onfocus=summary.onmouseenter=highlight;
    marker.onclick=()=>{highlight();summary.scrollIntoView({block:"nearest"});summary.focus({preventScroll:true});summary.click();};
    element.prepend(marker);
  }
}
