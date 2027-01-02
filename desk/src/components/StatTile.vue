<template>
  <!-- one tile for every count: static, a link (`to`), a toggle (`pressed`) or a
       button that opens its details (`action`) -->
  <!-- a hint explains what the figure counts, on hover and keyboard focus -->
  <Tooltip :text="hint" :disabled="!hint">
    <component
      :is="
        to ? RouterLink : pressed !== undefined || action ? NativeButton : 'div'
      "
      v-bind="{
        ...(to
          ? { to }
          : pressed !== undefined
          ? { type: 'button', 'aria-pressed': pressed }
          : action
          ? { type: 'button', 'aria-haspopup': 'dialog' }
          : {}),
        ...$attrs,
      }"
      class="flex min-w-0 border border-t-[3px] border-t-[color:var(--accent,var(--cc-blue))] text-left"
      :style="accent ? { '--accent': `var(--cc-${accent})` } : undefined"
      :class="[
        compact
          ? 'items-start rounded-xl px-3 py-2.5'
          : 'flex-col gap-1.5 rounded-xl p-3.5',
        hero ? 'sm:col-span-2' : '',
        pressed
          ? 'border-brand bg-brand-soft'
          : tint
          ? TINTS[tint].tile
          : 'border-outline-gray-2 bg-surface-base',
        interactive
          ? 'transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight'
          : '',
        interactive && !pressed
          ? 'hover:-translate-y-px hover:border-outline-gray-3 hover:shadow-[0_4px_12px_-2px_rgb(15_23_42/0.08)] motion-reduce:hover:translate-y-0'
          : '',
      ]"
    >
      <!-- the mockup's stat card: the label, and the icon on a soft square at the right -->
      <span
        v-if="!compact"
        class="flex w-full items-center justify-between gap-2"
      >
        <span
          class="min-w-0 text-[13px] font-medium text-ink-gray-6 old-look:text-[11px] old-look:font-bold old-look:uppercase old-look:tracking-[0.06em] old-look:text-ink-gray-7"
          >{{ label }}
          <LucideInfo
            v-if="hint"
            class="mb-px ml-0.5 inline size-3 text-ink-gray-5"
            aria-hidden="true"
          />
        </span>
        <LucideChevronRight
          v-if="(to || action) && !icon"
          class="size-4 shrink-0 text-ink-gray-4"
          aria-hidden="true"
        />
        <span
          v-if="icon"
          class="grid size-7 shrink-0 place-items-center rounded-lg ring-1 ring-inset ring-black/[0.04]"
          :class="tint ? TINTS[tint].circle : circleClass"
        >
          <component :is="icon" class="size-3.5" aria-hidden="true" />
        </span>
      </span>

      <span class="flex min-w-0 flex-1 flex-col gap-1">
        <span
          v-if="compact"
          class="flex items-center gap-1.5 text-sm text-ink-gray-7"
        >
          <component
            :is="icon"
            v-if="icon"
            class="size-4 shrink-0"
            :class="iconInk"
            aria-hidden="true"
          />
          <span class="min-w-0 flex-1 truncate">{{ label }}</span>
          <LucideChevronRight
            v-if="to"
            class="size-4 shrink-0 text-ink-gray-4"
            aria-hidden="true"
          />
        </span>
        <span
          class="font-semibold tabular-nums"
          :class="[
            hero
              ? 'text-5xl font-bold leading-tight tracking-[-0.02em]'
              : compact
              ? 'text-xl'
              : 'cc-glow font-mono text-[22px] font-bold leading-none tracking-[-0.02em]',
            valueTone === 'neutral' ? 'text-ink-gray-9' : INK[valueTone],
          ]"
        >
          <span
            v-if="loading"
            class="inline-block h-7 w-10 animate-pulse rounded bg-surface-gray-2"
          />
          <template v-else>{{ value }}</template>
        </span>
        <span v-if="meter != null" class="mt-1 flex flex-col gap-1">
          <span
            class="block h-2 overflow-hidden rounded-full"
            :class="TRACK[tone]"
            role="meter"
            :aria-valuenow="Math.round(meter)"
            aria-valuemin="0"
            aria-valuemax="100"
            :aria-label="label"
          >
            <span
              class="block h-full rounded-full transition-[width]"
              :class="FILL[tone]"
              :style="{ width: `${Math.min(meter, 100)}%` }"
            />
          </span>
        </span>
        <!-- the change against the last period: an arrow and words, never colour alone -->
        <span
          v-if="deltaText && !loading"
          class="flex items-start gap-1 text-p-sm tabular-nums"
          :class="deltaTone === 'neutral' ? 'text-ink-gray-6' : INK[deltaTone]"
        >
          <LucideArrowUp
            v-if="delta != null && delta > 0"
            class="mt-[3px] size-3.5 shrink-0"
            aria-hidden="true"
          />
          <LucideArrowDown
            v-else-if="delta != null && delta < 0"
            class="mt-[3px] size-3.5 shrink-0"
            aria-hidden="true"
          />
          <span v-if="delta" class="sr-only">
            {{ delta > 0 ? __("Up") : __("Down") }}
          </span>
          <span class="min-w-0">{{ deltaText }}</span>
        </span>
        <span
          v-if="sub && !loading"
          class="text-xs tabular-nums text-ink-gray-6"
        >
          {{ sub }}
        </span>
        <span v-if="hint" class="sr-only">{{ hint }}</span>
        <!-- extra content under the figures, e.g. a mini trend -->
        <slot v-if="!loading" />
      </span>
    </component>
  </Tooltip>
