<template>
  <Dialog
    v-model:open="open"
    :title="__('Choose pages for the PDF')"
    size="6xl"
  >
    <p class="text-p-sm text-ink-gray-6">
      {{
        __(
          "Tick a whole section, or add and remove single pages. Your filters and dates apply too."
        )
      }}
    </p>
    <div class="mt-2 flex min-h-8 items-center justify-between gap-3">
      <span
        class="text-sm font-medium tabular-nums text-ink-gray-8"
        aria-live="polite"
      >
        {{ summary }}
      </span>
      <span v-if="pages.length" class="flex gap-1 md:hidden">
        <Button
          size="sm"
          variant="ghost"
          :label="__('Add all')"
          @click="set(pages, true)"
        />
        <Button
          size="sm"
          variant="ghost"
          :label="__('Remove all')"
          @click="set(pages, false)"
        />
      </span>
    </div>

    <div
      v-if="outline.error"
      role="alert"
      class="mt-3 flex flex-col items-start gap-3 rounded-lg border border-outline-gray-2 p-4"
    >
      <p class="text-p-sm text-ink-gray-8">
        {{ errorText(outline.error, __("Couldn't list the PDF's pages.")) }}
      </p>
      <Button :label="__('Try again')" @click="load" />
    </div>

    <div
      v-else
      class="-mx-4 mt-3 flex h-[42vh] border-y border-outline-gray-2 sm:-mx-6 md:h-[56vh]"
      :aria-busy="loading"
    >
      <nav
        class="hidden w-64 shrink-0 flex-col gap-1 overflow-y-auto border-r border-outline-gray-2 bg-surface-gray-1 p-2 md:flex"
        :aria-label="__('Sections')"
      >
        <template v-if="loading">
          <span
            v-for="n in sections.length + 1"
            :key="n"
            class="h-12 shrink-0 animate-pulse rounded-lg bg-surface-gray-3 motion-reduce:animate-none"
          />
        </template>
        <div
          v-for="group in menu"
          v-else
          :key="group.key"
          class="flex shrink-0 items-center rounded-lg"
          :class="view === group.key ? 'bg-surface-gray-3' : ''"
        >
          <label
            class="grid size-11 shrink-0 cursor-pointer place-items-center"
          >
            <input
              type="checkbox"
              class="size-4 rounded-[4px] text-brand focus:outline-none focus:ring-0 focus-visible:ring-2 focus-visible:ring-highlight"
              :checked="group.on === group.pages.length"
              :indeterminate="group.on > 0 && group.on < group.pages.length"
              :aria-label="group.label"
              @change="tick(group, $event)"
            />
          </label>
          <button
            type="button"
            class="flex min-h-12 min-w-0 flex-1 flex-col justify-center rounded-lg pr-2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
            :aria-current="view === group.key"
            @click="view = group.key"
          >
            <span
              class="text-sm text-ink-gray-9"
              :class="view === group.key ? 'font-semibold' : 'font-medium'"
              >{{ group.label }}</span
            >
            <span class="text-xs tabular-nums text-ink-gray-6">{{
              countText(group)
            }}</span>
          </button>
        </div>
      </nav>

      <div class="min-w-0 flex-1 overflow-y-auto">
        <div
          v-if="loading"
          class="grid grid-cols-2 gap-4 p-4 lg:grid-cols-4"
          role="status"
        >
          <span class="sr-only">{{ __("Listing the PDF's pages") }}</span>
          <span
            v-for="n in 8"
            :key="n"
            class="aspect-video animate-pulse rounded-lg bg-surface-gray-3 motion-reduce:animate-none"
          />
        </div>
        <div
          v-else
          class="md:grid md:grid-cols-2 md:gap-x-3.5 md:gap-y-6 md:p-5 lg:grid-cols-4"
        >
          <section
            v-for="group in onShow"
            :key="group.key"
            class="min-w-0 border-b border-outline-gray-2 md:border-0"
            :class="SPANS[columns(group)]"
            :aria-label="group.label"
          >
            <!-- a phone has no menu beside the pages: each section opens by its name -->
            <div class="flex items-center pr-2 md:hidden">
              <label
                class="grid size-11 shrink-0 cursor-pointer place-items-center"
              >
                <input
                  type="checkbox"
                  class="size-4 rounded-[4px] text-brand focus:outline-none focus:ring-0 focus-visible:ring-2 focus-visible:ring-highlight"
                  :checked="group.on === group.pages.length"
                  :indeterminate="group.on > 0 && group.on < group.pages.length"
                  :aria-label="group.label"
                  @change="tick(group, $event)"
                />
              </label>
              <button
                type="button"
                class="flex min-h-14 min-w-0 flex-1 items-center justify-between gap-2 rounded-lg px-1 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                :aria-expanded="opened.includes(group.key)"
                @click="toggleOpen(group.key)"
              >
                <span class="flex flex-col">
                  <span class="text-sm font-semibold text-ink-gray-9">{{
                    group.label
                  }}</span>
                  <span class="text-xs tabular-nums text-ink-gray-6">{{
                    countText(group)
                  }}</span>
                </span>
                <LucideChevronDown
                  class="size-4 shrink-0 text-ink-gray-6 transition-transform motion-reduce:transition-none"
                  :class="opened.includes(group.key) ? 'rotate-180' : ''"
                  aria-hidden="true"
                />
              </button>
            </div>
            <h3
              class="mb-2.5 hidden truncate text-sm font-semibold text-ink-gray-9 md:block"
            >
              {{ group.label }}
            </h3>
            <ul
              class="gap-x-3.5 gap-y-5 px-4 pb-5 pt-1 md:grid md:p-0"
              :class="[
                GRIDS[columns(group)],
                opened.includes(group.key) ? 'grid' : 'hidden',
              ]"
            >
              <li
                v-for="page in group.pages"
                :key="page.id"
                class="flex min-w-0 flex-col gap-2"
              >
                <div
                  class="aspect-video overflow-hidden rounded-lg border-2"
                  :class="
                    numbers[page.id]
                      ? 'border-brand'
                      : 'border-dashed border-outline-gray-4'
                  "
                >
                  <PageSketch
                    :layout="page.layout"
                    :charts="page.charts"
                    :class="numbers[page.id] ? '' : 'opacity-20'"
                  />
                </div>
                <div class="flex flex-1 flex-col">
                  <span
                    class="text-sm font-medium"
                    :class="
                      numbers[page.id] ? 'text-ink-gray-9' : 'text-ink-gray-6'
                    "
                    >{{ page.title }}</span
                  >
                  <span class="text-xs tabular-nums text-ink-gray-6">{{
                    numbers[page.id]
                      ? __("Page {0}", String(numbers[page.id]))
                      : __("Not in the PDF")
                  }}</span>
                </div>
                <Button
                  size="sm"
                  :variant="numbers[page.id] ? 'outline' : 'subtle'"
                  :label="numbers[page.id] ? __('Remove') : __('Add')"
                  :aria-label="
                    numbers[page.id]
                      ? __('Remove {0}', page.title)
                      : __('Add {0}', page.title)
                  "
                  @click="set([page], !numbers[page.id])"
                >
                  <template #prefix>
                    <component
                      :is="numbers[page.id] ? LucideMinus : LucidePlus"
                      class="size-3.5"
                      aria-hidden="true"
                    />
                  </template>
                </Button>
              </li>
            </ul>
          </section>
        </div>
      </div>
    </div>

    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          :label="__('Show on page')"
          :disabled="!sectionsKept.length"
          @click="show"
        />
        <Button
          variant="solid"
          :label="
            kept.length
              ? __('Download PDF ({0})', pagesText(kept.length))
              : __('Download PDF')
          "
          :disabled="!kept.length"
          @click="download"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts" generic="K extends string">
