<template>
  <section class="flex flex-col gap-3" :aria-labelledby="headingId">
    <h2 :id="headingId" class="text-lg font-semibold text-ink-gray-9">
      {{ __("2. Client-wise monthly performance") }}
    </h2>

    <p
      v-if="!clients.length"
      class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-14 text-center text-p-sm text-ink-gray-6"
    >
      {{
        customer
          ? __(
              "{0} had no posts, tasks, boosts or leads in this period.",
              customer
            )
          : __(
              "No client had posts, tasks, boosts or leads in this period. Pick another period above."
            )
      }}
    </p>

    <template v-else>
      <!-- every client on one table to scan; the cards below hold the rest -->
      <div
        class="overflow-x-auto rounded-xl border border-outline-gray-2 bg-surface-base"
      >
        <table class="w-full min-w-[900px] text-left text-sm">
          <thead
            class="border-b border-outline-gray-2 bg-surface-gray-1 text-xs font-semibold uppercase tracking-[0.04em] text-ink-gray-6"
          >
            <tr>
              <th scope="col" class="h-11 px-3 pl-4">{{ __("Client") }}</th>
              <th
                v-for="col in SUMMARY_COLUMNS"
                :key="col"
                scope="col"
                class="h-11 px-3 text-right last:pr-4"
              >
                {{ col }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="client in clients"
              :key="client.customer"
              class="border-b border-outline-gray-1 last:border-0"
            >
              <th scope="row" class="px-3 py-2.5 pl-4 font-medium">
                <button
                  type="button"
                  class="rounded text-left text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                  @click="openClient(client.customer)"
                >
                  {{ client.customer }}
                </button>
              </th>
              <td class="px-3 text-right tabular-nums">
                {{ client.published }} / {{ client.planned_total }}
              </td>
              <td class="px-3 text-right tabular-nums">
                {{ client.target ?? "—" }}
              </td>
              <td
                class="px-3 text-right tabular-nums"
                :class="onTimeClass(client.on_time_pct)"
              >
                {{ pctText(client.on_time_pct) }}
              </td>
              <td class="px-3 text-right tabular-nums">
                {{ pctText(client.approval.rate) }}
              </td>
              <td class="px-3 text-right tabular-nums">
                {{ client.social ? countText(client.social.reach) : "—" }}
              </td>
              <td class="px-3 text-right tabular-nums">
                {{ countText(client.leads) }}
              </td>
              <td class="px-3 text-right tabular-nums">
                {{ moneyText(client.ad_spend) }}
              </td>
              <td
                class="px-3 text-right tabular-nums"
                :class="client.pending.missed ? 'text-danger' : ''"
              >
                {{ client.pending.posts }}
              </td>
              <td
                class="px-3 pr-4 text-right font-medium tabular-nums"
                :class="
                  client.score == null
                    ? 'text-ink-gray-5'
                    : INK[scoreTone(client.score)]
                "
              >
                {{ client.score ?? "—" }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <details
        v-for="(client, index) in clients"
        :id="cardId(client.customer)"
        :key="client.customer"
        class="group rounded-xl border border-outline-gray-2 bg-surface-base"
        :open="index === 0 || opened.has(client.customer)"
      >
        <summary
          class="flex cursor-pointer list-none flex-wrap items-center gap-x-4 gap-y-1 rounded-xl p-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
        >
          <LucideChevronRight
            class="size-4 shrink-0 text-ink-gray-5 transition-transform group-open:rotate-90"
            aria-hidden="true"
          />
          <h3 class="text-base font-semibold text-ink-gray-9">
            {{ client.customer }}
          </h3>
          <span class="text-sm text-ink-gray-6">
            {{
              __(
                "{0} of {1} posts published",
                String(client.published),
                String(client.planned_total)
              )
            }}
            ·
            {{ __("account score {0}", String(client.score ?? "—")) }}
          </span>
        </summary>

        <div
          class="grid grid-cols-1 gap-4 border-t border-outline-gray-2 bg-surface-gray-1 p-4 lg:grid-cols-2"
        >
          <!-- the client's month in four numbers -->
          <div class="grid grid-cols-2 gap-3 lg:col-span-2 xl:grid-cols-4">
            <StatTile
              v-for="tile in headlineTiles(client)"
              :key="tile.label"
              v-bind="tile"
              compact
            />
          </div>

          <!-- what the calendar delivered: the target as a ring, each kind as a bar -->
          <div
            class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
            style="--accent: var(--cc-violet)"
          >
            <h4
              class="text-xs font-bold uppercase tracking-[0.06em] text-ink-gray-7"
            >
              {{ __("Deliverables") }}
            </h4>
            <div class="flex flex-col items-center gap-5 sm:flex-row">
              <DonutChart
                :parts="targetParts(client)"
                :value="targetPct(client)"
                :caption="
                  client.target
                    ? __('of {0} target', String(client.target))
                    : __('no target set')
                "
                :label="
                  customPeriod
                    ? __('Target against published')
                    : __('Monthly target against published')
                "
                small
              />
              <ul class="flex w-full flex-1 flex-col gap-3">
                <li v-for="row in kindRows(client)" :key="row.kind">
                  <span class="flex items-center gap-2 text-sm">
                    <component
                      :is="row.icon"
                      class="size-4 shrink-0 text-ink-gray-6"
                      aria-hidden="true"
                    />
                    <span class="flex-1 text-ink-gray-8">{{ row.label }}</span>
                    <span class="font-mono tabular-nums text-ink-gray-9">
                      <b>{{ row.done }}</b>
                      <span class="text-ink-gray-5"> / {{ row.of }}</span>
                    </span>
                  </span>
                  <span
                    class="mt-1.5 block h-2 overflow-hidden rounded-full bg-surface-gray-2"
                    aria-hidden="true"
                  >
                    <span
                      class="block h-full rounded-full"
                      :style="{
                        width: `${
                          row.of ? Math.min((row.done * 100) / row.of, 100) : 0
                        }%`,
                        background: row.color,
                      }"
                    />
                  </span>
                </li>
              </ul>
            </div>
          </div>

          <!-- the social accounts: each platform's followers over the month -->
          <div
            class="flex flex-col gap-4 rounded-xl border border-outline-gray-2 bg-surface-base p-4"
            style="--accent: var(--cc-pink)"
          >
            <h4
              class="text-xs font-bold uppercase tracking-[0.06em] text-ink-gray-7"
            >
              {{ __("Social media") }}
            </h4>
            <div
              v-if="!client.social || !insightsEnabled || !client.social.synced"
              class="flex items-start gap-3 rounded-lg border border-dashed border-outline-gray-3 px-3 py-3"
            >
              <LucidePlugZap
                class="mt-0.5 size-4 shrink-0 text-ink-gray-5"
                aria-hidden="true"
              />
              <p class="text-p-sm text-ink-gray-6">
                {{
                  !client.social
                    ? __(
                        "No Meta account is connected for this client. Connect it from the client's project, on its Meta tab."
                      )
                    : insightsEnabled
                    ? __(
                        "Meta hasn't sent numbers for this client yet. The Client report's Sync now reads them."
                      )
                    : __(
                        "Reach reports are switched off (Settings → Meta), so there are no social numbers."
                      )
                }}
              </p>
            </div>
            <ul class="flex flex-col divide-y divide-outline-gray-1">
              <li
                v-for="platform in PLATFORMS"
                :key="platform.key"
                class="flex items-center gap-3 py-2.5 first:pt-0 last:pb-0"
              >
                <ChannelIcon :channel="platform.key" class="size-5 shrink-0" />
                <span class="flex-1 text-sm text-ink-gray-8">
                  {{ platform.label }}
                  <span class="block text-xs text-ink-gray-5">{{
                    platform.unit
                  }}</span>
                </span>
                <span
                  v-if="platform.key === 'YouTube'"
                  class="max-w-[55%] text-right text-xs text-ink-gray-5"
                >
                  {{ unavailable.youtube }}
                </span>
                <template v-else>
                  <span
                    class="font-mono text-sm tabular-nums text-ink-gray-6"
                    :title="__('Opening → closing')"
                  >
                    {{ countText(followers(client, platform.key)?.opening) }}
                    →
                    <b class="text-ink-gray-9">{{
                      countText(followers(client, platform.key)?.closing)
                    }}</b>
                  </span>
                  <span
                    class="min-w-[4.5rem] rounded-full px-2 py-0.5 text-center font-mono text-xs font-semibold tabular-nums"
                    :class="
                      TONE_CLASSES[
                        growthTone(followers(client, platform.key)?.growth)
                      ]
                    "
                  >
                    {{ growthText(followers(client, platform.key)?.growth) }}
                  </span>
                </template>
              </li>
            </ul>
            <dl
              v-if="client.social"
              class="grid grid-cols-2 gap-2 sm:grid-cols-3"
            >
              <div
                v-for="fig in socialFigures(client)"
                :key="fig.label"
                class="rounded-lg bg-surface-gray-1 px-3 py-2"
                :title="fig.note"
              >
                <dt class="text-[11px] text-ink-gray-6">{{ fig.label }}</dt>
                <dd
                  class="font-mono text-base font-semibold tabular-nums text-ink-gray-9"
                >
                  {{ fig.value }}
                </dd>
              </div>
            </dl>
          </div>

          <!-- the rest of the account in small cards -->
          <dl class="grid grid-cols-2 gap-3 lg:col-span-2 xl:grid-cols-4">
            <div
              v-for="fig in accountFigures(client)"
              :key="fig.label"
              class="rounded-xl border border-outline-gray-2 bg-surface-base px-4 py-3"
            >
              <dt class="text-xs text-ink-gray-6">{{ fig.label }}</dt>
              <dd
                class="mt-1 font-mono text-xl font-semibold tabular-nums"
                :class="fig.tone ? INK[fig.tone] : 'text-ink-gray-9'"
              >
                {{ fig.value }}
              </dd>
              <dd v-if="fig.note" class="mt-0.5 text-xs text-ink-gray-5">
                {{ fig.note }}
              </dd>
            </div>
          </dl>

          <!-- the lists behind this client's numbers, in the side panel -->
          <div class="flex flex-wrap gap-2 lg:col-span-2">
            <Button
              v-for="link in drillLinks(client)"
              :key="link.title"
              :label="link.label"
              aria-haspopup="dialog"
              @click="emit('drill', link)"
            >
              <template #prefix>
                <component :is="link.icon" class="size-4" aria-hidden="true" />
              </template>
            </Button>
          </div>

          <!-- campaigns -->
          <div class="flex flex-col gap-2 lg:col-span-2">
            <h4 class="text-sm font-semibold text-ink-gray-8">
              {{ __("Campaigns") }}
            </h4>
            <p
              v-if="!client.campaigns.length"
              class="text-p-sm text-ink-gray-6"
            >
              {{
                __("No campaign named on this client's posts in this period.")
              }}
            </p>
            <div v-else class="overflow-x-auto">
              <table class="w-full min-w-[520px] text-sm">
                <thead class="text-xs text-ink-gray-6">
                  <tr>
                    <th scope="col" class="py-1 text-left font-medium">
                      {{ __("Campaign") }}
                    </th>
                    <th scope="col" class="py-1 text-right font-medium">
                      {{ __("Posts planned") }}
                    </th>
                    <th scope="col" class="py-1 text-right font-medium">
                      {{ __("Published") }}
                    </th>
                    <th scope="col" class="py-1 text-right font-medium">
                      {{ __("On time") }}
                    </th>
                    <th scope="col" class="py-1 text-right font-medium">
                      {{ __("Ad spend") }}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="c in client.campaigns"
                    :key="c.campaign"
                    class="border-t border-outline-gray-1"
                  >
                    <th
                      scope="row"
                      class="max-w-xs truncate py-2 text-left font-normal"
                      :title="c.campaign"
                    >
                      <button
                        type="button"
                        aria-haspopup="dialog"
                        class="max-w-full truncate rounded text-left text-ink-gray-9 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-highlight"
                        @click="
                          emit('drill', {
                            what: 'posts',
                            customer: client.customer,
                            campaign: c.campaign,
                            title: c.campaign,
                          })
                        "
                      >
                        {{ c.campaign }}
                      </button>
                    </th>
                    <td class="py-2 text-right tabular-nums">
                      {{ c.planned }}
                    </td>
                    <td class="py-2 text-right tabular-nums">
                      {{ c.published }}
                    </td>
                    <td
                      class="py-2 text-right tabular-nums"
                      :class="onTimeClass(c.on_time_pct)"
                    >
                      {{ pctText(c.on_time_pct) }}
                    </td>
                    <td class="py-2 text-right tabular-nums">
                      {{ moneyText(c.ad_spend) }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </details>
    </template>
  </section>
</template>

<script setup lang="ts">
import StatTile from "@/components/StatTile.vue";
import { INK, TONE_CLASSES, type Tone } from "@/components/tone";
import DonutChart, {
  type DonutPart,
} from "@/pages/sales-dashboard/DonutChart.vue";
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import { computed, nextTick, reactive, useId } from "vue";
import LucideCalendarClock from "~icons/lucide/calendar-clock";
import LucideChevronRight from "~icons/lucide/chevron-right";
import LucideClapperboard from "~icons/lucide/clapperboard";
import LucideClipboardList from "~icons/lucide/clipboard-list";
import LucideGauge from "~icons/lucide/gauge";
import LucideImage from "~icons/lucide/image";
import LucidePlugZap from "~icons/lucide/plug-zap";
import LucideSend from "~icons/lucide/send";
import LucideTarget from "~icons/lucide/target";
import LucideVideo from "~icons/lucide/video";
import LucideWallet from "~icons/lucide/wallet";
import ChannelIcon from "../ChannelIcon.vue";
import {
  onTimeClass,
  pctText,
  scoreTone,
} from "../../../performance/performanceMeta";
import {
  countText,
  customPeriod,
  growthText,
  KIND_LABELS,
  KINDS,
  moneyText,
  type ClientRow,
  type DmReport,
  type DrillSpec,
  type Followers,
} from "../../dmReport";

const props = defineProps<{
  clients: ClientRow[];
  unavailable: DmReport["unavailable"];
  insightsEnabled: boolean;
  /** the client picked on the page, if any */
  customer?: string;
}>();
const emit = defineEmits<{ drill: [spec: DrillSpec] }>();

function drillLinks(client: ClientRow) {
  const customer = client.customer;
  return [
    {
      what: "posts",
      customer,
      label: __("Posts ({0})", String(client.planned_total)),
      title: __("Posts"),
      icon: LucideImage,
    },
    {
      what: "tasks",
      customer,
      label: __("Tasks"),
      title: __("Tasks"),
      icon: LucideClipboardList,
    },
    ...(client.ad_spend.length
      ? [
          {
            what: "boosts",
            customer,
            label: __("Boosts"),
            title: __("Boosts"),
            icon: LucideWallet,
          },
        ]
      : []),
  ] as (DrillSpec & { label: string; icon: unknown })[];
}

const headingId = useId();

const SUMMARY_COLUMNS = computed(() => [
  __("Published / planned"),
  customPeriod.value ? __("Target") : __("Monthly target"),
  __("On time"),
  __("Approval rate"),
  __("Reach"),
  __("Leads"),
  __("Ad spend"),
  __("Pending"),
  __("Score"),
]);

const PLATFORMS = [
  { key: "Instagram", label: __("Instagram"), unit: __("followers") },
  { key: "Facebook", label: __("Facebook"), unit: __("followers") },
  { key: "YouTube", label: __("YouTube"), unit: __("subscribers") },
] as const;

const opened = reactive(new Set<string>());
const cardId = (customer: string) =>
  `dm-client-${customer.replace(/[^a-zA-Z0-9]+/g, "-")}`;

async function openClient(customer: string) {
  opened.add(customer);
  await nextTick();
  const card = document.getElementById(cardId(customer)) as HTMLDetailsElement;
  if (!card) return;
  card.open = true;
  card.scrollIntoView({ behavior: "smooth", block: "start" });
  card.querySelector("summary")?.focus({ preventScroll: true });
}

function followers(
  client: ClientRow,
  platform: "Instagram" | "Facebook"
): Followers | undefined {
  return client.social?.platforms[platform];
}

function socialFigures(client: ClientRow) {
  const s = client.social!;
  return [
    { label: __("Total reach"), value: countText(s.reach) },
    {
      label: __("Impressions"),
      value: __("N/A"),
      note: props.unavailable.impressions,
    },
    { label: __("Views"), value: countText(s.views) },
    {
      label: __("Engagement rate"),
      value: s.engagement_rate == null ? "—" : `${s.engagement_rate}%`,
    },
    { label: __("Likes"), value: countText(s.likes) },
    { label: __("Comments"), value: countText(s.comments) },
    { label: __("Shares"), value: countText(s.shares) },
    { label: __("Profile visits"), value: countText(s.profile_visits) },
    { label: __("Link clicks"), value: countText(s.link_clicks) },
  ];
}

const KIND_LOOK: Record<string, { icon: unknown; color: string }> = {
  poster: { icon: LucideImage, color: "var(--cc-blue)" },
  reel: { icon: LucideClapperboard, color: "var(--cc-violet)" },
  video: { icon: LucideVideo, color: "var(--cc-cyan)" },
};

function kindRows(client: ClientRow) {
  return KINDS.map((kind) => ({
    kind,
    label: KIND_LABELS[kind],
    done: client.kinds[kind].delivered,
    of: client.kinds[kind].planned,
    ...KIND_LOOK[kind],
  }));
}

/** Published against the monthly target (or against what was planned, with none). */
function targetParts(client: ClientRow): DonutPart[] {
  const of = client.target ?? client.planned_total;
  return [
    { label: __("Published"), value: client.published, color: "--success" },
    {
      label: __("Still to publish"),
      value: Math.max(of - client.published, 0),
      color: "--surface-gray-3",
    },
  ];
}

function targetPct(client: ClientRow) {
  const of = client.target ?? client.planned_total;
  return of ? `${Math.round((client.published * 100) / of)}%` : "—";
}

function growthTone(growth: number | null | undefined): Tone {
  if (growth == null || growth === 0) return "neutral";
  return growth > 0 ? "success" : "danger";
}

function headlineTiles(client: ClientRow) {
  const of = client.target ?? client.planned_total;
  return [
    {
      label: __("Published"),
      value: `${client.published} / ${of || "—"}`,
      sub: client.target
        ? customPeriod.value
          ? __("against the target for the period")
          : __("against the monthly target")
        : __("of the posts planned"),
      icon: LucideSend,
      meter: of ? Math.min((client.published * 100) / of, 100) : null,
      tone: "success" as Tone,
    },
    {
      label: __("Account score"),
      value: client.score == null ? "—" : `${client.score} / 100`,
      icon: LucideGauge,
      meter: client.score,
      tone:
        client.score == null ? ("neutral" as Tone) : scoreTone(client.score),
      valueTone:
        client.score == null ? ("neutral" as Tone) : scoreTone(client.score),
    },
    {
      label: __("Pending deliverables"),
      value: String(client.pending.posts),
      sub: __(
        "{0} missed · {1} open tasks",
        String(client.pending.missed),
        String(client.pending.tasks)
      ),
      icon: LucideCalendarClock,
      iconTone: client.pending.missed
        ? ("danger" as Tone)
        : ("neutral" as Tone),
      valueTone: client.pending.missed
        ? ("danger" as Tone)
        : ("neutral" as Tone),
    },
    {
      label: __("Leads generated"),
      value: countText(client.leads),
      sub: __("{0} per lead", moneyText(client.cost_per_lead)),
      icon: LucideTarget,
    },
  ];
}

function accountFigures(
  client: ClientRow
): { label: string; value: string; note?: string; tone?: Tone }[] {
  return [
    { label: __("Ad spend"), value: moneyText(client.ad_spend) },
    { label: __("Cost per lead"), value: moneyText(client.cost_per_lead) },
    {
      label: __("Client approval rate"),
      value: pctText(client.approval.rate),
      note: client.approval.decided
        ? __(
            "{0} of {1} approved first time",
            String(client.approval.first_time),
            String(client.approval.decided)
          )
        : __("No client decision in this period"),
    },
    {
      label: __("Google Business Profile"),
      value: __("N/A"),
      note: props.unavailable.google_business,
    },
  ];
}
</script>