</template>

<script setup lang="ts">
import NativeButton from "@/components/NativeButton";
import { FILL, INK, TONE_CLASSES, TRACK, type Tone } from "@/components/tone";
import { __ } from "@/translation";
import { Tooltip } from "frappe-ui";
import { computed, type Component } from "vue";
import { RouterLink, type RouteLocationRaw } from "vue-router";
import LucideArrowDown from "~icons/lucide/arrow-down";
import LucideArrowUp from "~icons/lucide/arrow-up";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideInfo from "~icons/lucide/info";

// the Tooltip around the tile is the root, so a parent's class and listeners go to the tile
defineOptions({ inheritAttrs: false });

const props = withDefaults(
  defineProps<{
    label: string;
    value: string | number;
    sub?: string;
    /** what the figure counts, in a sentence; shown on hover and focus, read by screen readers */
    hint?: string;
    icon?: Component;
    /**
     * Colours the icon's circle, only when that carries meaning: success for
     * done, danger for overdue or risk, info for time and hours.
     */
    iconTone?: Tone | "brand" | "hot";
    /**
     * Fills the tile with its tone's soft colour and sets the icon on the solid tone,
     * for headline figures on a screen that is colourful by exception (ui-guidelines §8).
     */
    tint?: Tone | "brand";
    hero?: boolean;
    /** tighter padding and a smaller number, for a strip above a list */
    compact?: boolean;
    /** 0-100; draws a meter under the value */
    meter?: number | null;
    /** the meter's colour */
    tone?: Tone;
    /** colours the value, only when that says how it went */
    valueTone?: Tone;
    /** signed change against the last period; its sign picks the arrow */
    delta?: number | null;
    /** the change in words, e.g. "101 vs last week" */
    deltaText?: string;
    /** colours the change line, only when that says it got better or worse */
    deltaTone?: Tone;
    loading?: boolean;
    /** makes the tile a link to another page */
    to?: RouteLocationRaw;
    /** makes the tile a toggle button (e.g. a filter); emits click */
    pressed?: boolean;
    /** makes the tile a button that opens its details in a panel; emits click */
    action?: boolean;
  }>(),
  {
    tone: "neutral",
    iconTone: "neutral",
    meter: null,
    valueTone: "neutral",
    delta: null,
    deltaTone: "neutral",
    // undefined keeps the tile a plain block; Vue would default a boolean to false
    pressed: undefined,
  }
);

const interactive = computed(
  () => !!props.to || props.pressed !== undefined || props.action
);

// brand is not a status tone, so it is handled here, as TaskyBadge does; a
// neutral tile is the canvas gray
const circleClass = computed(() =>
  props.iconTone === "brand"
    ? "bg-brand-soft text-brand-ink"
    : props.iconTone === "hot"
    ? "bg-warning-soft text-hot"
    : props.iconTone === "neutral"
    ? "cc-soft"
    : TONE_CLASSES[props.iconTone]
);
const iconInk = computed(() =>
  props.iconTone === "neutral"
    ? "cc-ink"
    : props.iconTone === "brand"
    ? "text-brand-ink"
    : props.iconTone === "hot"
    ? "text-hot"
    : INK[props.iconTone]
);

// the tile's colour in the command center palette (its top edge, and its icon when neutral):
// from the tone, so a colour that means something keeps it; a neutral tile takes its turn
// through the palette from theme.css
const ACCENT: Record<string, string> = {
  info: "blue",
  success: "green",
  danger: "red",
  warning: "amber",
  brand: "cyan",
  hot: "orange",
};
const accent = computed(
  () =>
    ACCENT[props.iconTone] ??
    (props.tint ? ACCENT[props.tint] : undefined) ??
    (props.valueTone !== "neutral" ? ACCENT[props.valueTone] : undefined)
);

// full class strings, so Tailwind finds them
const TINTS: Record<Tone | "brand", { tile: string; circle: string }> = {
  neutral: {
    tile: "border-transparent bg-surface-gray-2",
    circle: "bg-surface-gray-7 text-ink-base",
  },
  info: {
    tile: "border-transparent bg-info-soft",
    circle: "bg-info text-ink-base",
  },
  warning: {
    tile: "border-transparent bg-warning-soft",
    circle: "bg-warning text-ink-base",
  },
  success: {
    tile: "border-transparent bg-success-soft",
    circle: "bg-success text-ink-base",
  },
  danger: {
    tile: "border-transparent bg-danger-soft",
    circle: "bg-danger text-ink-base",
  },
  brand: {
    tile: "border-transparent bg-brand-soft",
    circle: "bg-brand text-brand-on",
  },
};
</script>