/**
 * A report's PDF, page by page: ticks its sections, or adds and removes single pages. The
 * pages come from the download itself (`outline=1`, helpdesk.report_slides.outline), so
 * they are the PDF's own for the filters on the page (docs/sales-reports.md).
 */
import { __ } from "@/translation";
import { errorText } from "@/utils";
import { Button, createResource, Dialog } from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideMinus from "~icons/lucide/minus";
import LucidePlus from "~icons/lucide/plus";
import PageSketch from "./PageSketch.vue";
import type { PdfPage, ReportSection } from "./reportSections";

interface Group {
  key: string;
  label: string;
  pages: PdfPage[];
  /** how many of them are in the PDF */
  on: number;
}

const props = defineProps<{
  /** the download's method, such as helpdesk.api.hr_report.export_pdf */
  method: string;
  /** the filters on the page, as the method takes them */
  params: Record<string, string | undefined>;
  sections: ReportSection<K>[];
  /** ticked when it opens: the sections on the page */
  shown: K[];
}>();
const open = defineModel<boolean>("open", { required: true });
const emit = defineEmits<{ show: [sections: K[]] }>();

const ALL = "all";
// by how many pages stand side by side
const SPANS = [
  "",
  "col-span-1",
  "col-span-2",
  "col-span-2 lg:col-span-3",
  "col-span-2 lg:col-span-4",
];
const GRIDS = [
  "",
  "grid-cols-2 md:grid-cols-1",
  "grid-cols-2",
  "grid-cols-2 lg:grid-cols-3",
  "grid-cols-2 lg:grid-cols-4",
];

