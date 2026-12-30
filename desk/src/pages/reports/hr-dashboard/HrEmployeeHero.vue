<template>
  <!-- the top of an employee's page, over every tab: their photo (changed here, saved with
       the record), name, status and job, and where and how long they have worked here -->
  <section
    class="flex flex-col gap-6 rounded-xl bg-hero p-5 text-hero-ink sm:flex-row sm:items-center md:gap-8 md:p-7"
    aria-labelledby="hr-employee-heading"
  >
    <div v-if="photo" class="flex shrink-0 flex-col gap-3">
      <div class="relative h-[200px] w-[176px]">
        <img
          v-if="doc.image && broken !== doc.image"
          :src="fileLink(doc.image)"
          :alt="name"
          class="size-full rounded-xl border-4 border-white object-cover object-top"
          @error="broken = doc.image"
        />
        <div
          v-else
          class="flex size-full flex-col items-center justify-center gap-2 rounded-xl border border-white/20 bg-white/10 text-sm text-hero-muted"
        >
          <LucideUserRound class="size-14" aria-hidden="true" />
          {{ doc.image ? __("Couldn't show the photo") : __("No photo yet") }}
        </div>
        <template v-if="!photoLocked">
          <Dropdown v-if="doc.image" :options="photoActions">
            <button
              type="button"
              :class="CAMERA"
              :aria-label="__('Change photo')"
              :disabled="upload.loading"
            >
              <LucideCamera class="size-[18px]" aria-hidden="true" />
            </button>
          </Dropdown>
          <button
            v-else
            type="button"
            :class="CAMERA"
            :aria-label="__('Add a photo')"
            :disabled="upload.loading"
            @click="picker?.click()"
          >
            <LucideCamera class="size-[18px]" aria-hidden="true" />
          </button>
          <input
            ref="picker"
            type="file"
            class="sr-only"
            tabindex="-1"
            aria-hidden="true"
            :accept="PICTURES"
            @change="send"
          />
        </template>
      </div>
      <p v-if="upload.loading" class="text-xs text-hero-muted" role="status">
        {{ __("Sending the photo…") }}
      </p>
      <p
        v-else-if="error"
        class="max-w-[176px] rounded-lg bg-danger-soft px-2.5 py-1.5 text-p-xs text-danger"
        role="alert"
      >
        {{ error }}
      </p>
    </div>

    <div class="flex min-w-0 flex-1 flex-col gap-5">
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
            <h1
              id="hr-employee-heading"
              class="break-words text-[28px] font-bold leading-tight tracking-[-0.02em] md:text-[34px]"
            >
              {{ name }}
            </h1>
            <span
              v-if="doc.status"
              class="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold"
              :class="status.tone"
            >
              <component
                :is="status.icon"
                class="size-3.5"
                aria-hidden="true"
              />
              {{ __(doc.status) }}
            </span>
          </div>
          <p v-if="doc.designation" class="mt-1.5 text-lg">
            {{ doc.designation }}
          </p>
        </div>
        <a
          v-if="email"
          :href="`mailto:${email}`"
          class="flex h-9 shrink-0 items-center gap-2 rounded-lg bg-white px-3.5 text-sm font-semibold text-hero transition-colors hover:bg-white/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        >
          <LucideMail class="size-4" aria-hidden="true" />
          {{ __("Send email") }}
        </a>
      </div>
      <dl
        class="grid gap-x-6 gap-y-4 border-t border-hero-track pt-5 sm:grid-cols-2 xl:grid-cols-4"
      >
        <div
          v-for="fact in facts"
          :key="fact.label"
          class="flex min-w-0 items-start gap-2.5"
        >
          <component
            :is="fact.icon"
            class="mt-0.5 size-[18px] shrink-0 text-hero-muted"
            aria-hidden="true"
          />
          <div class="min-w-0">
            <dt class="text-xs text-hero-muted">{{ fact.label }}</dt>
            <dd class="mt-0.5 break-words text-base font-medium">
              {{ fact.value }}
            </dd>
          </div>
        </div>
      </dl>
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { dayjs, Dropdown } from "frappe-ui";
import { computed, ref } from "vue";
import LucideBuilding2 from "~icons/lucide/building-2";
import LucideCamera from "~icons/lucide/camera";
import LucideCircleCheck from "~icons/lucide/circle-check";
import LucideCircleMinus from "~icons/lucide/circle-minus";
import LucideCirclePause from "~icons/lucide/circle-pause";
import LucideClock from "~icons/lucide/clock";
import LucideIdCard from "~icons/lucide/id-card";
import LucideMail from "~icons/lucide/mail";
import LucideMapPin from "~icons/lucide/map-pin";
import LucideUserRound from "~icons/lucide/user-round";
import { fileLink, isLocked, type Doc, type RecordField } from "./hrRecord";
import { PICTURES, useHrFile } from "./useHrFile";

