import { onBeforeUnmount, onMounted, onUpdated, type Ref } from "vue";

/**
 * The menu's motion: one highlight per list glides to the row marked `[data-pill="<name>"]`
 * instead of jumping. The pill is an absolutely placed element inside `box`, which must be
 * positioned. It is first placed without a transition, so a page load shows it in place.
 */
export const FLOW = "cubic-bezier(0.2, 0.8, 0.2, 1)";

export const calm = () =>
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export function useSlidingPill(
  box: Ref<HTMLElement | null>,
  pill: Ref<HTMLElement | null>,
  name: string
) {
  let observer: ResizeObserver | undefined;

  function place() {
    const list = box.value;
    const mark = pill.value;
    if (!list || !mark) return;
    const row = list.querySelector<HTMLElement>(`[data-pill="${name}"]`);
    // a row inside a folded list has no box
    if (!row || !row.offsetParent) {
      mark.style.opacity = "0";
      return;
    }
    let x = 0;
    let y = 0;
    for (
      let el: HTMLElement | null = row;
      el && el !== list;
      el = el.offsetParent as HTMLElement | null
    ) {
      x += el.offsetLeft;
      y += el.offsetTop;
    }
    mark.style.width = `${row.offsetWidth}px`;
    mark.style.height = `${row.offsetHeight}px`;
    mark.style.transform = `translate(${x}px, ${y}px)`;
    mark.style.opacity = "1";
    if (!mark.dataset.ready)
      requestAnimationFrame(() =>
        requestAnimationFrame(() => (mark.dataset.ready = "true"))
      );
  }

  onMounted(() => {
    place();
    if (box.value) {
      // a list opening above the row moves it without a render of ours
      observer = new ResizeObserver(place);
      observer.observe(box.value);
    }
  });
  onUpdated(place);
  onBeforeUnmount(() => observer?.disconnect());

  return { place };
}

/** Rows arriving one after another. */
export function flowIn(els: Iterable<Element>, x = 0, y = 0, gap = 24) {
  if (calm()) return;
  [...els].forEach((el, i) =>
    el.animate(
      [
        { opacity: 0, transform: `translate(${x}px, ${y}px)` },
        { opacity: 1, transform: "none" },
      ],
      {
        duration: 340,
        delay: Math.min(i, 12) * gap,
        easing: FLOW,
        fill: "backwards",
      }
    )
  );
}

// `<Transition :css="false">` hooks: a list of sub-pages unfolds and folds
export function unfold(el: Element, done: () => void) {
  if (calm()) return done();
  const list = el as HTMLElement;
  const run = list.animate(
    [
      { height: "0px", opacity: 0, overflow: "hidden" },
      { height: `${list.scrollHeight}px`, opacity: 1, overflow: "hidden" },
    ],
    { duration: 280, easing: FLOW }
  );
  run.onfinish = run.oncancel = () => done();
  flowIn(list.children, -8);
}

export function foldUp(el: Element, done: () => void) {
  if (calm()) return done();
  const list = el as HTMLElement;
  const run = list.animate(
    [
      { height: `${list.offsetHeight}px`, opacity: 1, overflow: "hidden" },
      { height: "0px", opacity: 0, overflow: "hidden" },
    ],
    { duration: 220, easing: FLOW }
  );
  run.onfinish = run.oncancel = () => done();
}