const kept = ref<string[]>([]);
const view = ref(ALL);
const opened = ref<string[]>([]);

const outline = createResource({
  url: props.method,
  onSuccess(listed: PdfPage[]) {
    const shown: string[] = props.shown;
    const whole = shown.length === props.sections.length;
    kept.value = listed
      .filter(({ section }) =>
        isReportSection(section)
          ? shown.includes(section)
          : whole || section !== "overview"
      )
      .map((page) => page.id);
    opened.value = listed.length ? [listed[0].section] : [];
  },
});
const filters = computed(() =>
  Object.fromEntries(
    Object.entries(props.params).filter((entry): entry is [string, string] =>
      Boolean(entry[1])
    )
  )
);
function load() {
  // an answer for the filters before must not replace this one
  outline.abort();
  outline.reset();
  kept.value = [];
  view.value = ALL;
  // a failure shows in the dialog, from outline.error
  outline.submit({ ...filters.value, outline: 1 }).catch(() => {});
}
watch(open, (now) => now && load());

const loading = computed(() => outline.loading || !outline.data);
const pages = computed<PdfPage[]>(() =>
  loading.value ? [] : (outline.data as PdfPage[])
);

const isReportSection = (key: string): key is K =>
  props.sections.some((s) => s.key === key);
/** The pages outside the report's own sections. */
const OTHER_LABELS: Record<string, string> = {
  cover: __("Cover"),
  overview: __("Overview"),
  closing: __("Closing page"),
};
const groups = computed<Group[]>(() =>
  [...new Set(pages.value.map((p) => p.section))].map((key) =>
    group(
      key,
      props.sections.find((s) => s.key === key)?.label ?? OTHER_LABELS[key],
      pages.value.filter((p) => p.section === key)
    )
  )
);
function group(key: string, label: string, own: PdfPage[]): Group {
  return {
    key,
    label,
    pages: own,
    on: own.filter((p) => kept.value.includes(p.id)).length,
  };
}
const menu = computed(() => [
  group(ALL, __("All pages"), pages.value),
  ...groups.value,
]);
const onShow = computed(() =>
  view.value === ALL
    ? groups.value
    : groups.value.filter((g) => g.key === view.value)
);
const columns = (g: Group) =>
  view.value === ALL ? Math.min(g.pages.length, 4) : 4;

/** Each page's number in the PDF as picked; none for one left out. */
const numbers = computed<Record<string, number>>(() =>
  Object.fromEntries(
    pages.value
      .filter((p) => kept.value.includes(p.id))
      .map((p, i) => [p.id, i + 1])
  )
);

const pagesText = (count: number) =>
  count === 1 ? __("1 page") : __("{0} pages", String(count));
const countText = (g: Group) =>
  __("{0} of {1}", String(g.on), pagesText(g.pages.length));
const summary = computed(() =>
  outline.error
    ? ""
    : loading.value
    ? __("Listing the PDF's pages…")
    : kept.value.length
    ? __(
        "{0} of {1} in the PDF",
        String(kept.value.length),
        pagesText(pages.value.length)
      )
    : __("Add at least one page")
);

function set(which: PdfPage[], on: boolean) {
  const ids = which.map((p) => p.id);
  const others = kept.value.filter((id) => !ids.includes(id));
  kept.value = on ? [...others, ...ids] : others;
}
function tick(g: Group, event: Event) {
  set(g.pages, (event.target as HTMLInputElement).checked);
}
function toggleOpen(key: string) {
  opened.value = opened.value.includes(key)
    ? opened.value.filter((k) => k !== key)
    : [...opened.value, key];
}

/** The sections with a page left; one the PDF has no page for stays as it is. */
const sectionsKept = computed<K[]>(() =>
  pages.value.length
    ? props.sections
        .map((s) => s.key)
        .filter((key) => {
          const own = groups.value.find((g) => g.key === key);
          return own ? own.on > 0 : props.shown.includes(key);
        })
    : []
);
function show() {
  emit("show", sectionsKept.value);
  open.value = false;
}

function download() {
  const picked = pages.value.filter((p) => kept.value.includes(p.id));
  const query = new URLSearchParams(filters.value);
  if (picked.length < pages.value.length)
    query.set("pages", picked.map((p) => p.id).join(","));
  window.open(`/api/method/${props.method}?${query}`, "_blank");
  open.value = false;
}
</script>
