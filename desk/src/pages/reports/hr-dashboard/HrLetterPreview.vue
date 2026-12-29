<template>
  <!-- a letter as its PDF prints it, beside the longer form that fills it; the page's `follow`
       and `followSection` bring the part being edited level with it -->
  <section
    class="flex min-w-0 flex-col overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base transition-[top] duration-300 motion-reduce:transition-none xl:sticky"
    :style="{ top: `${stickAt}px` }"
    :aria-label="__('Letter preview')"
  >
    <div
      v-if="error"
      class="flex items-center justify-between gap-3 bg-danger-soft px-4 py-3 text-p-sm text-danger"
      role="alert"
    >
      {{ errorText(error, __("Couldn't draw the letter.")) }}
      <Button size="sm" :label="__('Retry')" @click="emit('retry')" />
    </div>
    <div
      v-if="!html && !error"
      class="h-96 animate-pulse bg-surface-gray-3"
      aria-busy="true"
      :aria-label="__('Loading')"
    />
    <!-- a sandbox runs nothing (same origin only lets this page measure and tint it) and
         keeps the app's styles out; paper is white in dark too.
         A new frame each time: a changed srcdoc would add to the history Back goes through -->
    <iframe
      v-if="html"
      ref="frame"
      :key="page"
      :title="title"
      sandbox="allow-same-origin"
      :srcdoc="page"
      class="w-full bg-white"
      :style="{ height: frameHeight ? `${frameHeight}px` : '80vh' }"
      @load="drawn"
    />
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { useElementSize, useResizeObserver } from "@vueuse/core";
import { Button } from "frappe-ui";
import { computed, nextTick, ref } from "vue";

const props = defineProps<{
  html?: string;
  error?: unknown;
  title: string;
  /** what the page scrolls in */
  pane: HTMLElement | null;
}>();
const emit = defineEmits<{ (e: "retry"): void }>();

// the PDF's margins come from its page; on screen the letter needs its own
const page = computed(() =>
  String(props.html).replace(
    "</head>",
    "<style>body{padding:32px 28px;overflow-wrap:anywhere}.editing{background:#fff3c4}</style></head>"
  )
);

const { height: paneHeight } = useElementSize(() => props.pane);
const frame = ref<HTMLIFrameElement | null>(null);
const letterHeight = ref(0);
/**
 * A letter of several pages is longer than the form, so it scrolls in a box to stay
 * beside the fields. Any other shows whole and scrolls with the page, with nothing cut off.
 */
const boxed = computed(() => letterHeight.value > 2 * paneHeight.value);
const frameHeight = computed(() =>
  boxed.value ? paneHeight.value - 32 : letterHeight.value
);
// where a boxed letter was scrolled to, as each drawing is a new frame
let scrolled = 0;
/** the field being edited, how far down the page it sits, and the part of the letter it fills */
const editing = ref({ field: "", level: 0, part: null as number | null });

/**
 * Where the letter stops scrolling beside the longer form, on a wide screen: once its end
 * shows, or sooner, with the part being edited level with its field.
 */
const stickAt = computed(() => {
  const end = Math.min(0, paneHeight.value - frameHeight.value - 32);
  const { level, part } = editing.value;
  return part === null || boxed.value
    ? end
    : Math.min(0, Math.max(end, level - part));
});

/** Bring the part of the letter that a field fills level with the field. */
function follow(event: Event) {
  const box = (event.target as HTMLElement).closest<HTMLElement>(
    "[data-field]"
  );
  if (box) edit(box.dataset.field!, box.getBoundingClientRect().top);
}
/** The same for a section of its text, which the letter marks with its place in the list. */
function followSection(index: number, top: number) {
  edit(`section-${index}`, top);
}
function edit(field: string, top: number) {
  if (!props.pane) return;
  editing.value = {
    field,
    level: top - props.pane.getBoundingClientRect().top,
    part: null,
  };
  showEditing(
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "auto"
      : "smooth"
  );
}

/** The letter's templates name in data-field the offer fields each part comes from. */
function showEditing(behavior: ScrollBehavior) {
  const view = frame.value?.contentWindow;
  const letterDoc = view?.document;
  if (!letterDoc || !editing.value.field) return;
  letterDoc.querySelector(".editing")?.classList.remove("editing");
  // a field the letter doesn't show leaves it where it is
  const part = letterDoc.querySelector(
    `[data-field~="${editing.value.field}"]`
  );
  part?.classList.add("editing");
  editing.value.part = part
    ? part.getBoundingClientRect().top + view.scrollY
    : null;
  if (part && boxed.value) {
    const level = Math.min(
      Math.max(editing.value.level, 40),
      frameHeight.value / 2
    );
    view.scrollTo({ top: editing.value.part! - level, behavior });
  }
}

async function drawn() {
  measure();
  // the frame takes its height first, or there is nothing to scroll
  await nextTick();
  const view = frame.value?.contentWindow;
  if (!view) return;
  view.scrollTo(0, scrolled);
  view.addEventListener("scroll", () => (scrolled = view.scrollY));
  showEditing("auto");
}

function measure() {
  const height = frame.value?.contentDocument?.documentElement.offsetHeight;
  if (height) letterHeight.value = height;
}
// a narrower letter wraps onto more lines
useResizeObserver(frame, measure);

defineExpose({ follow, followSection });
</script>