const props = defineProps<{
  doc: Doc;
  /** the form's fields: what the person may read */
  fields: RecordField[];
  locked?: boolean;
}>();
const emit = defineEmits<{ (e: "photo", url: string | null): void }>();

const CAMERA =
  "absolute -bottom-2.5 -right-2.5 grid size-11 place-items-center rounded-full border-[3px] border-hero bg-white text-hero transition-colors hover:bg-white/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight disabled:opacity-60";

const STATUS = {
  Active: { tone: "bg-success-soft text-success", icon: LucideCircleCheck },
  Suspended: { tone: "bg-warning-soft text-warning", icon: LucideCirclePause },
};
const OTHER_STATUS = {
  tone: "bg-surface-gray-2 text-ink-gray-7",
  icon: LucideCircleMinus,
};

const name = computed(() => props.doc.employee_name || props.doc.name);
const status = computed(
  () => STATUS[props.doc.status as keyof typeof STATUS] ?? OTHER_STATUS
);
const email = computed(
  () => props.doc.company_email || props.doc.personal_email
);

// not there with an older TBO Smart, which can't save it
const photo = computed(() => props.fields.find((f) => f.fieldname === "image"));
const photoLocked = computed(
  () =>
    props.locked ||
    !photo.value ||
    isLocked(photo.value, props.doc, Number(props.doc.docstatus ?? 0))
);
/** the photo that couldn't be shown */
const broken = ref<string | null>(null);
const picker = ref<HTMLInputElement | null>(null);
const { error, upload, send } = useHrFile(
  () => ({ doctype: "Employee", name: props.doc.name, fieldname: "image" }),
  (url) => emit("photo", url)
);
const photoActions = [
  { label: __("Replace photo"), onClick: () => picker.value?.click() },
  { label: __("Remove photo"), onClick: () => emit("photo", null) },
];

/** How long they have worked here, to their last day once they left; none before they join. */
const tenure = computed(() => {
  const { date_of_joining, relieving_date, status } = props.doc;
  if (!date_of_joining) return null;
  const end = status === "Left" && relieving_date ? relieving_date : undefined;
  const total = dayjs(end).diff(dayjs(date_of_joining), "month");
  if (dayjs(end).isBefore(dayjs(date_of_joining), "day")) return null;
  if (!total) return __("Less than a month");
  const years = Math.floor(total / 12);
  const months = total % 12;
  return [
    years && (years === 1 ? __("1 year") : __("{0} years", String(years))),
    months && (months === 1 ? __("1 month") : __("{0} months", String(months))),
  ]
    .filter(Boolean)
    .join(" ");
});

const facts = computed(() =>
  [
    {
      label: __("Employee ID"),
      value: props.doc.name,
      icon: LucideIdCard,
    },
    {
      label: __("Department"),
      value: props.doc.department,
      icon: LucideBuilding2,
    },
    { label: __("Branch"), value: props.doc.branch, icon: LucideMapPin },
    { label: __("Time with us"), value: tenure.value, icon: LucideClock },
  ].filter((f) => f.value)
);
</script>
